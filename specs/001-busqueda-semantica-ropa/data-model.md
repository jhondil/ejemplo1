# Data Model: Copiloto de Búsqueda Semántica de Ropa

Extraído del documento fuente §5 "Arquitectura", organizado contra las entidades del spec ([spec.md](./spec.md) §Key Entities). Este es el nivel de detalle que el spec dejó fuera deliberadamente por ser implementación: esquema SQL, nombres de columna, valores literales de enum.

## Esquema de base de datos (SQLite, SQL directo, sin ORM)

```
products     (id, retailer, sku, source_url, image_path, image_hash,
              title, price, currency, in_stock, raw_json, created_at)

attributes   (product_id, json, model_version, prompt_version,
              needs_review, created_at)

embeddings   (product_id, kind, vector BLOB, dim, model_version)

query_log    (id, mode, query, source_product_id, decomposed_json,
              retrieved_ids, reranked_ids, latency_ms, cost_micro_usd,
              created_at)

phase_events (id, query_id, seq, phase, executor, units_in,
              units_out, unit_kind, cost_micro_usd, cost_status,
              latency_ms, started_at_offset_ms,
              pricing_version, created_at)

pricing_snapshots (pricing_version, consulted_date, pricing_json,
              captured_at)
```

### Mapeo a las entidades del spec

| Entidad del spec | Tabla(s) |
|---|---|
| Producto | `products` |
| Perfil de atributos enriquecido | `attributes` (+ `embeddings` para su representación buscable) |
| Consulta registrada | `query_log` |
| Evento de fase | `phase_events` |
| Reporte de adquisición | No persistido como tabla — se compone al cierre de una corrida de `acquire` a partir de sus contadores en memoria y se imprime; ver `contracts/cli.md` |
| Tabla de precios vigente | `config/pricing.yaml` para la versión vigente (no es una tabla SQL — es config, Constitución X); `pricing_snapshots` para resolver cualquier `pricing_version` histórica referenciada desde `phase_events` — ver "Historial de tarifas" abajo |
| Refinamiento | No persistido — vive en el estado de la conversación del frontend y se envía en cada `POST /api/refine`; ver `contracts/api.md` |
| Conjunto de evaluación | Archivo de datos de evaluación (fixture), no tabla de producción |

### Detalle de campos y reglas de validación

**`products`**
- `id`: entero, autoincremental.
- `retailer`, `sku`: identifican la tienda de origen y su referencia interna; la pareja `(retailer, sku)` es la primera clave de deduplicación (FR-010).
- `source_url`: URL de la ficha original; se muestra siempre en el frontend (FR-032, FR-052).
- `image_path`: ruta local de la imagen descargada — nunca se hotlinkea la URL de origen (FR-049).
- `image_hash`: hash perceptual (pHash, ver research.md) de la imagen principal; segunda clave de deduplicación.
- `title`, `price`, `currency`, `in_stock`: obligatorios para incorporar el producto salvo `in_stock` (FR-009). `price` DEBE ser numérico y mayor que cero.
- `raw_json`: el JSON canónico tal como salió de la cascada de extracción, para poder reprocesar sin volver a pedir el HTML.
- `created_at`: timestamp de incorporación.

**`attributes`**
- `product_id`: FK a `products`, 1:1.
- `json`: el perfil de atributos — ver "Esquema de atributos" abajo. Campos fuera de enum tras el segundo intento quedan `null` (Constitución VI).
- `model_version`, `prompt_version`: qué versión de modelo y de prompt generaron esta fila (Constitución VIII, FR-016).
- `needs_review`: booleano, `true` cuando al menos un campo de `json` quedó `null` por agotar el reintento de enum. Columna dedicada, no un valor reservado dentro de `json`: el operador necesita poder filtrar productos pendientes de revisión con SQL directo (`WHERE needs_review`), sin parsear el JSON de cada fila.

**`embeddings`**
- `product_id`: FK a `products`, N:1 — dos filas por producto.
- `kind`: `image` | `text`. Dos vectores por producto (decisión de diseño #1).
- `vector`: BLOB, el vector serializado.
- `dim`: **1024** (documento fuente §5). Nova 2 Multimodal Embeddings ofrece varias dimensiones vía Matryoshka; a esta escala de catálogo, 3072 no aporta mejora y triplica el almacenamiento, y 256 pierde el matiz que la búsqueda semántica necesita capturar. El valor vive en `config/models.yaml` (Constitución X), nunca hardcodeado — pero declarado ahí explícitamente, porque cambiarlo después obliga a reindexar el catálogo completo.
- `model_version`: versión del modelo de embedding que produjo el vector, para saber qué filas quedan obsoletas si el modelo cambia.

**`query_log`**
- **Ciclo de vida de la fila**: se inserta al **abrir** la petición de `/api/search`, `/api/similar` o `/api/refine` — inmediatamente después de que el cuerpo pasa la validación de schema y antes de cualquier llamada a un modelo —, con `mode` ya conocido, `query`/`source_product_id` poblados según ese modo (ver detalle abajo) y el resto de columnas en `NULL`. El `id` que SQLite asigna en ese momento es lo que `contracts/api.md` llama `request_id`. La fila se actualiza al **cerrar** la petición: con éxito, con los valores finales completos; ante un error de los seis de `contracts/api.md` §Contrato de error único que ocurra después de la inserción, con lo que se alcanzó a calcular (`latency_ms` parcial, `cost_micro_usd` reconstruido desde `phase_events`, y `decomposed_json`/`retrieved_ids`/`reranked_ids` si llegaron a existir). Esto es lo que garantiza que `phase_events.query_id` — que solo empieza a escribirse una vez que esta fila ya existe — nunca quede huérfano apuntando a una consulta inexistente. Excepción: si la petición nunca pasa la validación de schema (`malformed_request`), el router nunca se ejecuta y no hay fila que insertar — `contracts/api.md` define `request_id` como un identificador de correlación de logs independiente para ese caso. Deliberadamente no se agrega una columna de estado (p. ej. `failed`) para distinguir filas completas de parciales: `retrieved_ids`/`reranked_ids` en `NULL` ya es la señal, y no hacía falta estructura nueva para resolver esto.
- `mode`: `texto` | `similares` | `refinar` — determina qué pesos de fusión de vectores se usaron (decisión de diseño #1).
- `query`: texto en lenguaje natural que escribió el comprador para esta petición — nunca la serialización de otro campo. Se puebla según `mode`: en `texto`, el `query` del cuerpo de `POST /api/search`; en `refinar`, la `instruction` del cuerpo de `POST /api/refine` (siempre presente en el request, incluso cuando el resultado termina en `status: not_interpretable`). Queda **`NULL`** en `similares`: ese endpoint no recibe texto del comprador (`POST /api/similar` es `{product_id, limit}`) — serializar el `product_id` aquí haría que la columna significara algo distinto según el modo. Ver `source_product_id` para ese dato.
- `source_product_id`: producto de origen de la petición, cuando aplica — FK a `products`. **`NULL`** en `texto` (no hay producto de origen). Siempre poblado en `similares` (el `product_id` que exige el request de ese endpoint, FR-025). En `refinar`, refleja el `product_id` del request, que puede llegar como `null` (FR-030, "producto de origen soltado"); en ese caso esta columna también queda `NULL` para esa fila.
- `decomposed_json`: filtros duros + descripción literal + clasificación metáfora/literal + confianza (FR-019, FR-021).
- `retrieved_ids`, `reranked_ids`: para reconstruir por qué salió cada resultado (FR-033, SC-007).
- `latency_ms`, `cost_micro_usd`: totales de la petición — DEBEN coincidir exactamente con la suma de las filas de `phase_events` de esa consulta (Constitución IV, SC-004). Para `cost_micro_usd`, esa suma es sobre los valores no nulos (las fases con `cost_status = no_calculable` quedan excluidas de la suma por ser `null`, no por ser `0`; ver `cost_status` abajo).

**`phase_events`**
- `query_id`: `NULL` para las tres fases de catálogo (`extraccion`, `enriquecimiento`, `indexacion`); obligatorio para las fases de consulta (`descomposicion`, `embedding`, `busqueda_vectorial`, `rerank`) y para `otros`. Esta columna es el mecanismo concreto de separación de buckets (Constitución V).
- `phase`: uno de `extraccion | enriquecimiento | indexacion | descomposicion | embedding | busqueda_vectorial | rerank | otros`.
- `executor`: qué componente/modelo ejecutó la fase (para la columna "modelo" del panel de costos).
- `units_in`, `units_out`, `unit_kind`: salida directa del adaptador Bedrock normalizado (decisión #4); `unit_kind` es `tokens | imagenes | documentos`. `busqueda_vectorial` y `otros` llevan `units_in`/`units_out` en `null` — no consumen unidades de modelo.
- `cost_status`: `calculado | sin_costo | no_calculable`. Resuelve la ambigüedad de qué significa un costo en cero o ausente (FR-043): `sin_costo` es para fases que por naturaleza no cuestan (`busqueda_vectorial`, `otros`); `no_calculable` es para una fase que sí consumió recursos reales pero no tiene precio vigente en `pricing.yaml`; `calculado` es el caso normal, con precio aplicado. Un `SUM` sobre `cost_micro_usd` nunca puede distinguir estos dos casos por sí solo — `cost_status` es lo que lo hace posible.
- `cost_micro_usd`: entero en micro-dólares (Constitución III); su valor está determinado por `cost_status`, sin ambigüedad de "0 o null":
  - `cost_status = calculado` → el costo calculado, entero ≥ 0.
  - `cost_status = sin_costo` → siempre `0` — un cero legítimo, nunca `null`.
  - `cost_status = no_calculable` → siempre `null` — nunca `0`, que se confundiría con `sin_costo` (FR-043: nunca reportar como cero lo que no se pudo calcular).
- `latency_ms`: SIEMPRE poblado, incluso si la fase falló o no tuvo costo (Constitución IV).
- `started_at_offset_ms`: desplazamiento desde el inicio de la petición — permite dibujar la cascada de tiempos sin recalcular nada en el frontend.
- `seq`: orden de ejecución dentro de la petición.
- `pricing_version`: versión de `pricing.yaml` vigente al momento de la llamada (Constitución VIII).

**Regla de cuadre (Constitución IV, SC-005)**: `Σ(phase_events.latency_ms de una petición)` incluyendo `otros` DEBE igualar el reloj de pared total de esa petición con margen < 5 ms. `phase` = `otros` se calcula al cerrar la petición como `reloj_de_pared_total − Σ(fases medidas)` (decisión de diseño #5), nunca se mide directamente.

**Propagación de `cost_status` a `Cost.calculable` (contracts/api.md)**: `Cost.calculable` no se persiste — se deriva al construir la respuesta de una consulta, agregando las `phase_events` de ese `query_id`. Es `false` si al menos una de esas filas tiene `cost_status = no_calculable`; es `true` en caso contrario (incluidas las peticiones donde todas las fases relevantes son `sin_costo`). Cuando es `false`, `Cost.total_usd` (y el `cost_micro_usd` correspondiente en `query_log`) es la suma únicamente de las fases con `cost_status` en `{calculado, sin_costo}` — un total explícitamente parcial, nunca completado con una estimación por la fase faltante; `calculable = false` es la señal que le dice al consumidor de la API que ese total no es completo. La fila de `breakdown` de la fase `no_calculable` lleva `usd: null`, consistente con la regla de `cost_micro_usd` de arriba.

**El mismo problema un nivel más arriba (`query_log.cost_micro_usd`)**: leído aislado, `query_log.cost_micro_usd` hereda la misma ambigüedad — puede ser un total parcial (porque excluyó fases `no_calculable`) indistinguible de uno completo. Se resuelve sin agregar una columna de estado a `query_log`: ningún agregado histórico (CLI `costs`, ver `contracts/cli.md`) lee `query_log.cost_micro_usd` directamente — siempre agrega sobre `phase_events` (`SUM(cost_micro_usd) WHERE query_id IS NOT NULL`, que ya excluye por construcción las filas `no_calculable` por ser `null`) y cuenta, contra la misma tabla, cuántas consultas distintas tienen al menos una fase `cost_status = no_calculable` (`COUNT(DISTINCT query_id) WHERE cost_status = 'no_calculable'`), para poder decir cuántas del histórico son parciales en vez de devolver solo un número. Se prefiere esta vía sobre añadir una columna de estado a `query_log` porque mantiene a `phase_events` como la única fuente de verdad de costos (Constitución IV: "nunca hay un segundo cálculo divergente") — una columna derivada en `query_log` sería un segundo lugar donde ese estado podría, en principio, desalinearse de `phase_events`; un agregado que siempre consulta `phase_events` no tiene nada que pueda desalinearse.

## Historial de tarifas — resolución de `pricing_version`

`phase_events.pricing_version` solo es útil si esa versión se puede resolver más tarde, y solo si resuelve a los precios correctos. Como `config/pricing.yaml` es un archivo único y mutable (Constitución X: la fuente de verdad viva de la tarifa *vigente*), hay dos riesgos distintos: (1) que la versión apunte a nada — ya no existe en ningún archivo —, y (2) que apunte a algo que existe pero ya no coincide con lo que realmente se usó, porque el operador editó precios sin declarar una versión nueva. El segundo riesgo es peor que el primero: el primero es detectable (falta el dato); el segundo es silenciosamente falso (el dato está, y está mal).

**Mecanismo**: `pricing_version` NUNCA es un valor que el operador declare a mano dentro de `pricing.yaml` — `config.py` lo deriva automáticamente como un hash (SHA-256) del contenido canónico completo del archivo (tabla de precios + `consulted_date`), recalculado en cada carga. Esto hace estructuralmente imposible el error de "editar precios y olvidar subir la versión": si el contenido cambia, el hash cambia solo, sin que nadie tenga que acordarse; si el contenido no cambia, el hash es idéntico y sigue apuntando al mismo snapshot ya existente. Dos contenidos distintos no pueden compartir versión, y el mismo contenido nunca genera dos versiones distintas.

La tabla `pricing_snapshots` guarda una fila por cada hash visto — `pricing_version` (PK, el hash), `consulted_date`, `pricing_json` (serialización completa de la tabla de precios en ese momento) y `captured_at`. `config.py`, en cada carga: si el hash no existe todavía en `pricing_snapshots`, inserta la fila con el contenido íntegro recién leído. Como salvaguarda adicional — no porque el hash lo requiera en el caso normal, sino para que ningún caso extremo (edición manual de la tabla, un bug de serialización) pase en silencio — si el hash **sí** existe ya, `config.py` compara el contenido recién leído contra el `pricing_json` almacenado; si difieren, la carga falla de forma ruidosa (excepción que detiene el arranque o el comando de operador) en vez de continuar como si el snapshot fuera correcto.

Así, cualquier `pricing_version` referenciada desde `phase_events` es resoluble indefinidamente y su contenido está garantizado por construcción, incluso después de que `pricing.yaml` cambie muchas veces, y el recálculo histórico desde unidades crudas (Constitución III) tiene con qué tabla de precios correcta recalcular.

`config/pricing.yaml` sigue siendo la única fuente de verdad para la tarifa *vigente* (Constitución X); `pricing_snapshots` es un historial derivado de ella, generado y verificado automáticamente, nunca editado a mano.

## Esquema de atributos — enums cerrados (Constitución VI)

Extraído literal del documento fuente §5; vive en `config/attributes.yaml`, nunca hardcodeado en código ni en el spec.

```
color_primario   blanco | negro | gris | beige | cafe | azul_claro |
                 azul_marino | verde_oliva | verde_lima | verde_menta |
                 amarillo | naranja | rojo | vino | rosa | morado |
                 turquesa | multicolor
color_secundario mismos valores, o null
patron           liso | rayas | cuadros | floral | geometrico |
                 tropical | animal_print | tie_dye | abstracto | lunares
motivo           texto libre corto, o null (ej. 'hojas de palma')
tejido           lino | algodon | popelina | oxford | chambray |
                 seersucker | viscosa | poliester | mezcla
cuello           clasico | cubano | mao | button_down | solapa
manga            corta | tres_cuartos | larga
corte            slim | regular | relaxed | oversize
formalidad       muy_casual | casual | smart_casual | formal
temporada        verano | entretiempo | todo_el_ano
descripcion      texto de 30 a 60 palabras en español
```

`motivo` y `descripcion` no son enums cerrados — son texto libre acotado; el resto sí lo son y un valor fuera de lista sigue la regla de reintento único → `null` + marca para revisión (FR-014).

## Configuración — fuente única de verdad (Constitución X)

| Archivo | Contenido | Consumido por |
|---|---|---|
| `sources.yaml` | Lista de 3-5 tiendas y URL de categoría objetivo por tienda | Módulo 0 (adquisición) |
| `pricing.yaml` | Tabla de precios por modelo/unidad + fecha de consulta a la página de precios de Bedrock | Capa de `metering` (todas las fases con costo); cada carga puebla `pricing_snapshots` (ver "Historial de tarifas") |
| `attributes.yaml` | Enums cerrados de la sección anterior | Módulo 1 (validación de enriquecimiento) |
| `models.yaml` | Identificador de modelo por slot (los 5 de research.md), dimensión del vector de embedding (1024, documento fuente §5), pesos de fusión de vectores por modo (decisión #1), umbral de confianza de descomposición, umbral mínimo de similitud, umbral de distancia de pHash para dedup | Todos los módulos que llaman un modelo o hacen búsqueda |

## Fusión de vectores

```
modo texto      0.7 * texto  +  0.3 * imagen
modo similares  0.3 * texto  +  0.7 * imagen
modo refinar    0.7 * texto  +  0.3 * imagen
```

Ver research.md "Decisión de diseño 1" para el razonamiento. Los coeficientes viven en `models.yaml`, no aquí ni en código — esta tabla es la referencia documental, no la fuente de verdad en tiempo de ejecución.

## Interfaz única de búsqueda

`search(vector, filtros, k)` es el único punto de acceso a la capacidad de recuperación por similitud (FR-017 del spec). Ningún otro módulo del backend toca las matrices numpy directamente — todo lo que necesita recuperar candidatos (Módulo 3, Módulo 4 en modo similares y en modo refinar) pasa por esta función. Esto es lo que permite sustituir numpy en memoria por S3 Vectors/OpenSearch más adelante (documento fuente §6 "Escala") sin tocar los módulos de negocio que la consumen.
