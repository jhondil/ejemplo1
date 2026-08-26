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

**Transporte** (FR-056): la respuesta es `Content-Type: application/x-ndjson` — un objeto JSON por línea, exactamente dos líneas, sin infraestructura de streaming adicional (sin SSE, sin conexión persistente). Cada línea se envía (`flush`) en cuanto está lista:

```
POST /api/search
  { query: string }

  -> línea 1, tan pronto termina la descomposición:
     { part: 'interpretation', interpretation: string, is_metaphor: bool, confidence: float }

  -> línea 2, al terminar el resto del pipeline:
     { part: 'result', status: 'ok' | 'needs_clarification' | 'low_confidence_results',
       clarification: string | null,
       items: [ProductCard],
       cost: Cost, timing: Timing }

  -> línea 2, alternativa si algo falla después de enviar la línea 1:
     { part: 'error', error: string, message: string, cost: Cost | null, request_id: string }
```

El cliente distingue cada parte por el campo `part` — nunca por el orden ni por la forma. La línea 1 se envía siempre, en las tres ramas de `status`, porque `interpretation`/`is_metaphor`/`confidence` ya existen en cuanto termina la descomposición, incluso cuando el resultado final va a ser `needs_clarification`. El cliente DEBE leer el cuerpo de forma incremental (p. ej. `response.body.getReader()`) — nunca `response.json()` sobre el cuerpo completo: eso cumpliría la forma del contrato pero no el propósito de FR-056, porque la interpretación llegaría a tiempo pero se renderizaría tarde igual.

**Ramas de estado** (Constitución VII / FR-022 / FR-023), en la línea 2:
- `needs_clarification`: la confianza de la descomposición está bajo el umbral configurado (`config/models.yaml`). `clarification` trae la pregunta concreta; `items` viene vacío. No se ejecuta recuperación.
- `low_confidence_results`: la descomposición fue suficientemente confiable pero ningún candidato supera el umbral mínimo de similitud. `items` viene vacío; el frontend antepone un aviso.
- `ok`: camino normal, `items` trae hasta 20 resultados ordenados por relevancia (FR-024).

Errores después de la línea 1: ver §Contrato de error único → "Errores dentro de una respuesta ya en streaming".

## `POST /api/similar`

Similares desde un producto — User Story 3. Cubre FR-025.

```
POST /api/similar
  { product_id: int, limit: int }
  -> { items: [ProductCard], cost: Cost, timing: Timing }
```

`items` nunca incluye `product_id` (exclusión del producto de origen, FR-025).

Respuesta única (no fragmentada) — no hay campo que streamear aquí. Errores (`product_id` inexistente, modelo no disponible/timeout/limitado por tasa): ver §Contrato de error único, código HTTP normal con el cuerpo `Error`.

**¿Necesita un `status` como `low_confidence_results`?** No. A diferencia de la búsqueda por texto o el refinamiento, `similar` no describe una intención abierta que el catálogo podría no satisfacer — parte de un producto que ya existe en el catálogo y ordena el resto del catálogo por cercanía a ese producto. Con el mínimo de 300 productos que exige FR-012, siempre hay al menos otro producto que rankear, así que "no hay nada parecido" no es un estado alcanzable de la misma manera que en una búsqueda de texto libre. Este endpoint siempre devuelve su top-K por similitud, sin piso de calidad — un match débil en el fondo de la lista sigue siendo información válida en un contexto de "quizás te interese", a diferencia de un resultado de búsqueda que no corresponde a lo que el comprador pidió. Ningún FR ni criterio de aceptación de User Story 3 exige lo contrario.

## `POST /api/refine`

Refinamiento conversacional — User Story 4. Cubre FR-026 a FR-031.

**Transporte**: mismo mecanismo NDJSON de dos líneas que `POST /api/search` — FR-056 aplica igual aquí: `interpretation` está disponible en cuanto se traduce la instrucción, antes de reembeber y buscar.

```
POST /api/refine
  { product_id: int | null,
    refinements: [Refinement],
    instruction: string }

  -> línea 1, tan pronto se traduce la instrucción:
     { part: 'interpretation', interpretation: string }

  -> línea 2, al terminar el resto del pipeline:
     { part: 'result', status: 'ok' | 'not_interpretable' | 'low_confidence_results',
       refinements: [Refinement],
       modifiable_attributes: [ModifiableAttribute] | null,
       items: [ProductCard],
       cost: Cost, timing: Timing }

  -> línea 2, alternativa si algo falla después de la línea 1:
     { part: 'error', error: string, message: string, cost: Cost | null, request_id: string }
```

- `product_id: null` es el estado "producto de origen soltado" (FR-030) — la búsqueda continúa solo con `refinements`.
- `status: 'not_interpretable'` (FR-031): la línea 1 (`interpretation`) ya describe el problema en lenguaje natural; `refinements` se devuelve igual a como llegó, sin cambios; `items` refleja los resultados de los `refinements` tal como llegaron, sin aplicar la instrucción no interpretada, para que la grilla no se vacíe solo porque una instrucción no se entendió.
- `status: 'low_confidence_results'` (FR-023, Constitución VII — mismo significado que en `POST /api/search`, mismo nombre de valor a propósito): la instrucción sí se tradujo correctamente — la línea 1 ya lo refleja —, la búsqueda se ejecutó con los `refinements` actualizados, pero ningún candidato superó el umbral mínimo de similitud. `refinements` incluye el refinamiento recién traducido: se aplicó de verdad, así que su chip debe aparecer y el comprador puede quitarlo para relajar la búsqueda; `items` viene vacío. Refinar estrecha el catálogo con cada instrucción — no es un caso de borde: sobre unos cientos de productos, un par de refinamientos acumulados agota los candidatos con facilidad.
- `modifiable_attributes`: `null` cuando `status` es `'ok'` o `'low_confidence_results'` — poblado únicamente en `'not_interpretable'`, porque solo ahí tiene sentido decirle al comprador qué sí se puede modificar.
- Quitar un refinamiento (FR-029) es responsabilidad del frontend: reenvía `refinements` sin el elemento quitado: el backend siempre recalcula desde el arreglo recibido, nunca mantiene estado de refinamientos entre peticiones.

Errores después de la línea 1: ver §Contrato de error único.

## `GET /api/costs/session`

Acumulado de sesión — User Story 5. Cubre FR-038, FR-039, FR-041, FR-042, FR-046, FR-047 (la porción expuesta por HTTP; FR-047 también tiene su vía CLI, ver `cli.md`).

```
GET /api/costs/session
  -> { queries: int, total_usd: float,
       avg_per_query_usd: float,
       per_1000_usd: float,
       tokens_in: int, tokens_out: int, docs: int,
       catalog: { one_time_usd: float, products: int,
                  usd_per_product: float | null,
                  phases: [ { phase: string, tokens_in: int,
                              tokens_out: int, usd: float } ] },
       latency_p50_ms: int, latency_p95_ms: int,
       pricing_version: string,
       pricing_date: string }
```

`catalog` es siempre un bloque separado (Constitución V, FR-037) — nunca se suma a `total_usd`, que es exclusivamente el acumulado por consulta de la sesión.

`catalog.usd_per_product` es `null` cuando `catalog.products = 0` (antes de la primera adquisición) — no aplica, no es un cero legítimo: no hay ningún producto sobre el cual repartir `one_time_usd`. En cualquier otro caso es `one_time_usd / products`. Mismo criterio que ya usa `Cost`/`breakdown` en el resto del contrato: `0` es un cero real, `null` es "no aplica o no se pudo calcular".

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

ModifiableAttribute { field: string, label: string }
```

`Timing.pct_of_budget` y `Cost.breakdown[].pct_of_total` están en **puntos porcentuales (0-100)**, nunca en fracción (0-1) — un total igual al presupuesto es `pct_of_budget: 100.0`, no `1.0`. El frontend (Bloque 12-13) consume el valor directamente como porcentaje, sin multiplicar por 100.

`Cost.calculable = false` es la representación del estado "no calculable" (FR-043): cuando ocurre, `usd`/`pct_of_total` de la(s) fase(s) afectada(s) van `null`, nunca `0`.

Las respuestas de `/api/search`, `/api/similar` y `/api/refine` incluyen siempre `cost` y `timing` con estas formas — es lo que le permite al frontend actualizar el panel de costos automáticamente tras cualquier operación (User Story 5, Flujo 4 del documento fuente).

## Contrato de error único

Toda la API — `/api/products`, `/api/search`, `/api/similar`, `/api/refine`, `/api/costs/session` — devuelve el mismo cuerpo de error ante cualquier fallo. Ningún endpoint inventa el suyo.

```
Error { error: string, message: string, cost: Cost | null, request_id: string }
```

- `error`: código cerrado, uno de `malformed_request | product_not_found | model_unavailable | model_timeout | model_throttled | internal_error`.
- `message`: texto en español, seguro de mostrar al comprador u operador tal cual.
- `cost`: el objeto `Cost` (misma forma que en el resto de la API) reconstruido con lo que sí llegó a registrarse en `phase_events` para esta petición antes de fallar. `null` únicamente cuando la petición nunca alcanzó ninguna fase facturable (`malformed_request`, `product_not_found`) — nunca `null` para `model_unavailable`/`model_timeout` si alguna fase previa de la misma petición ya se había registrado y facturado. Esta es la aplicación literal de la Constitución IV a nivel de respuesta HTTP: una llamada que falla tras consumir tokens igual cuesta, y el cliente lo ve aunque la petición termine en error.
- `request_id`: identificador de correlación generado al **abrir** la petición — nunca derivado de una fila que podría no llegar a escribirse nunca. Ver "Origen de `request_id`" abajo para el mecanismo exacto por endpoint.

| HTTP | `error` | Cuándo | `cost` |
|---|---|---|---|
| 422 | `malformed_request` | El cuerpo de la petición no cumple el schema Pydantic — nunca se ejecuta nada facturable | `null` |
| 404 | `product_not_found` | `product_id` en `/api/similar` o `/api/refine` no existe en `products` — se verifica antes de llamar a cualquier modelo | `null` |
| 502 | `model_unavailable` | El proveedor de modelo respondió con error, está inalcanzable, o rechaza las credenciales | reconstruido desde los `phase_events` de esta petición hasta el punto de falla |
| 504 | `model_timeout` | El proveedor de modelo no respondió dentro del tiempo configurado | reconstruido desde los `phase_events` de esta petición hasta el punto de falla |
| 429 | `model_throttled` | El proveedor de modelo rechazó la llamada por límite de tasa, **después de agotar los reintentos internos del adaptador Bedrock** | reconstruido desde los `phase_events` de esta petición hasta el punto de falla |
| 500 | `internal_error` | Cualquier excepción **no prevista** por los cinco casos anteriores — un `IndexError` en la fusión de vectores, un error de SQLite, un bug. Es el caso más probable de todos: los otros cinco son fallos previstos, este es todo lo demás | reconstruido desde los `phase_events` de esta petición si alguna llegó a ejecutarse antes de la falla; `null` si ninguna lo hizo |

`422` es el código nativo de FastAPI para fallos de validación de request. Para que **todos** los errores respeten esta única forma — incluidos los que FastAPI genera solo, sin pasar por la lógica de un router —, el backend registra manejadores de excepciones globales que reformatean `RequestValidationError` y las excepciones tipadas de la capa Bedrock/`product_not_found` (y cualquier excepción no capturada, como último recurso → `internal_error`) al `Error` de arriba antes de responder. Sin esos manejadores, un fallo de validación saldría con el cuerpo por defecto de FastAPI (`{"detail": [...]}`), rompiendo la promesa de "un solo contrato" en el primer caso real que ocurra.

**`message` en `internal_error`**: nunca expone el tipo de excepción ni la traza — es un texto genérico y estable en español, del tipo "Ocurrió un error inesperado. Si persiste, repórtalo con este identificador: {request_id}". El detalle real (excepción, traza) se escribe en los logs de la aplicación, correlacionado por `request_id` — es información para el operador que lee logs, no para el cuerpo de la respuesta HTTP.

### Origen de `request_id`

Para `POST /api/search`, `POST /api/similar` y `POST /api/refine`: en cuanto la petición pasa la validación de schema, el router inserta la fila de `query_log` correspondiente como su **primera acción** — antes de cualquier llamada a un modelo —, con `mode` ya conocido y, según ese `mode`, `query` y/o `source_product_id` ya conocidos (`query`: `texto`/`refinar`; `source_product_id`: `similares`/`refinar` — ver data-model.md §`query_log`) y el resto de columnas en `NULL`. El `id` que SQLite asigna a esa fila en ese instante es `request_id`. Al cerrar la petición, esa misma fila se actualiza: con éxito, con los valores finales completos; ante cualquiera de los cinco errores previstos (`product_not_found`, `model_unavailable`, `model_timeout`, `model_throttled`) o el genérico `internal_error` que ocurra después de esa inserción, con lo que sí se alcanzó a calcular (`latency_ms` hasta el punto de falla, `cost_micro_usd` reconstruido desde `phase_events`, `decomposed_json`/`retrieved_ids`/`reranked_ids` si llegaron a existir). Ninguna fila de `phase_events` de la petición puede escribirse antes de que esta fila de `query_log` ya exista, porque `metering.instrument()` necesita un `query_id` válido para escribir la suya — así que `phase_events.query_id` nunca queda huérfano apuntando a una consulta inexistente, y los agregados de `costs` (que separan sus dos buckets por `query_id IS NULL`/`IS NOT NULL`, Constitución V) siguen operando exactamente igual, ahora sobre un `query_id` que siempre resuelve a una fila real.

Para `malformed_request` — en cualquier endpoint, incluidos los tres anteriores cuando el problema está en su propio cuerpo —: la petición nunca pasa la validación, el router nunca llega a ejecutarse, y no hay fila de `query_log` que insertar. Lo mismo aplica siempre a `/api/products` y `/api/costs/session`, que nunca escriben `query_log` ni con éxito. En estos dos casos `request_id` es un identificador de correlación de logs generado por el middleware de la petición, sin fila asociada en ninguna tabla — sirve para ubicar esa petición en los logs de la aplicación, no para buscarla en `query_log`.

**Dónde vive el reintento ante `throttling`**: exclusivamente en la capa de adaptadores Bedrock (`back/app/services/bedrock/client.py`) — backoff exponencial con un tope de intentos, antes de que la excepción de throttling llegue a cualquier router. `model_throttled` es lo que el cliente de la API ve únicamente cuando esos reintentos internos se agotan; ningún router ni endpoint vuelve a reintentar por su cuenta — hacerlo ahí también duplicaría tanto la espera como el costo de reintentar en dos capas distintas.

### Errores dentro de una respuesta ya en streaming (`POST /api/search`, `POST /api/refine`)

Estos dos endpoints empiezan a transmitir el cuerpo antes de saber si el resto de la operación va a tener éxito — el código de estado HTTP ya quedó fijado en `200` en cuanto se envía la línea 1, y un fallo posterior no puede convertirse en un `502`/`504` real porque los encabezados ya salieron. En ese caso el error se transmite como la línea 2 del cuerpo, con la misma forma `Error` de arriba, bajo el discriminador `part: 'error'` en vez de `part: 'result'`. Si el fallo ocurre *antes* de enviar la línea 1 (p. ej. la propia descomposición o traducción falla), sí se responde con el código HTTP normal de la tabla — la petición nunca llegó a comprometerse a un `200`.

Esto aplica a los seis códigos de la tabla sin excepción, incluido `internal_error`: un fallo no previsto (un `IndexError`, un error de SQLite) que ocurre después de la línea 1 se transmite igual como línea 2 con `part: 'error'` — nunca deja la conexión a medias ni expone una traza en el cuerpo.
