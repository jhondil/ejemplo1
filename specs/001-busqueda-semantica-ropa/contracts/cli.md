# CLI Contracts: Copiloto de Búsqueda Semántica de Ropa

Comandos de operador — User Stories 1 y 6, expuestos como módulos ejecutables bajo `app/cli` (documento fuente §5 "Entorno Python — uv"), ya listados como convención del proyecto en `CLAUDE.md`:

```
uv run python -m app.cli.acquire
uv run python -m app.cli.enrich
uv run python -m app.cli.reindex
uv run python -m app.cli.evaluate
uv run python -m app.cli.costs
```

Vía Docker (mismo entorno que producción): anteponer `docker compose run --rm back` a cualquiera de los anteriores.

## Fallos de modelo durante una corrida (`acquire`, `enrich`, `evaluate`)

Los cuatro comandos que llaman a un modelo por ítem — `acquire` en la cascada de extracción nivel 3, `enrich` en la llamada al modelo de visión, `reindex` en la generación de cada vector, `evaluate` en cada consulta contra el pipeline real — enfrentan dos situaciones distintas cuando una llamada **falla del todo**: `model_unavailable`, `model_timeout`, o `model_throttled` con los reintentos del adaptador ya agotados (contracts/api.md §Contrato de error único). Esto es distinto de que el modelo responda algo inválido o incompleto — ese caso ya tiene su propio tratamiento por comando (campo `null` en la cascada, reintento único + `needs_review` en enriquecimiento).

**Fallo aislado** — mismo precedente que el bloqueo anti-bot de `acquire`: el ítem afectado se descarta o queda sin procesar según el comando, el fallo se registra, y la corrida continúa con el siguiente ítem. En el reporte final, un ítem descartado o pendiente por **fallo de modelo** se cuenta y se lista **por separado** de uno descartado por **datos inválidos** — son problemas distintos: el primero tiene sentido reintentarlo (el modelo puede volver a estar disponible), el segundo no (la página nunca va a tener esos datos, o el valor nunca va a caer dentro del enum).

**Caída sostenida**: cada llamada fallida incrementa un contador de fallos *consecutivos* del comando en curso (cualquier llamada exitosa lo resetea a cero). Si el contador alcanza un umbral configurable en `config/models.yaml` (por defecto **5**), la corrida se **aborta de inmediato** en vez de agotar el resto de los ítems contra un proveedor que evidentemente no va a responder. El mensaje final deja explícito que la corrida se abortó por fallos consecutivos de modelo — nunca se reporta como un cierre normal.

**Constitución IV en ambos casos**: cada llamada fallida ya pasó por `metering.instrument()` antes de que el comando decida descartar el ítem o abortar la corrida — abortar nunca implica saltarse el registro en `phase_events`; el costo de las llamadas que sí alcanzaron a consumir unidades antes de fallar queda igual.

**Código de salida**: un fallo aislado (por debajo del umbral) es una advertencia visible, no un fallo de proceso — la corrida sigue devolviendo `0`, igual que el precedente de `acquire` con menos de 300 productos. Abortar por caída sostenida **sí** es un fallo de proceso — la corrida no completó su trabajo —, así que devuelve un código de salida distinto de `0`.

## `acquire`

Ejecuta el Módulo 0 completo — User Story 1.

**Entrada**: `config/sources.yaml` (3-5 tiendas + categoría objetivo cada una). Sin argumentos de línea de comandos adicionales necesarios para el camino normal.

**Comportamiento**: descubre URLs de producto, aplica la cascada de extracción respetando `robots.txt` y el rate limit por dominio, valida/descarta/deduplica, escribe en `products`.

**Salida** (Reporte de adquisición, entidad del spec): al finalizar, imprime:
- productos intentados, incorporados y descartados **por datos inválidos**, con motivo, por producto descartado (FR-011)
- productos descartados o con campos pendientes **por fallo de modelo** en el nivel 3 de la cascada — contados y listados aparte de los anteriores (§Fallos de modelo)
- por cada dominio abandonado por bloqueo, el motivo (FR-007)
- si el total incorporado es menor a 300: una advertencia explícita indicando cuántos faltan y de qué tiendas se obtuvo menos de lo esperado (FR-012) — la corrida **no** falla con código de salida de error solo por no alcanzar el mínimo; el criterio de "válida" es de negocio (advertencia visible), no un fallo de proceso
- si la corrida se abortó por fallos de modelo consecutivos (§Fallos de modelo): el aviso explícito de aborto, nunca reportado como cierre normal

El reporte se imprime en **texto plano** legible por humano, no JSON: es un comando de operador ejecutado interactivamente (CLAUDE.md) y ningún consumidor programático está declarado en el spec — texto plano es la forma más simple que cumple FR-011/FR-012 sin comprometerse a un esquema de salida que nadie más consume.

**Código de salida**: `0` en un cierre normal, incluida cualquier advertencia (volumen insuficiente, fallos de modelo aislados); distinto de `0` ante un fallo real del proceso (p. ej. `sources.yaml` inválido) **o** ante un aborto por fallos de modelo consecutivos (§Fallos de modelo).

## `enrich`

Ejecuta el Módulo 1 — enriquecimiento visual de los productos ya adquiridos.

**Entrada**: productos en `products` sin fila en `attributes`, o con fila marcada para reprocesar.

**Comportamiento**: llama al modelo de visión por producto, valida contra `config/attributes.yaml`, reintenta una vez ante valor fuera de enum, cachea por `image_hash` (FR-015) para nunca reprocesar una imagen ya enriquecida. Si la llamada al modelo falla del todo (no responde valor fuera de enum, sino que la llamada misma falla — §Fallos de modelo), el producto queda sin fila en `attributes` y se reintenta solo, automáticamente, en la próxima corrida de `enrich` — no requiere ninguna cola ni marca especial, porque este comando ya solo procesa productos sin fila en `attributes`.

**Salida**: conteo de productos enriquecidos, cacheados (sin llamada nueva), marcados para revisión por atributo indeterminado tras el reintento (FR-014), y **por separado** cuántos quedaron sin enriquecer por fallo de modelo (§Fallos de modelo).

**Código de salida**: `0` en cierre normal, incluidos fallos de modelo aislados; distinto de `0` si la corrida se abortó por fallos de modelo consecutivos (§Fallos de modelo).

## `reindex`

Ejecuta el Módulo 2 — construye/reconstruye los vectores del catálogo.

**Entrada**: productos con fila en `attributes`. Como `reindex` reconstruye el catálogo completo en cada corrida — no es incremental como `enrich` —, un producto que falló en una corrida anterior vuelve a intentarse automáticamente en la siguiente, sin marca ni cola especial.

**Comportamiento**: genera los dos vectores por producto (imagen, texto enriquecido), los guarda como BLOB en `embeddings`. **Sí requiere reiniciar el backend**: data-model.md especifica que las matrices numpy se cargan a memoria "al arrancar" — no hay recarga en caliente del índice en ningún punto de este plan, y añadir un endpoint de recarga sería una funcionalidad nueva no pedida. El comando lo indica explícitamente en su último mensaje de salida.

**Los dos vectores son atómicos por producto**: un producto solo escribe fila(s) en `embeddings` si **ambos** vectores — imagen y texto — se generaron con éxito en esta corrida. Si uno tiene éxito y el otro falla del todo (§Fallos de modelo), el que sí se generó se descarta sin escribirse: nunca se guarda una fila parcial, porque un producto con un solo vector rompería la fusión ponderada (decisión de diseño #1), que necesita los dos siempre. Si el producto ya tenía vectores de una corrida anterior exitosa, esa corrida fallida **no los toca** — se conservan intactos hasta que una corrida futura logre regenerar el par completo; si nunca tuvo vectores, simplemente sigue sin tenerlos. El contador de fallos consecutivos de §Fallos de modelo cuenta cada llamada de generación fallida (imagen o texto, cualquiera de las dos), y cualquier llamada exitosa lo resetea.

**Salida**: conteo de vectores generados, dimensión y versión de modelo usada, y **por separado** cuántos productos quedaron sin reindexar (o con sus vectores anteriores intactos) por fallo de modelo (§Fallos de modelo).

**Código de salida**: `0` en cierre normal, incluidos fallos de modelo aislados; distinto de `0` si la corrida se abortó por fallos de modelo consecutivos (§Fallos de modelo).

## `evaluate`

Ejecuta el Módulo 5 — User Story 6. Cubre FR-034, FR-035.

**Entrada**: el conjunto fijo de 30-50 consultas de referencia con resultados esperados (fixture versionado, no tabla de producción — ver data-model.md).

**Comportamiento**: corre cada consulta de referencia contra el pipeline real de búsqueda (mismo camino que `POST /api/search`), compara los resultados obtenidos contra los esperados. Si una consulta falla porque la llamada a un modelo falla del todo (§Fallos de modelo) — no porque el resultado sea de baja calidad —, esa consulta se clasifica como **`error`**, aparte de acierto/fallo, y se **excluye** del cálculo de la métrica de acierto: contarla como fallo mezclaría una señal de calidad de búsqueda con una de infraestructura caída.

**Salida**: la métrica de acierto agregada (sobre las consultas sin `error`), el conteo de consultas en `error` por separado, y — para poder comparar contra la corrida anterior (FR-035) — la corrida queda registrada como un **archivo JSON con timestamp en `back/data/eval_runs/`** (dentro del volumen persistente de datos, Constitución IX), no una tabla nueva de SQLite: data-model.md ya cerró el esquema en seis tablas, y el historial de corridas de evaluación es un artefacto de iteración de prompts, no un dato de catálogo ni de costo por consulta — no encaja en ninguno de los dos buckets que la Constitución V exige mantener separados. Antes de escribir la corrida nueva, el comando lee el archivo más reciente del directorio para mostrar el delta. Una corrida **abortada** por fallos de modelo consecutivos (§Fallos de modelo) no se guarda en `eval_runs/` — no hay métrica completa que sea comparable contra corridas anteriores; se reporta en pantalla y nada más.

**Código de salida**: `0` en cierre normal, incluidas consultas en `error` aisladas; distinto de `0` si la corrida se abortó por fallos de modelo consecutivos.

## `costs`

Expone la porción de Módulo 6 que el spec reserva para operador — FR-047: costo histórico acumulado y costo promedio por consulta, desde línea de comandos (distinto de `GET /api/costs/session`, que es el acumulado de la sesión del frontend).

**Comportamiento**: agrega siempre directamente sobre `phase_events` — nunca sumando `query_log.cost_micro_usd`, que puede ser un total parcial indistinguible de uno completo (ver data-model.md §"El mismo problema un nivel más arriba"). Todo `phase_events` con `query_id IS NOT NULL` de toda la vida del catálogo (no solo la sesión actual del frontend) da el costo histórico total (`SUM(cost_micro_usd)`, que excluye por construcción las filas `cost_status = no_calculable`) y el promedio por consulta; `phase_events` con `query_id IS NULL` da, por separado, el costo único de catálogo — mismos dos buckets disjuntos que en el endpoint HTTP (Constitución V). Además cuenta cuántas consultas históricas tienen al menos una fase `cost_status = no_calculable` (`COUNT(DISTINCT query_id)` sobre esas filas), para que un total parcial nunca se reporte como si fuera completo (FR-043 a nivel de agregado).

**Salida**: costo histórico total, costo promedio por consulta, **cuántas de las consultas históricas tienen costo incompleto** (no solo el número agregado), costo único de catálogo con su desglose por fase y costo por producto indexado (mismo contenido conceptual que el bloque `catalog` de `GET /api/costs/session`, pero sobre todo el histórico, no una sesión).
