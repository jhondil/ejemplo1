# API Contracts: Copiloto de Búsqueda Semántica de Ropa

Extraído del documento fuente §5 "Contratos de API", validado con Pydantic en `app/schemas/`. Estos son los contratos que el frontend consume; su forma agnóstica de implementación ya estaba descrita en spec.md como comportamiento observable (User Stories 2-5), aquí se fija la forma exacta.

## `GET /api/products`

Lista paginada del catálogo, usada por la pantalla inicial antes de cualquier búsqueda.

```
GET /api/products?limit=60&offset=0
  -> { items: [ProductCard], total: int }
```

## `POST /api/search`

Búsqueda por texto libre — User Story 2. Cubre FR-018 a FR-024.

```
POST /api/search
  { query: string }
  -> { interpretation: string, is_metaphor: bool,
       confidence: float,
       status: 'ok' | 'needs_clarification' | 'low_confidence_results',
       clarification: string | null,
       items: [ProductCard],
       cost: Cost, timing: Timing }
```

**Ramas de estado** (Constitución VII / FR-022 / FR-023):
- `needs_clarification`: la confianza de la descomposición está bajo el umbral configurado (`config/models.yaml`). `clarification` trae la pregunta concreta; `items` viene vacío. No se ejecuta recuperación.
- `low_confidence_results`: la descomposición fue suficientemente confiable pero ningún candidato supera el umbral mínimo de similitud. `items` viene vacío; el frontend antepone un aviso.
- `ok`: camino normal, `items` trae hasta 20 resultados ordenados por relevancia (FR-024).

`interpretation` se transmite tan pronto está disponible (FR-056), antes de que el resto de la consulta termine — el detalle de transporte (SSE/streaming HTTP) se decide en `/speckit-tasks`, este contrato solo fija que el campo existe y su semántica.

## `POST /api/similar`

Similares desde un producto — User Story 3. Cubre FR-025.

```
POST /api/similar
  { product_id: int, limit: int }
  -> { items: [ProductCard], cost: Cost, timing: Timing }
```

`items` nunca incluye `product_id` (exclusión del producto de origen, FR-025).

## `POST /api/refine`

Refinamiento conversacional — User Story 4. Cubre FR-026 a FR-031.

```
POST /api/refine
  { product_id: int | null,
    refinements: [Refinement],
    instruction: string }
  -> { interpretation: string,
       refinements: [Refinement],
       items: [ProductCard],
       cost: Cost, timing: Timing }
```

- `product_id: null` es el estado "producto de origen soltado" (FR-030) — la búsqueda continúa solo con `refinements`.
- Cuando la instrucción no es interpretable (FR-031): `interpretation` describe el problema y `refinements` se devuelve igual a como llegó (sin cambios) más un campo adicional con las características modificables — forma exacta a definir en `/speckit-tasks` junto con el schema Pydantic de error.
- Quitar un refinamiento (FR-029) es responsabilidad del frontend: reenvía `refinements` sin el elemento quitado: el backend siempre recalcula desde el arreglo recibido, nunca mantiene estado de refinamientos entre peticiones.

## `GET /api/costs/session`

Acumulado de sesión — User Story 5. Cubre FR-038, FR-039, FR-041, FR-042, FR-046, FR-047 (la porción expuesta por HTTP; FR-047 también tiene su vía CLI, ver `cli.md`).

```
GET /api/costs/session
  -> { queries: int, total_usd: float,
       avg_per_query_usd: float,
       per_1000_usd: float,
       tokens_in: int, tokens_out: int, docs: int,
       catalog: { one_time_usd: float, products: int,
                  usd_per_product: float,
                  phases: [ { phase: string, tokens_in: int,
                              tokens_out: int, usd: float } ] },
       latency_p50_ms: int, latency_p95_ms: int,
       pricing_version: string,
       pricing_date: string }
```

`catalog` es siempre un bloque separado (Constitución V, FR-037) — nunca se suma a `total_usd`, que es exclusivamente el acumulado por consulta de la sesión.

## Tipos compartidos

```
Timing       { total_ms: int, budget_ms: int, pct_of_budget: float,
               phases: [ { phase: string, executor: string, seq: int,
                           offset_ms: int, duration_ms: int } ] }

Cost         { total_usd: float, per_1000_usd: float, calculable: bool,
               pricing_date: string,
               breakdown: [ { phase: string, model_id: string,
                              units_in: int | null, units_out: int | null,
                              unit_kind: 'tokens' | 'imagenes' | 'documentos' | null,
                              usd: float | null, pct_of_total: float | null } ] }

ProductCard  { id: int, title: string, price: float, currency: string,
               image_url: string, source_url: string, retailer: string,
               score: float }

Refinement   { label: string, field: string, value: string,
               kind: 'attribute' | 'filter' }
```

`Cost.calculable = false` es la representación del estado "no calculable" (FR-043): cuando ocurre, `usd`/`pct_of_total` de la(s) fase(s) afectada(s) van `null`, nunca `0`.

Las respuestas de `/api/search`, `/api/similar` y `/api/refine` incluyen siempre `cost` y `timing` con estas formas — es lo que le permite al frontend actualizar el panel de costos automáticamente tras cualquier operación (User Story 5, Flujo 4 del documento fuente).

## Errores transversales

No cubiertos explícitamente por el documento fuente — a definir el detalle exacto (códigos HTTP, forma del cuerpo de error) en `/speckit-tasks`: qué pasa ante un `product_id` inexistente en `/api/similar` o `/api/refine`, y ante fallos de infraestructura (Bedrock no disponible, timeout). El contrato mínimo que sí es normativo por la constitución: una llamada a modelo que falla tras consumir tokens igual se refleja en `phase_events` y por tanto en el `cost` que eventualmente se reporte (Constitución IV), incluso si la petición HTTP termina en error.
