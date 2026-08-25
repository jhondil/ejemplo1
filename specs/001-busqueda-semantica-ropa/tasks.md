# Tasks: Copiloto de Búsqueda Semántica de Ropa

**Input**: `plan.md`, `spec.md`, `data-model.md`, `contracts/api.md`, `contracts/cli.md`, `research.md`, `quickstart.md`, `.specify/memory/constitution.md`

**Organización**: Por bloque del "Orden de implementación sugerido" de `plan.md` (14 bloques), no por user story — desviación deliberada del agrupamiento por defecto de este comando, pedida explícitamente porque la implementación va en sesiones secuenciales, una por bloque. Cada bloque trae su rango de IDs, de qué bloques depende, y a qué carpetas se limita, para poder abrir una sesión y acotarla sin ambigüedad. Las etiquetas `[US#]` se mantienen donde una tarea es claramente atribuible a una historia de usuario del spec, para trazabilidad; los bloques de infraestructura compartida (1, 2, 3, 5, 7, 14) no llevan etiqueta de historia, igual que Setup/Foundational/Polish en el formato estándar.

**Tests**: Solo donde protegen algo que puede romperse en silencio (traducción de negaciones, cascada de extracción, normalización de uso Bedrock, cálculo de la fase `otros`, cuadre `phase_events`↔totales) — no un test por función. Sin tests de frontend (research.md dejó esa decisión abierta).

## Formato

`- [ ] T### [P?] [US#?] Descripción con ruta de archivo (FR-### / Constitución art. si aplica)`

---

## Bloque 1: Scaffolding del backend (plan.md paso 1)

**Tareas**: T001–T005
**Depende de**: ninguno
**Carpetas**: `back/` (raíz, `app/main.py`; NO `app/services/**`, NO `config/*.yaml`, NO `app/cli/**` — eso viene en bloques posteriores)

- [ ] T001 Crear la estructura de carpetas de `back/` (`app/`, `app/schemas/`, `app/routers/`, `app/services/`, `app/prompts/`, `app/cli/`, `config/`, `data/`, `tests/{contract,integration,unit}`) según plan.md §Project Structure
- [ ] T002 Crear `back/pyproject.toml`: metadata, `requires-python`, dependencias (`fastapi`, `uvicorn`, `pydantic`, `boto3` — research.md), grupo `dev` con `pytest`
- [ ] T003 Fijar `back/.python-version` y ejecutar `uv sync` para generar `back/uv.lock` (Constitución VIII; Restricción técnica "Solo `uv`")
- [ ] T004 Implementar arranque mínimo de FastAPI en `back/app/main.py`: endpoint de healthcheck, CORS habilitado para el origen de Vite en desarrollo (documento fuente "Desarrollo local sin Docker")
- [ ] T005 Montar `back/data/images` como estático servido por FastAPI en `back/app/main.py`, para que las imágenes se muestren sin depender del sitio de origen (FR-049)

**Checkpoint**: `uv run uvicorn app.main:app --reload` levanta y el healthcheck responde.

---

## Bloque 2: Config y esquema de datos (plan.md paso 2)

**Tareas**: T006–T012
**Depende de**: Bloque 1
**Carpetas**: `back/config/`, `back/app/config.py`, `back/app/db.py`

- [ ] T006 [P] Crear `back/config/sources.yaml` con 3-5 tiendas de ejemplo y su categoría objetivo (FR-001)
- [ ] T007 [P] Crear `back/config/pricing.yaml` con la tabla de precios por modelo/unidad y `consulted_date` (FR-042)
- [ ] T008 [P] Crear `back/config/attributes.yaml` con los enums cerrados de data-model.md §Esquema de atributos (Constitución VI, FR-014)
- [ ] T009 [P] Crear `back/config/models.yaml`: identificador de modelo por slot (research.md), pesos de fusión de vectores por modo, umbral de confianza de descomposición, umbral mínimo de similitud, umbral de distancia de pHash (data-model.md §Configuración)
- [ ] T010 Implementar `back/app/config.py`: carga y validación Pydantic de los cuatro YAML anteriores más variables de entorno (Constitución X)
- [ ] T011 Implementar `back/app/db.py`: conexión SQLite y creación de las seis tablas de data-model.md (`products`, `attributes`, `embeddings`, `query_log`, `phase_events`, `pricing_snapshots`), SQL directo sin ORM
- [ ] T012 Implementar en `back/app/config.py` el cálculo de `pricing_version` como hash SHA-256 del contenido canónico de `pricing.yaml`, la inserción automática en `pricing_snapshots` cuando el hash es nuevo, y la verificación ruidosa (excepción, nunca continuar en silencio) cuando el hash ya existe pero el contenido difiere (Constitución VIII; data-model.md §Historial de tarifas)

**Checkpoint**: `config.py` carga los cuatro YAML sin error; `db.py` crea las seis tablas en un SQLite vacío; editar un precio en `pricing.yaml` y volver a cargar produce un `pricing_version` distinto.

---

## Bloque 3: Capa de adaptadores Bedrock + `metering.instrument()` (plan.md paso 3)

**Tareas**: T013–T021
**Depende de**: Bloque 2. Prerrequisito de todo bloque que llama a un modelo o hace búsqueda vectorial — 4, 5, 7, 8, 9 — para que cada uno se instrumente desde el primer commit. El Bloque 6 no lo necesita.
**Carpetas**: `back/app/services/bedrock/`, `back/app/services/metering/`, `back/tests/unit/`

- [ ] T013 Implementar el cliente base de Bedrock Runtime con `boto3` en `back/app/services/bedrock/client.py` (research.md, decisión nueva)
- [ ] T014 [P] Adaptador de normalización de uso — familia Claude — en `back/app/services/bedrock/adapters/claude.py`: `UsageRecord(units_in, units_out, unit_kind='tokens')` (decisión de diseño #4, Constitución III)
- [ ] T015 [P] Adaptador de normalización de uso — modelo de embedding — en `back/app/services/bedrock/adapters/embedding.py` (decisión de diseño #4)
- [ ] T016 [P] Adaptador de normalización de uso — modelo de rerank — en `back/app/services/bedrock/adapters/rerank.py`: `unit_kind='documentos'` (decisión de diseño #4)
- [ ] T017 Implementar `metering.instrument()` en `back/app/services/metering/instrument.py`: context manager con reloj monótono (decisión #6), escritura de `phase_events` en bloque `try/finally` (incluida la rama de excepción, FR-044), determinación de `cost_status` (`calculado`/`sin_costo`/`no_calculable`) contra el `pricing_version` vigente (Constitución IV, FR-036, FR-043)
- [ ] T018 Implementar en `back/app/services/metering/instrument.py` el cálculo de la fase `otros` al cerrar una petición: `reloj_de_pared_total − Σ(fases medidas)` (decisión de diseño #5, SC-005)
- [ ] T019 Implementar la construcción de los objetos `Cost` y `Timing` de una petición a partir de sus `phase_events`, en `back/app/services/metering/response.py`: propaga `cost_status = no_calculable` a `Cost.calculable`, incluye `pricing_date`, calcula `pct_of_budget` (FR-042, FR-043, FR-045, Constitución VII)
- [ ] T020 [P] Test unitario: la normalización de uso por familia de modelo produce `(units_in, units_out, unit_kind)` correcto para cada adaptador, incluida una respuesta con campos ausentes o malformados, en `back/tests/unit/test_bedrock_adapters.py` (Constitución III)
- [ ] T021 [P] Test unitario: la fase `otros` hace que la suma de fases medidas + `otros` iguale el reloj de pared total, con margen < 5 ms, en `back/tests/unit/test_metering_otros.py` (decisión de diseño #5, SC-005)

**Checkpoint**: una llamada simulada a cada familia de modelo produce un `UsageRecord` correcto; una excepción dentro de `instrument()` igual deja fila en `phase_events` con `latency_ms` poblado.

---

## Bloque 4: Módulo 0 — Adquisición (plan.md paso 4)

**Tareas**: T022–T032
**Depende de**: Bloque 3
**Carpetas**: `back/app/services/acquisition/`, `back/app/cli/acquire.py`, `back/tests/unit/`
**[US1]** — todas las tareas de este bloque

- [ ] T022 [US1] Implementar el chequeo de `robots.txt` por dominio antes de encolar cualquier URL, en `back/app/services/acquisition/robots.py` (FR-003, Constitución II)
- [ ] T023 [US1] Implementar el fetcher HTTP de adquisición en `back/app/services/acquisition/fetcher.py`: limitador de tasa por dominio (1 petición/2s, sin concurrencia), `User-Agent` identificable con correo de contacto, nunca reintenta 4xx, reintenta 5xx máximo dos veces con backoff exponencial (FR-004, FR-005, FR-006, Constitución II)
- [ ] T024 [US1] Implementar la heurística de bloqueo en `back/app/services/acquisition/blocking.py`: 403 sostenido o firma de página de desafío → abandono inmediato del dominio; 429 → reduce la tasa de ese dominio y solo escala a abandono si persiste tras la reducción (FR-007, research.md heurística anti-bot corregida)
- [ ] T025 [US1] Implementar el descubrimiento de URLs de producto (vía `sitemap.xml` o paginación de categoría) en `back/app/services/acquisition/discovery.py` (FR-002)
- [ ] T026 [P] [US1] Implementar los niveles 1 y 2 de la cascada de extracción (JSON-LD `schema.org/Product`, meta tags OpenGraph) en `back/app/services/acquisition/extract_structured.py` (FR-008, decisión de diseño #2)
- [ ] T027 [P] [US1] Implementar el nivel 3 de la cascada (extracción por LLM vía adaptador Bedrock, solo para campos aún faltantes, nunca inventa) en `back/app/services/acquisition/extract_llm.py` (FR-008, decisión de diseño #2)
- [ ] T028 [US1] Implementar el orquestador de la cascada en `back/app/services/acquisition/cascade.py`: nivel 1 → nivel 2 → nivel 3 en orden estricto, cada nivel invocado solo para los campos que el anterior dejó incompletos (decisión de diseño #2)
- [ ] T029 [US1] Implementar validación/descarte (título, precio > 0, moneda, imagen mínima, URL de origen) y deduplicación por `(retailer, sku)` + pHash en `back/app/services/acquisition/validate.py` (FR-009, FR-010, research.md pHash)
- [ ] T030 [US1] Implementar la descarga y almacenamiento local de la imagen principal en `back/app/services/acquisition/images.py` (FR-049, parte de adquisición)
- [ ] T031 [US1] Implementar el comando `back/app/cli/acquire.py`: orquesta descubrimiento → cascada → validación → escritura en `products`, imprime el reporte final (intentados/incorporados/descartados con motivo, dominios abandonados, advertencia explícita si < 300) (FR-011, FR-012, contracts/cli.md)
- [ ] T032 [P] [US1] Test unitario: la cascada de extracción respeta el orden estricto y no invoca el nivel LLM si JSON-LD ya completó todos los campos obligatorios, en `back/tests/unit/test_extraction_cascade.py` (decisión de diseño #2)

**Checkpoint** (Independent Test de US1, spec.md): correr `acquire` contra `sources.yaml` produce productos en `products` y un reporte con conteos y motivos de descarte, sin que exista todavía ninguna interfaz de búsqueda. Bloque más grande del plan (11 tareas) — en el límite de las ~12 que pediste marcar; no lo dividí porque cada tarea ya es una unidad de trabajo distinta y verificable por separado (rate limiting, heurística de bloqueo, 3 niveles de cascada + orquestador, validación, imágenes, CLI, test).

---

## Bloque 5: Módulo 1 — Enriquecimiento (plan.md paso 5)

**Tareas**: T033–T037
**Depende de**: Bloque 4 (necesita productos ya adquiridos)
**Carpetas**: `back/app/services/enrichment/`, `back/app/prompts/`, `back/app/cli/enrich.py`

- [ ] T033 Escribir el prompt de enriquecimiento visual versionado en `back/app/prompts/enrichment_v1.md` (Constitución X — nunca inline en código)
- [ ] T034 Implementar la llamada al modelo de visión vía el adaptador Bedrock en `back/app/services/enrichment/enrich.py`, incluida la escritura de `model_version`/`prompt_version` en `attributes` (FR-013, FR-016)
- [ ] T035 Implementar la validación del JSON devuelto contra `config/attributes.yaml`, con reintento único ante un valor fuera de enum y marca `needs_review = true` en el segundo fallo, en `back/app/services/enrichment/validate.py` (FR-014, Constitución VI)
- [ ] T036 Implementar el caché de enriquecimiento por `image_hash` para nunca reprocesar una imagen ya enriquecida, en `back/app/services/enrichment/cache.py` (FR-015)
- [ ] T037 Implementar el comando `back/app/cli/enrich.py`: orquesta enriquecimiento + caché, imprime conteo de enriquecidos/cacheados/marcados para revisión (contracts/cli.md)

**Checkpoint**: correr `enrich` dos veces seguidas sobre el mismo catálogo no genera ninguna llamada nueva al modelo en la segunda corrida.

---

## Bloque 6: Redacción del conjunto de evaluación (plan.md paso 6)

**Tareas**: T038
**Depende de**: Bloque 5 (necesita catálogo ya enriquecido para inspeccionar) — deliberadamente NO depende de los bloques 8/9: se redacta antes de que exista búsqueda.
**Carpetas**: `back/tests/fixtures/`
**[US6]**

- [ ] T038 [US6] Redactar el conjunto de 30-50 consultas de referencia con su(s) producto(s) esperado(s), inspeccionando a mano el catálogo ya enriquecido del Bloque 5, en `back/tests/fixtures/evaluation_set.yaml` — sin ejecutar ninguna búsqueda real todavía, para que las consultas no se sesguen hacia lo que el sistema ya sabe responder bien (FR-034)

**Checkpoint**: `evaluation_set.yaml` existe con 30-50 entradas, cada una con consulta + resultado(s) esperado(s), sin haber corrido nunca `POST /api/search`.

> Este bloque puede ejecutarse en paralelo con el Bloque 7 — ninguno depende del otro, ambos solo dependen del Bloque 5.

---

## Bloque 7: Módulo 2 — Indexación (plan.md paso 7)

**Tareas**: T039–T044
**Depende de**: Bloque 5 (necesita atributos/descripción enriquecidos; NO depende del Bloque 6)
**Carpetas**: `back/app/services/indexing/`, `back/app/cli/reindex.py`

- [ ] T039 [P] Implementar la generación del vector de imagen vía el adaptador de embedding en `back/app/services/indexing/embed_image.py` (FR-017, decisión de diseño #1)
- [ ] T040 [P] Implementar la generación del vector de texto a partir de la descripción visual enriquecida en `back/app/services/indexing/embed_text.py` (FR-017, decisión de diseño #1)
- [ ] T041 Implementar el guardado de ambos vectores como BLOB (con `dim`, `model_version`) en `back/app/services/indexing/store.py`
- [ ] T042 Implementar la interfaz única `search(vector, filtros, k)` en `back/app/services/indexing/search.py`: carga de matrices numpy a memoria al arrancar, mapeo índice↔`product_id`, producto punto sobre vectores normalizados, aplicación de filtros duros como prefiltro (FR-017, data-model.md §Interfaz única de búsqueda)
- [ ] T043 Implementar la fusión de vectores por modo (texto/similares/refinar) con los pesos de `config/models.yaml` en `back/app/services/indexing/fusion.py` (decisión de diseño #1)
- [ ] T044 Implementar el comando `back/app/cli/reindex.py`: orquesta embedding + guardado, imprime conteo/dimensión/versión de modelo (contracts/cli.md)

**Checkpoint**: `reindex` produce dos vectores por producto; `search()` devuelve resultados coherentes contra un vector de consulta de prueba.

---

## Bloque 8: Módulo 3 — Búsqueda por texto (plan.md paso 8)

**Tareas**: T045–T052
**Depende de**: Bloque 7
**Carpetas**: `back/app/services/search/`, `back/app/routers/search.py`, `back/app/schemas/`, `back/tests/contract/`, `back/tests/unit/`
**[US2]**

- [ ] T045 [US2] Escribir el prompt de descomposición de consulta versionado en `back/app/prompts/decompose_v1.md` (Constitución X)
- [ ] T046 [US2] Implementar `back/app/services/search/decompose.py`: separa filtros duros de descripción visual literal, clasifica metáfora/literal, calcula confianza, y traduce toda intención de exclusión a filtro/atributo **antes** de devolver la descripción literal — esta es la función que garantiza que ninguna negación llegue al embedder (FR-019, FR-020, Constitución I)
- [ ] T047 [US2] Implementar la recuperación de 100 candidatos vía `search()` con filtros duros como prefiltro en `back/app/services/search/retrieve.py`
- [ ] T048 [US2] Implementar el rerank de los 100 candidatos contra la consulta original, devolviendo los 20 mejores, en `back/app/services/search/rerank.py` (FR-024)
- [ ] T049 [US2] Implementar los schemas Pydantic de `POST /api/search` (request/response, las tres ramas de `status`) en `back/app/schemas/search.py` (contracts/api.md)
- [ ] T050 [US2] Implementar el endpoint `POST /api/search` en `back/app/routers/search.py`: rama `needs_clarification` si la confianza está bajo el umbral (sin ejecutar recuperación), rama `low_confidence_results` si ningún candidato supera el umbral de similitud, rama `ok` con `interpretation` transmitida tan pronto está disponible (FR-018, FR-021, FR-022, FR-023, FR-024, FR-056, Constitución VII)
- [ ] T051 [P] [US2] Test de contrato: `POST /api/search` cumple la forma de contracts/api.md en sus tres ramas de `status`, en `back/tests/contract/test_search.py`
- [ ] T052 [P] [US2] Test unitario: ninguna cadena con negación llega a la función de embedding — verifica que `decompose.py` traduce "sin estampado"/"que no sea de rayas" a filtro/atributo y que el texto pasado a `embed_text` nunca contiene la negación literal, en `back/tests/unit/test_negation_translation.py` (Constitución I — este es el test que hace verificable el artículo I del Constitution Check)

**Checkpoint** (Independent Test de US2): con el catálogo del Bloque 7, una consulta metafórica devuelve resultados e interpretación coherentes sin usar ninguna otra funcionalidad.

---

## Bloque 9: Módulo 4 — Similares y refinamiento (plan.md paso 9)

**Tareas**: T053–T059
**Depende de**: Bloque 8 (reutiliza el mismo camino de embedding/búsqueda)
**Carpetas**: `back/app/services/search/`, `back/app/routers/similar.py`, `back/app/routers/refine.py`, `back/tests/contract/`

- [ ] T053 [US3] Implementar `POST /api/similar` (schema + router): `search()` en modo similares, excluyendo el producto de origen (FR-025)
- [ ] T054 [US4] Escribir el prompt de traducción de instrucción de refinamiento versionado en `back/app/prompts/refine_v1.md` (Constitución X)
- [ ] T055 [US4] Implementar `back/app/services/search/refine.py`: traduce la instrucción a modificación de atributo o a condición exacta — nunca a una comparación por similitud con negación —, reconstruye la descripción y reembebe (FR-027, decisión de diseño #3, Constitución I)
- [ ] T056 [US4] Implementar la acumulación/recálculo de refinamientos a partir del arreglo recibido en cada petición, sin estado en el backend (FR-028, FR-029, FR-030)
- [ ] T057 [US4] Implementar la rama de instrucción no interpretable: devuelve la lista de atributos que sí se pueden modificar (FR-031)
- [ ] T058 [US4] Implementar el endpoint `POST /api/refine` (schema + router) en `back/app/routers/refine.py` (FR-026, contracts/api.md)
- [ ] T059 [P] [US3][US4] Test de contrato: `POST /api/similar` y `POST /api/refine` cumplen contracts/api.md, incluida la rama de instrucción no interpretable, en `back/tests/contract/test_similar_refine.py`

**Checkpoint** (Independent Test de US3/US4): pedir similares excluye el producto de origen; refinar dos veces y quitar un chip recalcula sin reiniciar la búsqueda.

---

## Bloque 10: Módulo 5 — Observabilidad y evaluación (plan.md paso 10)

**Tareas**: T060–T063
**Depende de**: Bloque 6 (conjunto ya redactado) y Bloques 8, 9 (pipeline de consulta completo generando datos reales)
**Carpetas**: `back/app/services/search/`, `back/app/cli/evaluate.py`, `back/tests/contract/`

- [ ] T060 [US6] Implementar la escritura en `query_log` (texto original, JSON descompuesto, IDs recuperados/reordenados, latencia total, costo total) al final de cada petición de `POST /api/search`, `POST /api/similar` y `POST /api/refine`, en `back/app/services/search/query_logging.py`, invocado desde los routers de los Bloques 8 y 9 (FR-033, SC-007)
- [ ] T061 [US6] Implementar el comando `back/app/cli/evaluate.py`: carga el conjunto del Bloque 6, ejecuta cada consulta contra el pipeline real de `POST /api/search`, compara contra los resultados esperados, calcula la métrica de acierto (FR-034)
- [ ] T062 [US6] Implementar el registro de corridas de evaluación (con timestamp) y la comparación contra la corrida anterior en `back/app/cli/evaluate.py` (FR-035)
- [ ] T063 [P] [US5] Test de contrato: `query_log.cost_micro_usd` de una consulta coincide exactamente con la suma de `cost_micro_usd` no nulos de sus `phase_events` asociadas, en `back/tests/contract/test_cost_reconciliation.py` (Constitución IV, SC-004, criterio de aceptación 6 del documento fuente)

**Checkpoint** (Independent Test de US6): `evaluate` produce una métrica reproducible; el registro de cualquier consulta permite reconstruir por qué salió cada resultado.

---

## Bloque 11: Módulo 6 — Superficie de costos y tiempos (plan.md paso 11)

**Tareas**: T064–T068
**Depende de**: Bloque 3 para el código; Bloques 4, 5, 7-10 para tener datos reales con los que validarlo
**Carpetas**: `back/app/routers/costs.py`, `back/app/services/metering/`, `back/app/cli/costs.py`, `back/tests/contract/`
**[US5]**

- [ ] T064 [US5] Implementar la agregación de sesión (`queries`, `total_usd`, `avg_per_query_usd`, `per_1000_usd`, tokens/docs acumulados, `latency_p50_ms`/`p95_ms`) en `back/app/services/metering/session.py` (FR-038, FR-039, FR-046)
- [ ] T065 [US5] Implementar la agregación de catálogo (costo único desglosado por sus tres fases + costo unitario por producto), como bucket separado que nunca se suma al de sesión, en `back/app/services/metering/catalog_cost.py` (FR-037, FR-041, Constitución V)
- [ ] T066 [US5] Implementar el endpoint `GET /api/costs/session` (schema + router) en `back/app/routers/costs.py`, con `pricing_version`/`pricing_date` visibles (FR-042, contracts/api.md)
- [ ] T067 [US5] Implementar el comando `back/app/cli/costs.py`: agrega siempre directamente sobre `phase_events` — nunca sumando `query_log.cost_micro_usd` —, da costo histórico total, promedio por consulta, cuántas consultas históricas tienen costo incompleto, y costo único de catálogo (FR-043, FR-047, contracts/cli.md)
- [ ] T068 [P] [US5] Test de contrato: `GET /api/costs/session` marca `calculable: false` y `usd: null` (nunca `0`) en la fase afectada cuando falta un precio en `pricing.yaml`, en `back/tests/contract/test_costs_not_calculable.py` (FR-043, Constitución VII)

**Checkpoint** (Independent Test de US5): tras cualquier consulta de los Bloques 8-9, el desglose de costo/tiempo es coherente y el bloque de catálogo aparece separado.

---

## Bloque 12: Frontend — pantalla única (plan.md paso 12)

**Tareas**: T069–T076
**Depende de**: Bloques 8 y 9 (consume esos endpoints)
**Carpetas**: `front/`

- [ ] T069 Inicializar el proyecto Vite/React 18 en `front/` (`package.json`, `vite.config.js`, proxy de `/api` al backend)
- [ ] T070 [P] Implementar el cliente HTTP tipado hacia contracts/api.md en `front/src/api/client.js`
- [ ] T071 Implementar `front/src/App.jsx`: pantalla única, sin router, con el flujo buscar → grilla → producto → similares → refinar
- [ ] T072 [P] [US2] Implementar la barra de búsqueda + la línea de interpretación transmitida tan pronto está disponible, en `front/src/components/SearchBar.jsx` (FR-018, FR-021, FR-056)
- [ ] T073 [P] [US2] Implementar la grilla de resultados + tarjeta de producto, con el enlace a la tienda de origen siempre visible, en `front/src/components/ResultsGrid.jsx` (FR-024, FR-032, FR-052)
- [ ] T074 [US3] Implementar el panel de producto con la acción "ver similares" en `front/src/components/ProductPanel.jsx` (FR-025)
- [ ] T075 [US4] Implementar la caja de instrucción de refinamiento en lenguaje natural, los chips removibles individualmente y el estado acumulado, en `front/src/hooks/useRefinements.js` + `front/src/components/RefinementChips.jsx` (FR-026, FR-028, FR-029, FR-030, FR-031)
- [ ] T076 [US2] Implementar el manejo de las ramas `needs_clarification`/`low_confidence_results` en la UI de búsqueda (FR-022, FR-023)

**Checkpoint** (SC-002): buscar → abrir producto → ver similares → refinar dos veces → abrir el link, sin recargar la página ni abrir pestañas.

---

## Bloque 13: Frontend — panel de costos/tiempos (plan.md paso 13)

**Tareas**: T077–T081
**Depende de**: Bloques 11 y 12
**Carpetas**: `front/src/components/`, `front/src/hooks/`
**[US5]**

- [ ] T077 [US5] Implementar el cajón colapsable del panel de costos/tiempos (inicialmente contraído), con la cifra de costo total + extrapolación a 1.000 consultas + barra apilada de reparto por fase + fecha de vigencia de precios en el encabezado, en `front/src/components/CostPanel.jsx` (FR-039, FR-042, FR-054)
- [ ] T078 [P] [US5] Implementar la tabla por fase (unidades de entrada/salida y costo simultáneos, sufijo `tok`/`doc`) en `front/src/components/CostBreakdownTable.jsx` (FR-040)
- [ ] T079 [P] [US5] Implementar el bloque de catálogo visualmente separado con el costo unitario por producto indexado en `front/src/components/CatalogCostBlock.jsx` (FR-037, FR-041)
- [ ] T080 [P] [US5] Implementar la vista de cascada de tiempos (una barra por fase, posicionada por `offset_ms`, dimensionada por `duration_ms`), con los mismos colores por fase que la vista de costos, más el total de la petición contra el presupuesto con el porcentaje consumido, en `front/src/components/TimingCascade.jsx` (FR-045, FR-055)
- [ ] T081 [US5] Implementar el hook de sesión de costos (`front/src/hooks/useCostSession.js`): llama `GET /api/costs/session` y actualiza el panel tras cada operación

**Checkpoint** (Independent Test de US5, quickstart Validación 5): el panel muestra costo, desglose, catálogo separado, cascada de tiempos con los mismos colores, y cuadra visualmente contra `costs` de línea de comandos.

---

## Bloque 14: Dockerización y persistencia (plan.md paso 14)

**Tareas**: T082–T089
**Depende de**: que los Bloques 1-13 ya corran en modo desarrollo sin Docker
**Carpetas**: raíz del repo, `back/Dockerfile`, `back/.dockerignore`, `front/Dockerfile`, `front/.dockerignore`, `docker-compose.yml`, `.env.example`

- [ ] T082 Escribir `back/Dockerfile` multi-etapa: `uv sync --frozen --no-dev`, imagen final sin `uv`/compiladores, usuario sin privilegios, healthcheck (Constitución XI; Restricción técnica "Solo `uv`")
- [ ] T083 [P] Crear `back/.dockerignore`: excluye `.venv`, `data`, `__pycache__`, `.pytest_cache`, HTML crudo de adquisición (Restricción técnica "`.dockerignore` obligatorio")
- [ ] T084 [P] Escribir `front/Dockerfile` multi-etapa: build Node → nginx sirviendo estáticos + proxy `/api` al backend
- [ ] T085 [P] Crear `front/.dockerignore`: excluye `node_modules`, `dist` (Restricción técnica "`.dockerignore` obligatorio")
- [ ] T086 Escribir `docker-compose.yml`: servicios `back` + `front`, `back/data` como volumen **nombrado**, credenciales de AWS vía `environment:` desde `.env` (Constitución IX, XI)
- [ ] T087 [P] Crear `.env.example` documentando las claves de AWS esperadas sin valores (Constitución XI)
- [ ] T088 Ejecutar `docker compose up` end-to-end y validar Validación 2 de quickstart.md (ambos servicios arriba, sin pasos manuales)
- [ ] T089 Ejecutar Validación 8 de quickstart.md: destruir y recrear los contenedores (**nunca** `down -v`) y confirmar que el catálogo persiste (FR-048, SC-009, Constitución IX)

**Checkpoint** (criterio de aceptación 10 y 11 del documento fuente): `docker compose up` funciona sin pasos manuales; destruir/recrear conserva el catálogo.

---

## Tabla de trazabilidad — FR → tarea(s)

| FR | Tarea(s) | FR | Tarea(s) |
|---|---|---|---|
| FR-001 | T006 | FR-029 | T056 |
| FR-002 | T025 | FR-030 | T056 |
| FR-003 | T022 | FR-031 | T057 |
| FR-004 | T023 | FR-032 | T073 |
| FR-005 | T023 | FR-033 | T060 |
| FR-006 | T023 | FR-034 | T038, T061 |
| FR-007 | T024 | FR-035 | T062 |
| FR-008 | T026, T027, T028 | FR-036 | T017 |
| FR-009 | T029 | FR-037 | T065 |
| FR-010 | T029 | FR-038 | T064 |
| FR-011 | T031 | FR-039 | T064, T077 |
| FR-012 | T031 | FR-040 | T019, T078 |
| FR-013 | T034 | FR-041 | T065, T079 |
| FR-014 | T035 | FR-042 | T019, T066, T077 |
| FR-015 | T036 | FR-043 | T017, T019, T068 |
| FR-016 | T034 | FR-044 | T017 |
| FR-017 | T039, T040, T042 | FR-045 | T019, T080 |
| FR-018 | T050, T072 | FR-046 | T064 |
| FR-019 | T046 | FR-047 | T067 |
| FR-020 | T046 | FR-048 | T086, T089 |
| FR-021 | T050, T072 | FR-049 | T005, T030, T089 |
| FR-022 | T050 | FR-050 | T033, T071 *(transversal)* |
| FR-023 | T050 | FR-051 | **— sin tarea, satisfecho por diseño** |
| FR-024 | T048, T050 | FR-052 | T073 |
| FR-025 | T053 | FR-053 | **— sin tarea, satisfecho por diseño (T005)** |
| FR-026 | T058, T075 | FR-054 | T077 |
| FR-027 | T055 | FR-055 | T080 |
| FR-028 | T056 | FR-056 | T050, T072 |

**Huecos declarados**: ninguno real. FR-051 (nunca almacenar datos personales) y FR-053 (imágenes nunca redistribuidas fuera del sistema) son restricciones prohibitivas — se cumplen por **ausencia** de la característica prohibida (el esquema de data-model.md no tiene ningún campo de dato personal; el mecanismo de imágenes de T005 solo sirve estáticos dentro del propio backend, nunca los republica), no por una tarea que "construya" el requisito. Se listan aparte para que quede explícito que la cobertura es real y no un olvido, tal como pediste.

---

## Ruta crítica y paralelismo

**Cadena estrictamente secuencial** (dependencia real de datos, no reordenable): 1 → 2 → 3 → 4 → 5 → {6 y 7 en paralelo} → 8 → 9 → 10. El Bloque 11 depende de 3 para el código pero de 4,5,7-10 para tener datos reales que agregar — se puede escribir en paralelo con 4-10 si hay capacidad, pero no se puede *validar* hasta que esos bloques generen `phase_events` reales. El Bloque 14 depende de que 1-13 ya funcionen en modo desarrollo.

**Paralelismo real dentro de la cadena**: el Bloque 6 (redactar el conjunto de evaluación) y el Bloque 7 (indexación) dependen ambos solo del Bloque 5, y ninguno del otro — se pueden hacer en cualquier orden entre sí, o simultáneamente si hay dos sesiones disponibles.

**Sobre adelantar el frontend (Bloques 12-13) contra respuestas simuladas**: dado que describes tu flujo como sesiones secuenciales (una persona/sesión, un bloque a la vez), adelantar 12-13 no aporta nada — de todas formas vas a llegar a ellos en orden y para entonces 8-9 y 11 ya estarán reales. La pregunta tiene sentido solo si en algún momento corres dos sesiones en paralelo (por ejemplo, otra sesión de Claude Code en la carpeta `front/`). En ese caso:

- **Sí es seguro** adelantar el armazón visual del Bloque 12 (T069-T071, T073-T075: estructura de pantalla, grilla, panel de producto, chips) contra JSON de ejemplo escrito a mano siguiendo `contracts/api.md` — esos contratos ya están congelados desde la Fase 1 del plan y no van a cambiar.
- **No es seguro** darlo por terminado sin el backend real: el `Independent Test` de cada user story en spec.md (p. ej. "una consulta metafórica devuelve resultados que un evaluador humano considera acertados") solo se puede verificar contra el pipeline real, no contra un mock.
- **Advertencia concreta en T072**: el transporte exacto de `interpretation` en streaming (FR-056) quedó explícitamente abierto en contracts/api.md ("el detalle de transporte se decide en /speckit-tasks") y esta ronda de tareas tampoco lo resolvió — es una decisión de implementación menor que toca resolver al construir T050/T072 juntos. Si el frontend se adelanta contra un mock que asume un transporte distinto al que el backend termine implementando, T072 necesita rehacerse parcialmente.
- El Bloque 13 (panel de costos) es igual de seguro de adelantar en estructura visual (los tipos `Cost`/`Timing` también están congelados), pero su verificación real (que las cifras mostradas cuadren con `costs` de CLI) depende por completo del Bloque 11.

---

## Notas

- `[P]` = archivos distintos, sin dependencia de una tarea incompleta del mismo bloque.
- `[US#]` = a qué historia de usuario de spec.md es atribuible la tarea; ausente en bloques de infraestructura compartida (1, 2, 3, 5, 7, 14), igual que Setup/Foundational en el formato estándar.
- Cada bloque termina en un checkpoint verificable — no se pasa al siguiente bloque sin poder confirmarlo.
- El Bloque 4 (Adquisición) quedó en 11 tareas, el más grande del plan y en el límite de las ~12 pedidas — señalado arriba en vez de partirlo por mi cuenta, tal como pediste.
