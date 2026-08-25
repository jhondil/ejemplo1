# Quickstart: Copiloto de Búsqueda Semántica de Ropa

Guía de validación end-to-end. No duplica el esquema (`data-model.md`) ni los contratos (`contracts/`) — los referencia. Cada bloque se corresponde con un paso del "Orden de implementación sugerido" en `plan.md` y con los criterios de aceptación del demo.

## Prerrequisitos

- Credenciales de AWS con acceso a Bedrock Runtime en `us-east-1` (los 5 slots de modelo, ver `research.md`), puestas en `.env` a partir de `.env.example` — nunca commiteadas (Constitución XI).
- `config/sources.yaml` con 3-5 tiendas y su categoría objetivo ya editado (documento fuente Flujo 0, paso 1).
- Docker + Docker Compose, o `uv` y `npm` para desarrollo local sin Docker (ambos modos deben funcionar).

## Validación 1 — Construir el catálogo (User Story 1)

```
docker compose run --rm back uv run python -m app.cli.acquire
docker compose run --rm back uv run python -m app.cli.enrich
docker compose run --rm back uv run python -m app.cli.reindex
```

**Resultado esperado** (contracts/cli.md):
- El reporte de `acquire` muestra intentados/incorporados/descartados con motivo.
- Si el total incorporado es menor a 300, aparece la advertencia explícita de déficit (FR-012) — en ese caso, ajustar `sources.yaml` (más tiendas, categoría más densa) y repetir antes de continuar.
- `enrich` reporta productos enriquecidos y ninguno reprocesado si se corre una segunda vez sobre el mismo catálogo (caché por hash, FR-015).
- `reindex` reporta la cantidad de vectores generados (2 por producto incorporado).

## Validación 2 — Levantar el sistema completo

```
cp .env.example .env   # completar credenciales de AWS antes de continuar
docker compose build
docker compose up -d
```

**Resultado esperado**: ambos servicios (`back`, `front`) arriba; el frontend accesible en el navegador sin pasos manuales adicionales (criterio de aceptación 10 del documento fuente).

## Validación 3 — Búsqueda semántica, incluidas metáforas (User Story 2)

En el frontend, tres consultas distintas, al menos una metafórica (p. ej. "algo fresco tipo caipiriña", documento fuente §1):

**Resultado esperado** (SC-001, contracts/api.md `POST /api/search`):
- La línea de interpretación aparece antes de que termine el resto de la respuesta (FR-056).
- Los resultados corresponden a la intención descrita, a juicio de un evaluador humano.
- Una consulta con exclusión ("sin estampado") nunca devuelve resultados con esa característica.
- Una consulta deliberadamente ambigua produce `needs_clarification`, no una adivinanza.

## Validación 4 — Similares y refinamiento (User Stories 3-4)

1. Abrir un producto de los resultados → pedir similares.
2. Con un producto de origen activo, escribir "igual pero manga larga y sin estampado".
3. Quitar uno de los dos chips generados.
4. Soltar el producto de origen y seguir viendo resultados solo con el atributo restante.
5. Abrir el enlace a la tienda original desde cualquier tarjeta.

**Resultado esperado** (SC-002): la cadena completa buscar → abrir producto → ver similares → refinar dos veces → abrir el link funciona sin recargar la página ni abrir pestañas nuevas.

## Validación 5 — Transparencia de costos y tiempos (User Story 5)

Tras cualquiera de las consultas anteriores, abrir el panel de costos (inicialmente contraído, FR-054) y expandirlo.

**Resultado esperado**:
- Costo de la última consulta + extrapolación a 1.000 consultas (FR-039).
- Desglose por fase con unidades de entrada/salida y costo simultáneos (FR-040).
- Bloque de catálogo separado, nunca sumado al acumulado por consulta (FR-037, Constitución V) — comparar visualmente contra el resultado de `costs` (Validación 7).
- Fecha de vigencia de precios visible (FR-042).
- Vista de tiempos con cascada; mismos colores por fase que la vista de costos (FR-055).
- La suma de los tramos de tiempo coincide con el total de la petición (criterio de aceptación 9 del documento fuente, SC-005) — verificable comparando `timing.phases` contra `timing.total_ms` en la respuesta cruda si se quiere una comprobación exacta más allá de lo visual.

## Validación 6 — Evaluación reproducible (User Story 6)

```
uv run python -m app.cli.evaluate
```

**Resultado esperado**: una métrica de acierto (SC-003). Repetir el comando sin cambiar nada produce la misma métrica.

## Validación 7 — Costos desde CLI

```
uv run python -m app.cli.costs
```

**Resultado esperado**: costo histórico acumulado, costo promedio por consulta, y costo único de catálogo con su costo por producto indexado (FR-041, FR-047) — el número de catálogo debe coincidir con el bloque `catalog` mostrado en el frontend (Validación 5).

## Validación 8 — Persistencia del catálogo (Constitución IX, SC-009)

```
docker compose down
docker compose up -d
```

**Resultado esperado**: el catálogo (productos, atributos, imágenes, vectores) sigue disponible sin repetir adquisición/enriquecimiento/indexación — verificar contando productos vía `GET /api/products` antes y después. **Nunca ejecutar `docker compose down -v`** para esta prueba: eso es precisamente la operación que la Constitución IX prohíbe.

## Validación 9 — Cuadre exacto de costos (criterio de aceptación 6)

Tomar el `id` de una fila reciente de `query_log` y comparar su `cost_micro_usd` contra la suma de `cost_micro_usd` de sus `phase_events` asociadas (`WHERE query_id = :id`) — deben coincidir exactamente (Constitución IV, SC-004). Verificable por inspección directa de la base SQLite en `back/data/` o mediante un test de contrato dedicado (`back/tests/contract/`).
