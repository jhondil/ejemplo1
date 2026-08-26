# Tasks: Copiloto de Búsqueda Semántica de Ropa

**Input**: `plan.md`, `spec.md`, `data-model.md`, `contracts/api.md`, `contracts/cli.md`, `research.md`, `quickstart.md`, `.specify/memory/constitution.md`

**Organización**: Por bloque del "Orden de implementación sugerido" de `plan.md` (14 bloques), no por user story — desviación deliberada del agrupamiento por defecto de este comando, pedida explícitamente porque la implementación va en sesiones secuenciales, una por bloque. Cada bloque trae su rango de IDs, de qué bloques depende, y a qué carpetas se limita. Las etiquetas `[US#]` se mantienen donde una tarea es claramente atribuible a una historia de usuario; los bloques de infraestructura compartida (1, 2, 3, 5, 7, 14) no llevan etiqueta.

**Tests**: Solo donde protegen algo que puede romperse en silencio — no un test por función. Sin tests de frontend.

**Revisión de esta versión**: se cerraron tres decisiones que `contracts/api.md` había diferido a este comando (transporte del streaming de `interpretation`, forma del error de refinamiento no interpretable, contrato de error único de toda la API), más otras tres encontradas diferidas en `contracts/cli.md` al revisar. Eso añadió 6 tareas nuevas y renumeró todo lo posterior a cada punto de inserción — el total pasó de 89 a 94 tareas. El Bloque 6 se expandió de 1 a 4 tareas con guía de composición del conjunto de evaluación.

**Revisión siguiente**: esas mismas correcciones habían dejado dos huecos sin cerrar — `POST /api/refine` no tenía equivalente de `low_confidence_results`, y el enum de errores no cubría *throttling*. Se cerraron ambos sin añadir tareas nuevas (T006, T014, T021, T062, T080, T081 se ampliaron in situ) — el total sigue en 94.

**Revisión siguiente**: una verificación final encontró dos huecos más — `catalog.usd_per_product` sin definir para catálogo vacío, y ningún comando de operador declaraba qué pasa cuando una llamada a Bedrock falla del todo a mitad de una corrida. Ambos cerrados sin tareas nuevas (T029, T033, T036, T039, T065, T066 se ampliaron in situ con la distinción fallo-de-modelo vs. datos-inválidos, el corte por fallos consecutivos, y el código de salida correspondiente) — el total sigue en 94.

**Revisión siguiente**: se cerró el hueco de `reindex` señalado explícitamente en la ronda anterior — mismo patrón que `enrich` (producto sin fila, reintento automático en la siguiente corrida, mismo contador y código de salida), más la regla de atomicidad entre los dos vectores por producto que `reindex` necesitaba y `enrich` no. T044, T045, T046, T049 se ampliaron in situ — el total sigue en 94.

**Revisión siguiente**: dos hallazgos de una revisión exhaustiva de contratos. (1) El enum de error único no tenía valor para un fallo interno no previsto — se agregó `internal_error` (500), sexto y último valor. (2) `request_id` podía apuntar a una fila de `query_log` que nunca se escribió, porque `query_log` se insertaba al final de la petición — se pasó a insertar al **abrir** la petición y actualizar al cerrar, con o sin éxito; esto también elimina de raíz el riesgo de `phase_events` huérfanas. T006, T021, T064, T067, T068 se ampliaron in situ; T071 se revisó y **no** necesitó cambios (ya agregaba directo sobre `phase_events`, nunca dependió del momento en que se escribe `query_log`). Sin tareas nuevas — el total sigue en 94.

**Revisión siguiente**: un valor del documento fuente no había llegado a los artefactos — la dimensión del embedding (1024) quedaba implícita solo en research.md, sin declararse en `config/models.yaml` ni en la tarea que escribe la columna `dim`. T010 y T046 se ampliaron in situ con el valor y su razón (reindexar todo el catálogo si cambia). Se agregó también, como referencia no normativa en el Bloque 4, que el objetivo real de adquisición es 500-800 productos, no el mínimo de 300 — sin tocar FR-012 ni el criterio de validez de la corrida. Sin tareas nuevas — el total sigue en 94.

## Formato

`- [ ] T### [P?] [US#?] Descripción con ruta de archivo (FR-### / Constitución art. si aplica)`

---

## Bloque 1: Scaffolding del backend (plan.md paso 1)

**Tareas**: T001–T006
**Depende de**: ninguno
**Carpetas**: `back/` (raíz, `app/main.py`; NO `app/services/**`, NO `config/*.yaml`, NO `app/cli/**`)

- [X] T001 Crear la estructura de carpetas de `back/` (`app/`, `app/schemas/`, `app/routers/`, `app/services/`, `app/prompts/`, `app/cli/`, `config/`, `data/`, `tests/{contract,integration,unit}`) según plan.md §Project Structure
- [X] T002 Crear `back/pyproject.toml`: metadata, `requires-python`, dependencias (`fastapi`, `uvicorn`, `pydantic`, `boto3` — research.md), grupo `dev` con `pytest`
- [X] T003 Fijar `back/.python-version` y ejecutar `uv sync` para generar `back/uv.lock` (Constitución VIII; Restricción técnica "Solo `uv`")
- [X] T004 Implementar arranque mínimo de FastAPI en `back/app/main.py`: endpoint de healthcheck, CORS habilitado para el origen de Vite en desarrollo
- [X] T005 Montar `back/data/images` como estático servido por FastAPI en `back/app/main.py` (FR-049)
- [X] T006 Implementar en `back/app/main.py` los manejadores de excepciones globales que traducen toda excepción esperada a la forma `Error` única de contracts/api.md §Contrato de error único: `RequestValidationError` → `422 malformed_request`; `ProductNotFoundError` → `404 product_not_found`; las excepciones tipadas de la capa Bedrock (no disponible / timeout / throttled agotado, ver T021) → `502`/`504`/`429` con `cost` reconstruido; cualquier excepción no capturada → `500 internal_error`, con un `message` genérico en español (nunca el tipo de excepción ni la traza) y el detalle real registrado en los logs de la aplicación, correlacionado por `request_id`. Cubren de punta a punta las rutas sin streaming (`/api/similar`, `/api/products`, `/api/costs/session`); las rutas en streaming (`/api/search`, `/api/refine`) solo se benefician de estos manejadores si el fallo ocurre antes de la línea 1 — después, el propio código de streaming (T021) resuelve el error inline, porque los encabezados ya se enviaron

**Checkpoint**: `uv run uvicorn app.main:app --reload` levanta, el healthcheck responde, y una petición deliberadamente malformada devuelve el cuerpo `Error`, no el `{"detail": [...]}` por defecto de FastAPI.

---

## Bloque 2: Config y esquema de datos (plan.md paso 2)

**Tareas**: T007–T013
**Depende de**: Bloque 1
**Carpetas**: `back/config/`, `back/app/config.py`, `back/app/db.py`

- [X] T007 [P] Crear `back/config/sources.yaml` con 3-5 tiendas de ejemplo y su categoría objetivo (FR-001)
- [X] T008 [P] Crear `back/config/pricing.yaml` con la tabla de precios por modelo/unidad y `consulted_date` (FR-042)
- [X] T009 [P] Crear `back/config/attributes.yaml` con los enums cerrados de data-model.md §Esquema de atributos (Constitución VI, FR-014)
- [X] T010 [P] Crear `back/config/models.yaml`: identificador de modelo por slot, **dimensión del vector de embedding = 1024** (documento fuente §5 — a esta escala de catálogo 3072 no aporta mejora y triplica el almacenamiento, 256 pierde el matiz que la búsqueda semántica necesita capturar; cambiarla después obliga a reindexar todo el catálogo), pesos de fusión de vectores por modo, umbral de confianza, umbral mínimo de similitud, umbral de distancia de pHash (data-model.md §Configuración)
- [X] T011 Implementar `back/app/config.py`: carga y validación Pydantic de los cuatro YAML anteriores más variables de entorno (Constitución X)
- [X] T012 Implementar `back/app/db.py`: conexión SQLite y creación de las seis tablas de data-model.md (`products`, `attributes`, `embeddings`, `query_log`, `phase_events`, `pricing_snapshots`), SQL directo sin ORM
- [X] T013 Implementar en `back/app/config.py` el cálculo de `pricing_version` como hash SHA-256 del contenido canónico de `pricing.yaml`, la inserción automática en `pricing_snapshots` cuando el hash es nuevo, y la verificación ruidosa cuando el hash ya existe pero el contenido difiere (Constitución VIII; data-model.md §Historial de tarifas)

**Checkpoint**: `config.py` carga los cuatro YAML sin error; `db.py` crea las seis tablas en un SQLite vacío; editar un precio en `pricing.yaml` produce un `pricing_version` distinto.

---

## Bloque 3: Capa de adaptadores Bedrock + `metering.instrument()` (plan.md paso 3)

**Tareas**: T014–T023
**Depende de**: Bloque 2. Prerrequisito de 4, 5, 7, 8, 9. El Bloque 6 no lo necesita.
**Carpetas**: `back/app/services/bedrock/`, `back/app/services/metering/`, `back/tests/unit/`, `back/app/main.py` (solo para que T021 conecte la reconstrucción real de `cost` en los manejadores de excepción ya existentes de T006 — no para modificar el resto del arranque)

- [X] T014 Implementar el cliente base de Bedrock Runtime con `boto3` en `back/app/services/bedrock/client.py`, con reintento interno ante *throttling* (backoff exponencial, tope de intentos) antes de propagar — el único lugar del proyecto donde se reintenta una llamada a Bedrock; si los reintentos se agotan, propaga la excepción de throttling sin envolver, para que T006/T021 la traduzcan a `model_throttled` (contracts/api.md §Contrato de error único)
- [X] T015 [P] Adaptador de normalización de uso — familia Claude — en `back/app/services/bedrock/adapters/claude.py`: `UsageRecord(units_in, units_out, unit_kind='tokens')` (decisión de diseño #4, Constitución III)
- [X] T016 [P] Adaptador de normalización de uso — modelo de embedding — en `back/app/services/bedrock/adapters/embedding.py` (decisión de diseño #4)
- [X] T017 [P] Adaptador de normalización de uso — modelo de rerank — en `back/app/services/bedrock/adapters/rerank.py`: `unit_kind='documentos'` (decisión de diseño #4)
- [X] T018 Implementar `metering.instrument()` en `back/app/services/metering/instrument.py`: context manager con reloj monótono (decisión #6), escritura de `phase_events` en bloque `try/finally` (incluida la excepción, FR-044), determinación de `cost_status` (`calculado`/`sin_costo`/`no_calculable`) contra el `pricing_version` vigente (Constitución IV, FR-036, FR-043)
- [X] T019 Implementar en `back/app/services/metering/instrument.py` el cálculo de la fase `otros` al cerrar una petición: `reloj_de_pared_total − Σ(fases medidas)` (decisión de diseño #5, SC-005)
- [X] T020 Implementar la construcción de los objetos `Cost` y `Timing` de una petición a partir de sus `phase_events`, en `back/app/services/metering/response.py`: propaga `cost_status = no_calculable` a `Cost.calculable`, incluye `pricing_date`, calcula `pct_of_budget` (FR-042, FR-043, FR-045, Constitución VII)
- [X] T021 Implementar la infraestructura compartida de respuesta en `back/app/services/metering/response.py`: (a) un helper que envuelve un generador de partes en un `StreamingResponse` NDJSON (`Content-Type: application/x-ndjson`, una línea JSON por parte), usado por `/api/search` y `/api/refine`; (b) una función de mapeo excepción→`Error` (no disponible / timeout / throttled agotado / no prevista → `model_unavailable`/`model_timeout`/`model_throttled`/`internal_error`), reconstruyendo `cost` desde los `phase_events` ya registrados de la petición vía el builder de T020 — reutilizada tanto por el helper de streaming (error como línea 2, `part: 'error'`, los seis códigos incluido `internal_error`) como por los manejadores globales de T006 para las rutas sin streaming (contracts/api.md §Contrato de error único, §Errores dentro de una respuesta ya en streaming). *Depende de T020.*
- [X] T022 [P] Test unitario: la normalización de uso por familia de modelo produce `(units_in, units_out, unit_kind)` correcto para cada adaptador, incluida una respuesta con campos ausentes o malformados, en `back/tests/unit/test_bedrock_adapters.py` (Constitución III)
- [X] T023 [P] Test unitario: la fase `otros` hace que la suma de fases medidas + `otros` iguale el reloj de pared total, con margen < 5 ms, en `back/tests/unit/test_metering_otros.py` (decisión de diseño #5, SC-005)

**Checkpoint**: una llamada simulada a cada familia de modelo produce un `UsageRecord` correcto; una excepción dentro de `instrument()` igual deja fila en `phase_events`; un error simulado del proveedor produce un `Error` con `cost` reconstruido, no `null`, si ya había fases previas registradas.

---

## Bloque 4: Módulo 0 — Adquisición (plan.md paso 4)

**Tareas**: T024–T034
**Depende de**: Bloque 3
**Carpetas**: `back/app/services/acquisition/`, `back/app/cli/acquire.py`, `back/tests/unit/`
**[US1]** — todas las tareas de este bloque

> **Referencia no normativa**: FR-012 fija el mínimo aceptable en 300 productos — eso es lo que hace válida una corrida y lo único que dispara la advertencia de T033. Pero el documento fuente (§3, Módulo 0) fija el objetivo real en 500-800; 300 es solo el piso. Vale la pena tenerlo presente al decidir cuántas de las 3-5 tiendas de `sources.yaml` (T007) configurar — apuntar solo al mínimo deja poco margen si alguna tienda rinde menos de lo esperado o se abandona por bloqueo (T026).

- [ ] T024 [US1] Implementar el chequeo de `robots.txt` por dominio antes de encolar cualquier URL, en `back/app/services/acquisition/robots.py` (FR-003, Constitución II)
- [ ] T025 [US1] Implementar el fetcher HTTP de adquisición en `back/app/services/acquisition/fetcher.py`: limitador de tasa por dominio (1 petición/2s, sin concurrencia), `User-Agent` identificable con correo de contacto, nunca reintenta 4xx, reintenta 5xx máximo dos veces con backoff exponencial (FR-004, FR-005, FR-006, Constitución II)
- [ ] T026 [US1] Implementar la heurística de bloqueo en `back/app/services/acquisition/blocking.py`: 403 sostenido o firma de página de desafío → abandono inmediato del dominio; 429 → reduce la tasa de ese dominio y solo escala a abandono si persiste tras la reducción (FR-007, research.md heurística anti-bot corregida)
- [ ] T027 [US1] Implementar el descubrimiento de URLs de producto (vía `sitemap.xml` o paginación de categoría) en `back/app/services/acquisition/discovery.py` (FR-002)
- [ ] T028 [P] [US1] Implementar los niveles 1 y 2 de la cascada de extracción (JSON-LD `schema.org/Product`, meta tags OpenGraph) en `back/app/services/acquisition/extract_structured.py` (FR-008, decisión de diseño #2)
- [ ] T029 [P] [US1] Implementar el nivel 3 de la cascada (extracción por LLM vía adaptador Bedrock, solo para campos aún faltantes, nunca inventa) en `back/app/services/acquisition/extract_llm.py` — si la llamada al modelo falla del todo (`model_unavailable`/`timeout`/`throttled` agotado), el campo queda igual sin determinar pero etiquetado "fallo de modelo", distinto de "el LLM no pudo determinarlo", para que T033 los reporte por separado (FR-008, decisión de diseño #2, contracts/cli.md §Fallos de modelo)
- [ ] T030 [US1] Implementar el orquestador de la cascada en `back/app/services/acquisition/cascade.py`: nivel 1 → nivel 2 → nivel 3 en orden estricto, cada nivel invocado solo para los campos que el anterior dejó incompletos (decisión de diseño #2)
- [ ] T031 [US1] Implementar validación/descarte (título, precio > 0, moneda, imagen mínima, URL de origen) y deduplicación por `(retailer, sku)` + pHash en `back/app/services/acquisition/validate.py` (FR-009, FR-010, research.md pHash)
- [ ] T032 [US1] Implementar la descarga y almacenamiento local de la imagen principal en `back/app/services/acquisition/images.py` (FR-049, parte de adquisición)
- [ ] T033 [US1] Implementar el comando `back/app/cli/acquire.py`: orquesta descubrimiento → cascada → validación → escritura en `products`; lleva un contador de fallos de modelo consecutivos (T029) y aborta la corrida si alcanza el umbral de `config/models.yaml` (por defecto 5), sin saltarse el registro en `phase_events` de las llamadas ya hechas; imprime el reporte final en texto plano — intentados, incorporados, descartados por datos inválidos con motivo, descartados/pendientes por fallo de modelo **por separado**, dominios abandonados, advertencia explícita si < 300, o aviso de corrida abortada por caída sostenida del proveedor; código de salida `0` en cierre normal (incluida cualquier advertencia), distinto de `0` si se abortó (FR-011, FR-012, contracts/cli.md §Fallos de modelo)
- [ ] T034 [P] [US1] Test unitario: la cascada de extracción respeta el orden estricto y no invoca el nivel LLM si JSON-LD ya completó todos los campos obligatorios, en `back/tests/unit/test_extraction_cascade.py` (decisión de diseño #2)

**Checkpoint** (Independent Test de US1): correr `acquire` produce productos en `products` y un reporte con conteos y motivos de descarte. Bloque más grande del plan (11 tareas), en el límite de las ~12 pedidas — señalado en vez de partirlo por mi cuenta.

---

## Bloque 5: Módulo 1 — Enriquecimiento (plan.md paso 5)

**Tareas**: T035–T039
**Depende de**: Bloque 4
**Carpetas**: `back/app/services/enrichment/`, `back/app/prompts/`, `back/app/cli/enrich.py`

- [ ] T035 Escribir el prompt de enriquecimiento visual versionado en `back/app/prompts/enrichment_v1.md` (Constitución X)
- [ ] T036 Implementar la llamada al modelo de visión vía el adaptador Bedrock en `back/app/services/enrichment/enrich.py`, incluida la escritura de `model_version`/`prompt_version` en `attributes`; si la llamada falla del todo (`model_unavailable`/`timeout`/`throttled` agotado), no se escribe fila en `attributes` para ese producto — queda pendiente y se reintenta solo en la próxima corrida de `enrich`, porque T039 solo procesa productos sin fila en `attributes` —, distinto del caso de valor fuera de enum (T037), que sí escribe una fila con `needs_review` (FR-013, FR-016, contracts/cli.md §Fallos de modelo)
- [ ] T037 Implementar la validación del JSON devuelto contra `config/attributes.yaml`, con reintento único ante un valor fuera de enum y marca `needs_review = true` en el segundo fallo, en `back/app/services/enrichment/validate.py` (FR-014, Constitución VI)
- [ ] T038 Implementar el caché de enriquecimiento por `image_hash` en `back/app/services/enrichment/cache.py` (FR-015)
- [ ] T039 Implementar el comando `back/app/cli/enrich.py`: orquesta enriquecimiento + caché; lleva el mismo contador de fallos de modelo consecutivos que T033 y aborta si alcanza el umbral de `config/models.yaml`; imprime conteos — enriquecidos, cacheados, marcados `needs_review` por enum (T037), y **por separado** productos sin enriquecer por fallo de modelo; código de salida `0` en cierre normal, distinto de `0` si se abortó (contracts/cli.md §Fallos de modelo)

**Checkpoint**: correr `enrich` dos veces seguidas no genera ninguna llamada nueva al modelo la segunda vez.

---

## Bloque 6: Redacción del conjunto de evaluación (plan.md paso 6)

**Tareas**: T040–T043
**Depende de**: Bloque 5 (catálogo ya enriquecido para inspeccionar) — deliberadamente NO depende de los Bloques 7/8/9.
**Carpetas**: `back/tests/fixtures/`
**[US6]**

### Composición del conjunto (30-50 consultas totales)

El conjunto no mide nada si son variantes de la misma consulta fácil. Cinco grupos obligatorios, con la proporción aproximada indicada sobre un total de referencia de 40:

| Grupo | Qué cubre | Proporción aprox. | Cant. sobre 40 |
|---|---|---|---|
| Metafórica/ambiente | El tipo de consulta que motiva el proyecto — "algo fresco tipo caipiriña" | ~30% | 12 |
| Literal | Vocabulario de catálogo explícito — color, prenda, tejido | ~20% | 8 |
| Combinada | Descripción visual + filtro duro (precio; y un atributo estructural — ver nota) | ~15% | 6 |
| Refinamiento | Instrucción sobre un producto de referencia real, ≥1 con negación explícita | ~15% | 6 |
| **Negativo** | Sin buena respuesta esperada en el catálogo — el sistema debe declarar `low_confidence_results`, no inventar un resultado | ~20% | 8 |

> **Nota sobre "talla"**: el enunciado de esta corrección menciona precio y talla como ejemplos de filtro duro, pero `data-model.md` (ya cerrado) no modela ninguna talla — el esquema de atributos no tiene ese campo. El grupo "combinada" usa precio como filtro numérico y `corte` o `manga` como filtro categórico estructural, que son los análogos que sí existen. Si se necesita talla como filtro real, es una ampliación de esquema fuera del alcance de esta corrección — no la agregué por mi cuenta porque tocaría una decisión ya cerrada (data-model.md).

**Formato del fixture** (`back/tests/fixtures/evaluation_set.yaml`), una entrada por consulta:

```yaml
- id: string                 # p. ej. "meta-01", "neg-03"
  group: metaforica | literal | combinada | refinamiento | negativo
  query: string               # grupos metaforica/literal/combinada/negativo
  reference_product_id: int   # solo grupo refinamiento — producto de origen real
  instruction: string         # solo grupo refinamiento
  expected:
    mode: product_ids | criteria | status
    product_ids: [int]        # mode=product_ids: al menos uno debe aparecer en el top-20
    criteria: string          # mode=criteria: regla verificable a mano por un evaluador humano
    status: low_confidence_results   # mode=status: exclusivo del grupo negativo
  notes: string | null
```

- Grupos metafórica/literal/combinada/refinamiento: `expected.mode` es `product_ids` (cuando hay uno o pocos productos claramente correctos) o `criteria` (cuando la respuesta correcta es un conjunto amplio y lo verificable es una regla, p. ej. "el top 5 debe incluir al menos 2 productos con `patron=tropical`").
- Grupo negativo: `expected.mode = status`, `expected.status = low_confidence_results`, sin `product_ids` — anotar por qué se espera que nada encaje (`notes`).

- [ ] T040 [US6] Redactar las consultas de los grupos metafórica + literal + combinada (26 de las 40) con su `expected` en `back/tests/fixtures/evaluation_set.yaml`, inspeccionando el catálogo real del Bloque 5 (FR-034)
- [ ] T041 [US6] Redactar las consultas del grupo de refinamiento (6), sobre `reference_product_id` reales del catálogo, incluyendo al menos una con negación explícita ("sin estampado", "que no sea..."), en `back/tests/fixtures/evaluation_set.yaml` (FR-034)
- [ ] T042 [US6] Redactar las consultas del grupo negativo (8): para cada una, verificar activamente contra el catálogo real que ningún producto encaja bien antes de anotarla con `expected.status = low_confidence_results` — este es el grupo que hace que el conjunto mida en vez de confirmar, en `back/tests/fixtures/evaluation_set.yaml` (FR-034)
- [ ] T043 [US6] Consolidar el fixture completo: verificar 30-50 entradas totales, las proporciones aproximadas de la tabla, formato consistente entre entradas, y que ninguna consulta del pipeline de búsqueda (Bloques 7-9) se haya ejecutado todavía para redactarlas, en `back/tests/fixtures/evaluation_set.yaml` (FR-034)

**Checkpoint**: `evaluation_set.yaml` existe con 30-50 entradas cubriendo los cinco grupos, ninguna redactada mirando resultados reales de búsqueda.

> Este bloque puede ejecutarse en paralelo con el Bloque 7 — ninguno depende del otro, ambos solo dependen del Bloque 5.

---

## Bloque 7: Módulo 2 — Indexación (plan.md paso 7)

**Tareas**: T044–T049
**Depende de**: Bloque 5 (NO depende del Bloque 6)
**Carpetas**: `back/app/services/indexing/`, `back/app/cli/reindex.py`

- [ ] T044 [P] Implementar la generación del vector de imagen vía el adaptador de embedding en `back/app/services/indexing/embed_image.py` — si la llamada falla del todo (`model_unavailable`/`timeout`/`throttled` agotado), propaga la excepción sin envolver, para que T046/T049 decidan qué hacer con el producto (FR-017, decisión de diseño #1)
- [ ] T045 [P] Implementar la generación del vector de texto a partir de la descripción visual enriquecida en `back/app/services/indexing/embed_text.py` — mismo tratamiento de fallo que T044 (FR-017, decisión de diseño #1)
- [ ] T046 Implementar el guardado de ambos vectores como BLOB (con `dim` = 1024, leído de `config/models.yaml` — nunca hardcodeado, ver T010 —, y `model_version`) en `back/app/services/indexing/store.py`: escribe fila(s) para un producto **solo si los dos vectores (T044 y T045) se generaron con éxito** en esta corrida — nunca una fila parcial con un solo vector, porque rompería la fusión ponderada (decisión de diseño #1); si alguno de los dos falla, descarta el que sí se generó y **no toca** las filas de `embeddings` que ese producto ya tuviera de una corrida anterior (contracts/cli.md §Fallos de modelo)
- [ ] T047 Implementar la interfaz única `search(vector, filtros, k)` en `back/app/services/indexing/search.py`: carga de matrices numpy a memoria al arrancar, mapeo índice↔`product_id`, producto punto sobre vectores normalizados, filtros duros como prefiltro (FR-017, data-model.md §Interfaz única de búsqueda)
- [ ] T048 Implementar la fusión de vectores por modo con los pesos de `config/models.yaml` en `back/app/services/indexing/fusion.py` (decisión de diseño #1)
- [ ] T049 Implementar el comando `back/app/cli/reindex.py`: orquesta embedding + guardado; lleva el mismo contador de fallos de modelo consecutivos que T033/T039/T065 (se incrementa con cualquier fallo de T044 o T045, se resetea con cualquier éxito) y aborta si alcanza el umbral de `config/models.yaml`; imprime conteo/dimensión/versión, **por separado** cuántos productos quedaron sin reindexar por fallo de modelo, e indica explícitamente que el backend debe reiniciarse para que los nuevos vectores queden disponibles; código de salida `0` en cierre normal (incluidos fallos aislados), distinto de `0` si se abortó (contracts/cli.md §Fallos de modelo)

**Checkpoint**: `reindex` produce dos vectores por producto; `search()` devuelve resultados coherentes contra un vector de prueba.

---

## Bloque 8: Módulo 3 — Búsqueda por texto (plan.md paso 8)

**Tareas**: T050–T056
**Depende de**: Bloque 7
**Carpetas**: `back/app/services/search/`, `back/app/prompts/`, `back/app/routers/search.py`, `back/app/schemas/`, `back/tests/contract/`, `back/tests/unit/`
**[US2]**

- [ ] T050 [US2] Implementar los schemas Pydantic de `POST /api/search` en `back/app/schemas/search.py`: un modelo por línea del NDJSON (`SearchInterpretationPart`, `SearchResultPart`) más el `Error` compartido — no un único `response_model`, porque FastAPI no valida un cuerpo NDJSON de varias partes con ese mecanismo (contracts/api.md)
- [ ] T051 [US2] Escribir el prompt de descomposición de consulta versionado en `back/app/prompts/decompose_v1.md` (Constitución X)
- [ ] T052 [US2] Implementar `back/app/services/search/decompose.py`: separa filtros duros de descripción visual literal, clasifica metáfora/literal, calcula confianza, y traduce toda intención de exclusión a filtro/atributo **antes** de devolver la descripción literal — la función que garantiza que ninguna negación llegue al embedder (FR-019, FR-020, Constitución I)
- [ ] T053 [US2] Implementar la recuperación de 100 candidatos vía `search()` con filtros duros como prefiltro en `back/app/services/search/retrieve.py`, y el rerank a los 20 mejores en `back/app/services/search/rerank.py` (FR-024)
- [ ] T054 [US2] Implementar el endpoint `POST /api/search` en `back/app/routers/search.py` como `StreamingResponse` NDJSON vía el helper de T021: línea 1 con `interpretation`/`is_metaphor`/`confidence` en cuanto termina la descomposición; línea 2 con `status` (`needs_clarification` si la confianza está bajo el umbral, sin ejecutar recuperación; `low_confidence_results` si ningún candidato supera el umbral de similitud; `ok` con los 20 resultados) o, si algo falla después de la línea 1, `part: 'error'` con el `Cost` parcial reconstruido (FR-018, FR-021, FR-022, FR-023, FR-024, FR-056, Constitución VII)
- [ ] T055 [P] [US2] Test de contrato: `POST /api/search` cumple contracts/api.md en sus tres ramas de `status` y en la rama de error tras la línea 1, en `back/tests/contract/test_search.py`
- [ ] T056 [P] [US2] Test unitario: ninguna cadena con negación llega a la función de embedding — verifica que `decompose.py` traduce exclusiones y que el texto pasado a `embed_text` nunca contiene la negación literal, en `back/tests/unit/test_negation_translation.py` (Constitución I)

**Checkpoint** (Independent Test de US2): con el catálogo del Bloque 7, una consulta metafórica devuelve la línea de interpretación primero y luego resultados coherentes.

---

## Bloque 9: Módulo 4 — Similares y refinamiento (plan.md paso 9)

**Tareas**: T057–T063
**Depende de**: Bloque 8
**Carpetas**: `back/app/services/search/`, `back/app/prompts/`, `back/app/routers/similar.py`, `back/app/routers/refine.py`, `back/tests/contract/`

- [ ] T057 [US3] Implementar `POST /api/similar` (schema + router) en `back/app/routers/similar.py`: valida que `product_id` exista (404 `product_not_found` del contrato de error único si no) antes de llamar `search()` en modo similares, excluyendo el producto de origen (FR-025)
- [ ] T058 [US4] Escribir el prompt de traducción de instrucción de refinamiento versionado en `back/app/prompts/refine_v1.md` (Constitución X)
- [ ] T059 [US4] Implementar `back/app/services/search/refine.py`: traduce la instrucción a modificación de atributo o a condición exacta — nunca a una comparación por similitud con negación —, reconstruye la descripción y reembebe (FR-027, decisión de diseño #3, Constitución I)
- [ ] T060 [US4] Implementar la acumulación/recálculo de refinamientos a partir del arreglo recibido en cada petición, sin estado en el backend (FR-028, FR-029, FR-030)
- [ ] T061 [US4] Implementar la rama `status: 'not_interpretable'` en `back/app/services/search/refine.py`: cuando la instrucción no se traduce, devuelve `modifiable_attributes: [ModifiableAttribute]` con los atributos que sí se pueden modificar, y `refinements`/`items` sin cambios respecto a lo recibido (FR-031)
- [ ] T062 [US4] Implementar el endpoint `POST /api/refine` en `back/app/routers/refine.py` como `StreamingResponse` NDJSON vía el helper de T021 (mismo patrón que T054): línea 1 con `interpretation` en cuanto se traduce la instrucción; línea 2 con `status: 'ok'` / `'not_interpretable'` / `'low_confidence_results'` (ningún candidato supera el umbral mínimo de similitud tras aplicar los `refinements` ya traducidos — mismo umbral y mismo chequeo que T054 usa para `/api/search`), o `part: 'error'` si algo falla después de la línea 1; valida `product_id` igual que T057 cuando no es `null` (FR-023, FR-026, FR-031, Constitución VII, contracts/api.md)
- [ ] T063 [P] Test de contrato: `POST /api/similar` y `POST /api/refine` cumplen contracts/api.md, incluida la rama `not_interpretable` y la de error tras la línea 1, en `back/tests/contract/test_similar_refine.py`

**Checkpoint** (Independent Test de US3/US4): pedir similares excluye el producto de origen; refinar dos veces y quitar un chip recalcula sin reiniciar la búsqueda; un `product_id` inexistente en cualquiera de los dos devuelve `404 product_not_found`.

---

## Bloque 10: Módulo 5 — Observabilidad y evaluación (plan.md paso 10)

**Tareas**: T064–T067
**Depende de**: Bloque 6 (conjunto ya redactado) y Bloques 8, 9
**Carpetas**: `back/app/services/search/`, `back/app/cli/evaluate.py`, `back/tests/contract/`

- [ ] T064 [US6] Implementar en `back/app/services/search/query_logging.py` el ciclo de vida completo de la fila de `query_log` para `POST /api/search`, `POST /api/similar` y `POST /api/refine`: INSERT al abrir la petición — inmediatamente después de que el cuerpo pasa la validación de schema, antes de cualquier llamada a un modelo — con `mode`/`query` conocidos y el resto en `NULL`; el `id` de esa fila es lo que el router devuelve como `request_id` (contracts/api.md §Contrato de error único). UPDATE al cerrar, con los valores finales completos si hay éxito, o con lo que se alcanzó a calcular (`latency_ms` parcial, `cost_micro_usd` reconstruido) si la petición termina en cualquiera de los cinco errores posteriores a la apertura. Invocado desde los routers de los Bloques 8 y 9, que deben llamar el INSERT como su primera acción — antes de que T018 pueda escribir ninguna `phase_events` de esta petición, porque necesita un `query_id` válido. `malformed_request` nunca llega a esta función: la validación falla antes de que el router se ejecute, así que su `request_id` es independiente (T006) (FR-033, SC-007, data-model.md §`query_log`)
- [ ] T065 [US6] Implementar el comando `back/app/cli/evaluate.py`: carga `evaluation_set.yaml` del Bloque 6, ejecuta cada consulta contra el pipeline real de `POST /api/search`, compara contra `expected` según su `mode` (`product_ids`/`criteria`/`status`); si una consulta falla por fallo de modelo (no por baja calidad), se clasifica como `error` — aparte de acierto/fallo — y se excluye del cálculo de la métrica; lleva el mismo contador de fallos consecutivos que T033/T039 y aborta la corrida si alcanza el umbral de `config/models.yaml`; código de salida `0` en cierre normal (incluidas consultas `error` aisladas), distinto de `0` si se abortó (FR-034, contracts/cli.md §Fallos de modelo)
- [ ] T066 [US6] Implementar en `back/app/cli/evaluate.py` el registro de cada corrida como un archivo JSON con timestamp en `back/data/eval_runs/`, leyendo el más reciente antes de escribir el nuevo para mostrar el delta contra la corrida anterior; una corrida abortada por fallos de modelo consecutivos (T065) no se guarda en `eval_runs/` — no hay métrica completa que sea comparable — y se reporta solo en pantalla (FR-035)
- [ ] T067 [P] [US5] Test de contrato: `query_log.cost_micro_usd` de una consulta coincide exactamente con la suma de `cost_micro_usd` no nulos de sus `phase_events` asociadas — incluida una consulta que termina en error después de la línea 1, cuya fila de `query_log` (T064) queda actualizada con el parcial reconstruido, no huérfana ni sin tocar —, en `back/tests/contract/test_cost_reconciliation.py` (Constitución IV, SC-004)

**Checkpoint** (Independent Test de US6): `evaluate` produce una métrica reproducible que distingue aciertos de fallos, incluidos los del grupo negativo.

---

## Bloque 11: Módulo 6 — Superficie de costos y tiempos (plan.md paso 11)

**Tareas**: T068–T072
**Depende de**: Bloque 3 para el código; Bloques 4, 5, 7-10 para datos reales
**Carpetas**: `back/app/routers/costs.py`, `back/app/services/metering/`, `back/app/cli/costs.py`, `back/tests/contract/`
**[US5]**

- [ ] T068 [US5] Implementar la agregación de sesión (`queries`, `total_usd`, `avg_per_query_usd`, `per_1000_usd`, tokens/docs acumulados, `latency_p50_ms`/`p95_ms`) en `back/app/services/metering/session.py` — `queries` cuenta toda fila de `query_log` de la sesión, incluidas las que terminaron en error (T064 las deja con una fila real y actualizada, nunca huérfanas ni ausentes) (FR-038, FR-039, FR-046)
- [ ] T069 [US5] Implementar la agregación de catálogo (costo único por sus tres fases + costo unitario por producto), bucket separado, en `back/app/services/metering/catalog_cost.py` (FR-037, FR-041, Constitución V)
- [ ] T070 [US5] Implementar el endpoint `GET /api/costs/session` en `back/app/routers/costs.py`, con `pricing_version`/`pricing_date` visibles (FR-042, contracts/api.md)
- [ ] T071 [US5] Implementar el comando `back/app/cli/costs.py`: agrega siempre directamente sobre `phase_events` — nunca sumando `query_log.cost_micro_usd` —, da costo histórico total, promedio por consulta, cuántas consultas históricas tienen costo incompleto, y costo único de catálogo (FR-043, FR-047, contracts/cli.md)
- [ ] T072 [P] [US5] Test de contrato: `GET /api/costs/session` marca `calculable: false` y `usd: null` (nunca `0`) cuando falta un precio, en `back/tests/contract/test_costs_not_calculable.py` (FR-043, Constitución VII)

**Checkpoint** (Independent Test de US5): tras cualquier consulta de los Bloques 8-9, el desglose de costo/tiempo es coherente y el bloque de catálogo aparece separado.

---

## Bloque 12: Frontend — pantalla única (plan.md paso 12)

**Tareas**: T073–T081
**Depende de**: Bloques 8 y 9
**Carpetas**: `front/`

- [ ] T073 Inicializar el proyecto Vite/React 18 en `front/` (`package.json`, `vite.config.js`, proxy de `/api` al backend)
- [ ] T074 [P] Implementar el cliente HTTP tipado hacia contracts/api.md en `front/src/api/client.js`
- [ ] T075 Implementar el lector de respuestas NDJSON compartido en `front/src/api/ndjson.js`: consume `response.body` de forma incremental (`ReadableStream`), separa por líneas, parsea cada línea como JSON y despacha por su campo `part` (`interpretation`/`result`/`error`) — usado tanto por la búsqueda como por el refinamiento (contracts/api.md)
- [ ] T076 Implementar `front/src/App.jsx`: pantalla única, sin router, con el flujo buscar → grilla → producto → similares → refinar
- [ ] T077 [P] [US2] Implementar la barra de búsqueda, consumiendo `POST /api/search` vía `ndjson.js` (T075) para renderizar la línea `interpretation` en cuanto llega, antes de que la línea `result` esté disponible, en `front/src/components/SearchBar.jsx` (FR-018, FR-021, FR-056)
- [ ] T078 [P] [US2] Implementar la grilla de resultados + tarjeta de producto, con el enlace a la tienda de origen siempre visible, en `front/src/components/ResultsGrid.jsx` (FR-024, FR-032, FR-052)
- [ ] T079 [US3] Implementar el panel de producto con la acción "ver similares" en `front/src/components/ProductPanel.jsx` (FR-025)
- [ ] T080 [US4] Implementar la caja de instrucción de refinamiento (consumiendo `POST /api/refine` vía `ndjson.js`, T075), los chips removibles individualmente y el estado acumulado, en `front/src/hooks/useRefinements.js` + `front/src/components/RefinementChips.jsx` (FR-026, FR-028, FR-029, FR-030, FR-031) — el aviso de `status: 'not_interpretable'`/`'low_confidence_results'` lo maneja T081, no este componente
- [ ] T081 [US2] Implementar el manejo de `needs_clarification`/`low_confidence_results` de búsqueda, de `not_interpretable`/`low_confidence_results` de refinamiento (línea `result` de ambos endpoints), y de `part: 'error'` de cualquiera de los dos, en la UI compartida de aviso (FR-022, FR-023, FR-031, contracts/api.md §Contrato de error único)

**Checkpoint** (SC-002): buscar → abrir producto → ver similares → refinar dos veces → abrir el link, sin recargar la página ni abrir pestañas.

---

## Bloque 13: Frontend — panel de costos/tiempos (plan.md paso 13)

**Tareas**: T082–T086
**Depende de**: Bloques 11 y 12
**Carpetas**: `front/src/components/`, `front/src/hooks/`
**[US5]**

- [ ] T082 [US5] Implementar el cajón colapsable del panel de costos/tiempos (inicialmente contraído), con la cifra de costo total + extrapolación a 1.000 + barra apilada de reparto por fase + fecha de vigencia de precios en el encabezado, en `front/src/components/CostPanel.jsx` (FR-039, FR-042, FR-054)
- [ ] T083 [P] [US5] Implementar la tabla por fase (unidades in/out + costo simultáneos, sufijo `tok`/`doc`) en `front/src/components/CostBreakdownTable.jsx` (FR-040)
- [ ] T084 [P] [US5] Implementar el bloque de catálogo separado con el costo unitario por producto en `front/src/components/CatalogCostBlock.jsx` (FR-037, FR-041)
- [ ] T085 [P] [US5] Implementar la cascada de tiempos con los mismos colores por fase que costos, más el total contra el presupuesto con porcentaje consumido, en `front/src/components/TimingCascade.jsx` (FR-045, FR-055)
- [ ] T086 [US5] Implementar el hook de sesión de costos (`front/src/hooks/useCostSession.js`): llama `GET /api/costs/session` y actualiza el panel tras cada operación

**Checkpoint** (Independent Test de US5): el panel cuadra visualmente contra `costs` de línea de comandos.

---

## Bloque 14: Dockerización y persistencia (plan.md paso 14)

**Tareas**: T087–T094
**Depende de**: que los Bloques 1-13 corran en desarrollo sin Docker
**Carpetas**: raíz del repo, `back/Dockerfile`, `back/.dockerignore`, `front/Dockerfile`, `front/.dockerignore`, `docker-compose.yml`, `.env.example`

- [ ] T087 Escribir `back/Dockerfile` multi-etapa: `uv sync --frozen --no-dev`, usuario sin privilegios, healthcheck (Constitución XI; Restricción técnica "Solo `uv`")
- [ ] T088 [P] Crear `back/.dockerignore`: excluye `.venv`, `data`, `__pycache__`, `.pytest_cache`, HTML crudo (Restricción técnica ".dockerignore obligatorio")
- [ ] T089 [P] Escribir `front/Dockerfile` multi-etapa: build Node → nginx sirviendo estáticos + proxy `/api`
- [ ] T090 [P] Crear `front/.dockerignore`: excluye `node_modules`, `dist`
- [ ] T091 Escribir `docker-compose.yml`: servicios `back` + `front`, `back/data` como volumen **nombrado**, credenciales de AWS vía `environment:` desde `.env` (Constitución IX, XI)
- [ ] T092 [P] Crear `.env.example` documentando las claves de AWS sin valores (Constitución XI)
- [ ] T093 Ejecutar `docker compose up` end-to-end y validar Validación 2 de quickstart.md (SC-010)
- [ ] T094 Ejecutar Validación 8 de quickstart.md: destruir y recrear los contenedores (**nunca** `down -v`) y confirmar que el catálogo persiste (FR-048, SC-009, Constitución IX)

**Checkpoint**: `docker compose up` funciona sin pasos manuales; destruir/recrear conserva el catálogo.

---

## Tabla de trazabilidad — FR → tarea(s)

| FR | Tarea(s) | FR | Tarea(s) |
|---|---|---|---|
| FR-001 | T007 | FR-029 | T060 |
| FR-002 | T027 | FR-030 | T060 |
| FR-003 | T024 | FR-031 | T061, T080, T081 |
| FR-004 | T025 | FR-032 | T078 |
| FR-005 | T025 | FR-033 | T064 |
| FR-006 | T025 | FR-034 | T040, T041, T042, T043, T065 |
| FR-007 | T026 | FR-035 | T066 |
| FR-008 | T028, T029, T030 | FR-036 | T018 |
| FR-009 | T031 | FR-037 | T069, T084 |
| FR-010 | T031 | FR-038 | T068 |
| FR-011 | T033 | FR-039 | T068, T082 |
| FR-012 | T033 | FR-040 | T020, T083 |
| FR-013 | T036 | FR-041 | T069, T084 |
| FR-014 | T037 | FR-042 | T020, T070, T082 |
| FR-015 | T038 | FR-043 | T018, T020, T072 |
| FR-016 | T036 | FR-044 | T018 |
| FR-017 | T044, T045, T047 | FR-045 | T020, T085 |
| FR-018 | T054, T077 | FR-046 | T068 |
| FR-019 | T052 | FR-047 | T071 |
| FR-020 | T052 | FR-048 | T091, T094 |
| FR-021 | T054, T077 | FR-049 | T005, T032, T094 |
| FR-022 | T054, T081 | FR-050 | T035, T076 *(transversal)* |
| FR-023 | T054, T062, T081 | FR-051 | **— sin tarea, satisfecho por diseño** |
| FR-024 | T053, T054 | FR-052 | T078 |
| FR-025 | T057, T079 | FR-053 | **— sin tarea, satisfecho por diseño (T005)** |
| FR-026 | T062, T080 | FR-054 | T082 |
| FR-027 | T059 | FR-055 | T085 |
| FR-028 | T060 | FR-056 | T054, T077 *(T062/T080 reutilizan el mismo mecanismo por consistencia, no porque FR-056 lo exija en refine)* |

**Huecos declarados**: los mismos dos de la ronda anterior — FR-051 y FR-053 se cumplen por ausencia de la característica prohibida, no por una tarea de construcción.

---

## Ruta crítica y paralelismo

Cadena estrictamente secuencial: 1 → 2 → 3 → 4 → 5 → {6 ∥ 7} → 8 → 9 → 10. El Bloque 11 se puede escribir en paralelo con 4-10 pero no validar hasta que generen `phase_events` reales. El Bloque 14 depende de que 1-13 funcionen en desarrollo.

**La advertencia de la ronda anterior sobre el transporte de `interpretation` queda resuelta**: ya no está abierto — es NDJSON de dos líneas, cerrado en contracts/api.md y reflejado en T054 (backend) y T077 (frontend, antes T072). Adelantar el armazón visual del Bloque 12 contra mocks sigue siendo seguro si se corre en paralelo con otra sesión, y ahora sin la salvedad de que el mecanismo de streaming pudiera cambiar bajo los pies del frontend — ya está fijado.

---

## Notas

- `[P]` = archivos distintos, sin dependencia de una tarea incompleta del mismo bloque.
- `[US#]` = historia de usuario atribuible; ausente en bloques de infraestructura compartida (1, 2, 3, 5, 7, 14).
- Cada bloque termina en un checkpoint verificable.
- El Bloque 4 (Adquisición) sigue siendo el más grande (11 tareas), en el límite de las ~12 pedidas.
- Total: 94 tareas (T001–T094), sin huecos ni números reservados.
