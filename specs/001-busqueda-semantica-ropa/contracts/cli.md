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

## `acquire`

Ejecuta el Módulo 0 completo — User Story 1.

**Entrada**: `config/sources.yaml` (3-5 tiendas + categoría objetivo cada una). Sin argumentos de línea de comandos adicionales necesarios para el camino normal.

**Comportamiento**: descubre URLs de producto, aplica la cascada de extracción respetando `robots.txt` y el rate limit por dominio, valida/descarta/deduplica, escribe en `products`.

**Salida** (Reporte de adquisición, entidad del spec): al finalizar, imprime:
- productos intentados, incorporados y descartados con motivo por producto descartado (FR-011)
- por cada dominio abandonado por bloqueo, el motivo (FR-007)
- si el total incorporado es menor a 300: una advertencia explícita indicando cuántos faltan y de qué tiendas se obtuvo menos de lo esperado (FR-012) — la corrida **no** falla con código de salida de error solo por no alcanzar el mínimo; el criterio de "válida" es de negocio (advertencia visible), no un fallo de proceso.

El reporte se imprime en **texto plano** legible por humano, no JSON: es un comando de operador ejecutado interactivamente (CLAUDE.md) y ningún consumidor programático está declarado en el spec — texto plano es la forma más simple que cumple FR-011/FR-012 sin comprometerse a un esquema de salida que nadie más consume.

**Código de salida**: `0` en un cierre normal (incluso con advertencia de volumen insuficiente); distinto de `0` solo ante un fallo real del proceso (p. ej. `sources.yaml` inválido).

## `enrich`

Ejecuta el Módulo 1 — enriquecimiento visual de los productos ya adquiridos.

**Entrada**: productos en `products` sin fila en `attributes`, o con fila marcada para reprocesar.

**Comportamiento**: llama al modelo de visión por producto, valida contra `config/attributes.yaml`, reintenta una vez ante valor fuera de enum, cachea por `image_hash` (FR-015) para nunca reprocesar una imagen ya enriquecida.

**Salida**: conteo de productos enriquecidos, cacheados (sin llamada nueva) y marcados para revisión por atributo indeterminado tras el reintento (FR-014).

## `reindex`

Ejecuta el Módulo 2 — construye/reconstruye los vectores del catálogo.

**Entrada**: productos con fila en `attributes`.

**Comportamiento**: genera los dos vectores por producto (imagen, texto enriquecido), los guarda como BLOB en `embeddings`. **Sí requiere reiniciar el backend**: data-model.md especifica que las matrices numpy se cargan a memoria "al arrancar" — no hay recarga en caliente del índice en ningún punto de este plan, y añadir un endpoint de recarga sería una funcionalidad nueva no pedida. El comando lo indica explícitamente en su último mensaje de salida.

**Salida**: conteo de vectores generados, dimensión y versión de modelo usada.

## `evaluate`

Ejecuta el Módulo 5 — User Story 6. Cubre FR-034, FR-035.

**Entrada**: el conjunto fijo de 30-50 consultas de referencia con resultados esperados (fixture versionado, no tabla de producción — ver data-model.md).

**Comportamiento**: corre cada consulta de referencia contra el pipeline real de búsqueda (mismo camino que `POST /api/search`), compara los resultados obtenidos contra los esperados.

**Salida**: la métrica de acierto agregada, y — para poder comparar contra la corrida anterior (FR-035) — la corrida queda registrada como un **archivo JSON con timestamp en `back/data/eval_runs/`** (dentro del volumen persistente de datos, Constitución IX), no una tabla nueva de SQLite: data-model.md ya cerró el esquema en seis tablas, y el historial de corridas de evaluación es un artefacto de iteración de prompts, no un dato de catálogo ni de costo por consulta — no encaja en ninguno de los dos buckets que la Constitución V exige mantener separados. Antes de escribir la corrida nueva, el comando lee el archivo más reciente del directorio para mostrar el delta.

## `costs`

Expone la porción de Módulo 6 que el spec reserva para operador — FR-047: costo histórico acumulado y costo promedio por consulta, desde línea de comandos (distinto de `GET /api/costs/session`, que es el acumulado de la sesión del frontend).

**Comportamiento**: agrega siempre directamente sobre `phase_events` — nunca sumando `query_log.cost_micro_usd`, que puede ser un total parcial indistinguible de uno completo (ver data-model.md §"El mismo problema un nivel más arriba"). Todo `phase_events` con `query_id IS NOT NULL` de toda la vida del catálogo (no solo la sesión actual del frontend) da el costo histórico total (`SUM(cost_micro_usd)`, que excluye por construcción las filas `cost_status = no_calculable`) y el promedio por consulta; `phase_events` con `query_id IS NULL` da, por separado, el costo único de catálogo — mismos dos buckets disjuntos que en el endpoint HTTP (Constitución V). Además cuenta cuántas consultas históricas tienen al menos una fase `cost_status = no_calculable` (`COUNT(DISTINCT query_id)` sobre esas filas), para que un total parcial nunca se reporte como si fuera completo (FR-043 a nivel de agregado).

**Salida**: costo histórico total, costo promedio por consulta, **cuántas de las consultas históricas tienen costo incompleto** (no solo el número agregado), costo único de catálogo con su desglose por fase y costo por producto indexado (mismo contenido conceptual que el bloque `catalog` de `GET /api/costs/session`, pero sobre todo el histórico, no una sesión).
