# Data Model: Copiloto de Búsqueda Semántica de Ropa

Extraído del documento fuente §5 "Arquitectura", organizado contra las entidades del spec ([spec.md](./spec.md) §Key Entities). Este es el nivel de detalle que el spec dejó fuera deliberadamente por ser implementación: esquema SQL, nombres de columna, valores literales de enum.

## Esquema de base de datos (SQLite, SQL directo, sin ORM)

```
products     (id, retailer, sku, source_url, image_path, image_hash,
              title, price, currency, in_stock, raw_json, created_at)

attributes   (product_id, json, model_version, prompt_version, created_at)

embeddings   (product_id, kind, vector BLOB, dim, model_version)

query_log    (id, mode, query, decomposed_json, retrieved_ids,
              reranked_ids, latency_ms, cost_micro_usd, created_at)

phase_events (id, query_id, seq, phase, executor, units_in,
              units_out, unit_kind, cost_micro_usd,
              latency_ms, started_at_offset_ms,
              pricing_version, created_at)
```

### Mapeo a las entidades del spec

| Entidad del spec | Tabla(s) |
|---|---|
| Producto | `products` |
| Perfil de atributos enriquecido | `attributes` (+ `embeddings` para su representación buscable) |
| Consulta registrada | `query_log` |
| Evento de fase | `phase_events` |
| Reporte de adquisición | No persistido como tabla — se compone al cierre de una corrida de `acquire` a partir de sus contadores en memoria y se imprime; ver `contracts/cli.md` |
| Tabla de precios vigente | `config/pricing.yaml` (no es una tabla SQL — es config, Constitución X) |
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
- `json`: el perfil de atributos — ver "Esquema de atributos" abajo. Campos fuera de enum tras el segundo intento quedan `null` (Constitución VI); el producto se marca para revisión (columna adicional de revisión pendiente, o un valor reservado en `json`, a decidir en `/speckit-tasks`).
- `model_version`, `prompt_version`: qué versión de modelo y de prompt generaron esta fila (Constitución VIII, FR-016).

**`embeddings`**
- `product_id`: FK a `products`, N:1 — dos filas por producto.
- `kind`: `image` | `text`. Dos vectores por producto (decisión de diseño #1).
- `vector`: BLOB, el vector serializado.
- `dim`, `model_version`: dimensión declarada y versión del modelo de embedding que lo produjo, para saber qué filas quedan obsoletas si el modelo cambia.

**`query_log`**
- `mode`: `texto` | `similares` | `refinar` — determina qué pesos de fusión de vectores se usaron (decisión de diseño #1).
- `query`: texto original del comprador.
- `decomposed_json`: filtros duros + descripción literal + clasificación metáfora/literal + confianza (FR-019, FR-021).
- `retrieved_ids`, `reranked_ids`: para reconstruir por qué salió cada resultado (FR-033, SC-007).
- `latency_ms`, `cost_micro_usd`: totales de la petición — DEBEN coincidir exactamente con la suma de las filas de `phase_events` de esa consulta (Constitución IV, SC-004).

**`phase_events`**
- `query_id`: `NULL` para las tres fases de catálogo (`extraccion`, `enriquecimiento`, `indexacion`); obligatorio para las fases de consulta (`descomposicion`, `embedding`, `busqueda_vectorial`, `rerank`) y para `otros`. Esta columna es el mecanismo concreto de separación de buckets (Constitución V).
- `phase`: uno de `extraccion | enriquecimiento | indexacion | descomposicion | embedding | busqueda_vectorial | rerank | otros`.
- `executor`: qué componente/modelo ejecutó la fase (para la columna "modelo" del panel de costos).
- `units_in`, `units_out`, `unit_kind`: salida directa del adaptador Bedrock normalizado (decisión #4); `unit_kind` es `tokens | imagenes | documentos`. `busqueda_vectorial` y `otros` llevan `units_in`/`units_out` en `null` — no consumen unidades de modelo.
- `cost_micro_usd`: entero en micro-dólares (Constitución III); `0` o `null` para fases sin costo (`busqueda_vectorial`, `otros`), nunca inventado para las que sí tienen costo pero les falta precio — ese caso usa el estado "no calculable" a nivel de agregación (FR-043), no un valor en esta columna.
- `latency_ms`: SIEMPRE poblado, incluso si la fase falló o no tuvo costo (Constitución IV).
- `started_at_offset_ms`: desplazamiento desde el inicio de la petición — permite dibujar la cascada de tiempos sin recalcular nada en el frontend.
- `seq`: orden de ejecución dentro de la petición.
- `pricing_version`: versión de `pricing.yaml` vigente al momento de la llamada (Constitución VIII).

**Regla de cuadre (Constitución IV, SC-005)**: `Σ(phase_events.latency_ms de una petición)` incluyendo `otros` DEBE igualar el reloj de pared total de esa petición con margen < 5 ms. `phase` = `otros` se calcula al cerrar la petición como `reloj_de_pared_total − Σ(fases medidas)` (decisión de diseño #5), nunca se mide directamente.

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
| `pricing.yaml` | Tabla de precios por modelo/unidad + fecha de consulta a la página de precios de Bedrock | Capa de `metering` (todas las fases con costo) |
| `attributes.yaml` | Enums cerrados de la sección anterior | Módulo 1 (validación de enriquecimiento) |
| `models.yaml` | Identificador de modelo por slot (los 5 de research.md), pesos de fusión de vectores por modo (decisión #1), umbral de confianza de descomposición, umbral mínimo de similitud, umbral de distancia de pHash para dedup | Todos los módulos que llaman un modelo o hacen búsqueda |

## Fusión de vectores

```
modo texto      0.7 * texto  +  0.3 * imagen
modo similares  0.3 * texto  +  0.7 * imagen
modo refinar    0.7 * texto  +  0.3 * imagen
```

Ver research.md "Decisión de diseño 1" para el razonamiento. Los coeficientes viven en `models.yaml`, no aquí ni en código — esta tabla es la referencia documental, no la fuente de verdad en tiempo de ejecución.

## Interfaz única de búsqueda

`search(vector, filtros, k)` es el único punto de acceso a la capacidad de recuperación por similitud (FR-017 del spec). Ningún otro módulo del backend toca las matrices numpy directamente — todo lo que necesita recuperar candidatos (Módulo 3, Módulo 4 en modo similares y en modo refinar) pasa por esta función. Esto es lo que permite sustituir numpy en memoria por S3 Vectors/OpenSearch más adelante (documento fuente §6 "Escala") sin tocar los módulos de negocio que la consumen.
