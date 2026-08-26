# Research & Design Decisions: Copiloto de Búsqueda Semántica de Ropa

Todas las decisiones de stack en esta sección ya estaban tomadas en `Spec-First_Copiloto_Ropa.md`; aquí se organizan y se justifican contra el spec y la constitución, no se vuelven a decidir. Las marcadas **[DECISIÓN NUEVA]** son las que este plan tuvo que tomar porque ni el spec ni el documento fuente las cubrían — se listan también en el resumen final para que se revisen antes de `/speckit-tasks`.

## Stack — extraído del documento fuente, sin cambios

**Decision**: Backend Python 3.12 + FastAPI + Uvicorn + Pydantic, entorno gestionado con `uv`. Frontend React 18 + Vite, pantalla única sin router ni librería de estado global. Almacenamiento SQLite, un archivo, SQL directo sin ORM. Búsqueda por similitud con numpy en memoria (producto punto sobre vectores normalizados) detrás de una interfaz única `search(vector, filtros, k)`. Modelos vía Amazon Bedrock. Dos carpetas raíz (`back/`, `front/`), Dockerfile multi-etapa cada una, orquestadas con docker compose.

**Rationale**: Documento fuente §5 "Arquitectura — Stack". Encaja con la escala del proyecto (300-1.000 productos, un usuario concurrente): un archivo SQLite y matrices numpy en memoria no necesitan un motor de base de datos separado ni un servicio de búsqueda vectorial externo para ese volumen, y evitan operar infraestructura adicional en un demo. La interfaz `search()` única es lo que permite migrar a S3 Vectors u OpenSearch más adelante sin refactorizar el resto del sistema si el catálogo crece a decenas de miles de productos (documento fuente §6 "Escala").

**Alternatives considered**: Ninguna evaluada por este plan — son decisiones ya tomadas por el usuario y fuera de mandato de reapertura. Si alguna hubiera parecido equivocada frente al spec, este documento lo señalaría aquí; no fue el caso.

## Asignación de modelo por fase — extraído del documento fuente

**Decision**:

| Slot | Cuándo corre | Modelo | Criterio |
|---|---|---|---|
| Extracción HTML (nivel 3 de la cascada) | Offline, por producto | Claude Haiku (Bedrock) | Barato, tarea mecánica |
| Enriquecimiento visual | Offline, 1× por SKU | Claude Sonnet (Bedrock) | Calidad; se paga una sola vez |
| Descomposición de consulta | Runtime, cada consulta | Claude Haiku (Bedrock) | Presupuesto de latencia < 500 ms |
| Embedding (imagen + texto) | Offline y runtime | Nova 2 Multimodal Embeddings | 1024 dimensiones, `us-east-1` |
| Rerank | Runtime, cada consulta | Cohere Rerank 3.5 (Bedrock) | Cross-encoder sobre los 100 candidatos |

Los identificadores concretos de cada modelo viven en `config/models.yaml` (Constitución X); esta tabla es la asignación de *slot → familia de modelo*, no el ARN/ID exacto que va en config.

**Rationale**: Documento fuente §5 "Modelos — cinco slots distintos". El criterio de cada fila ya está en el documento y es consistente con el spec: la descomposición necesita ser barata y rápida porque corre en cada consulta bajo presupuesto de 500 ms, mientras que el enriquecimiento se paga una sola vez por producto y puede permitirse un modelo de mayor calidad.

**Alternatives considered**: Ninguna — asignación ya decidida.

## Decisión de diseño 1 — Dos vectores por producto, fusión ponderada por modo

**Decision**: Cada producto tiene dos vectores independientes (imagen, texto enriquecido). La búsqueda combina ambos con pesos que dependen del modo:

```
modo texto      0.7 * texto  +  0.3 * imagen
modo similares  0.3 * texto  +  0.7 * imagen
modo refinar    0.7 * texto  +  0.3 * imagen
```

Los pesos viven en `config/models.yaml`, nunca en código (Constitución X).

**Rationale**: Documento fuente §5 "Fusión de vectores". En modo texto y refinar domina la semántica descrita (lo que el comprador dijo con palabras); en modo similares domina la coincidencia visual directa, que es lo que "productos parecidos a este" significa para un comprador. Que los pesos sean configurables permite tunearlos con el conjunto de evaluación (FR-034/035) sin desplegar código nuevo.

**Alternatives considered**: Un solo vector combinado (concatenado o promediado antes de indexar) — descartado porque fija el peso relativo texto/imagen en tiempo de indexación, no de consulta, y el spec exige tres proporciones distintas según el modo (User Stories 2-4).

## Decisión de diseño 2 — Cascada de extracción estrictamente ordenada

**Decision**: JSON-LD (`schema.org/Product`) → meta tags OpenGraph → extracción por LLM, en ese orden, sin saltarse niveles. El LLM solo se invoca si los dos niveles anteriores fallan o dejan campos obligatorios incompletos, y nunca inventa un campo que no puede determinar: devuelve `null`.

**Rationale**: Documento fuente §3 Módulo 0 "Cascada de extracción". JSON-LD es gratis, determinista y la fuente preferida; llamar al LLM primero sería gastar dinero en algo que el marcado estructurado ya resuelve sin ambigüedad la mayoría de las veces. Implementado como cadena de responsabilidad: cada nivel se ejecuta y, si dejó campos `null`, el siguiente nivel se invoca únicamente para esos campos faltantes, no para reprocesar el producto entero.

**Alternatives considered**: Extracción por LLM directa sobre el HTML completo para todos los productos — descartada explícitamente por costo y por determinismo: el marcado estructurado no varía entre corridas, un LLM sí.

## Decisión de diseño 3 — Refinamiento por mutación de atributos + reembedding

**Decision**: Una instrucción de refinamiento modifica el JSON de atributos del producto de origen (o se traduce a un filtro duro cuando el atributo no es parte de la descripción visual, p. ej. un rango de precio). El JSON resultante se vuelve a convertir en descripción textual y se reembebe. Nunca se suman ni restan vectores directamente.

**Rationale**: Documento fuente §3 Módulo 4. La aritmética vectorial (`vector_origen + vector("manga larga") - vector("manga corta")`) es frágil: el resultado de una resta/suma de embeddings rara vez cae cerca de la región semántica esperada, porque los espacios de embedding no son composicionales de forma confiable para instrucciones de lenguaje natural. Modificar el JSON estructurado y reembeber desde texto es determinista y reutiliza exactamente el mismo camino que la búsqueda por texto (Decisión 1), incluida la traducción de negaciones a filtro (Constitución I).

**Alternatives considered**: Aritmética vectorial sobre los embeddings existentes — descartada por el propio documento fuente ("La aritmética es frágil y rara vez produce lo esperado").

## Decisión de diseño 4 — Capa de adaptadores Bedrock que normaliza el uso

**Decision**: Un adaptador por familia de modelo (`services/bedrock/`) traduce la respuesta cruda de cada llamada a un `UsageRecord(units_in, units_out, unit_kind)` uniforme, antes de que la capa de `metering` calcule costo o escriba `phase_events`. Claude reporta tokens en un campo de la respuesta, los modelos de embedding de otra forma, y el rerank no habla de tokens en absoluto (reporta documentos procesados) — el adaptador es el único lugar que conoce esa diferencia; todo lo que está aguas abajo (metering, `phase_events`, el panel de costos) solo ve la forma normalizada.

**Rationale**: Es la pieza que hace posible el criterio de cuadre exacto del spec (SC-004: el costo total mostrado coincide, sin margen de error, con la suma de las etapas) y la Constitución III (unidades crudas, nunca solo el costo calculado): si cada servicio de negocio parseara la respuesta de Bedrock a su manera, un cambio de formato de un solo proveedor rompería el cuadre en silencio.

**Alternatives considered**: Parsear la respuesta de Bedrock inline en cada servicio que hace la llamada (acquisition, enrichment, search) — descartado porque duplica la lógica de parseo tres veces y hace que un cambio de formato de respuesta de un modelo requiera tocar múltiples servicios en vez de un solo adaptador.

**Excepción de implementación (Bloque 3) — el slot `embedding` tiene dos funciones normalizadoras, no una**: la formulación de arriba ("un adaptador por familia... traduce la respuesta cruda... a un `UsageRecord` uniforme") asume que la respuesta misma trae suficiente información para normalizarla. Eso no es cierto para `embedding`: Nova 2 Multimodal Embeddings factura distinto según qué modalidad se embebió — `tokens` para texto, `imagenes` para imagen — bajo el mismo slot (`config/pricing.yaml` declara tarifa para ambos `unit_kind` dentro de `rates.embedding`), y la respuesta de la llamada no distingue por sí sola cuál modalidad fue. Quien sí lo sabe es el llamador: el Módulo 2 invoca `embed_image`/`embed_text` por separado. Por eso `services/bedrock/adapters/embedding.py` expone dos funciones — `normalize_image_embedding_usage()` y `normalize_text_embedding_usage()` — en vez de una sola que adivine el `unit_kind` a partir de la forma de la respuesta. Claude y el rerank sí encajan en la formulación original de "un adaptador, una función": su `unit_kind` es fijo por familia y no depende de qué llamó el invocador. El Bloque 7 (indexación), que es quien invoca ambas funciones de `embedding.py`, debe elegir la que corresponde a la llamada que está haciendo, no una función única de la que espere que infiera la modalidad.

## Decisión de diseño 5 — `phase_events` nombrada por fase, fase `otros` residual

**Decision**: La tabla de eventos de instrumentación se llama por la fase, no por el costo, porque cubre fases con costo (llamadas a modelo) y fases sin costo (búsqueda vectorial local, que cuesta cero pero tarda). Al cerrar cada petición, el sistema calcula una fase adicional `otros` como `reloj_de_pared_total_de_la_petición − Σ(duración de las fases medidas)`, que absorbe red y serialización — tramos que no pertenecen a ninguna fase de negocio concreta.

**Rationale**: Documento fuente §5 "Esquema de base de datos" y §6 "Costos y su medición": nombrar la tabla por el costo llevaría a omitir las fases locales sin costo, y esas fases sin costo siguen siendo relevantes para la cascada de tiempos (SC-005 exige que la suma de tramos coincida con el total). Calcular `otros` como diferencia, en vez de instrumentarlo explícitamente, garantiza que los tramos *siempre* sumen el total sin depender de que el desarrollador se acuerde de medir cada micro-paso de red/serialización.

**Alternatives considered**: Dos tablas separadas, una de costos y otra de tiempos — descartada explícitamente por el documento fuente ("Las fases de tiempo no son el mismo conjunto que las fases de costo. Reutilizar una sola lista para ambos hace que los tramos nunca cuadren") en el sentido inverso: la solución elegida es una sola tabla de *eventos* con columnas de costo nullable, no dos listas de fases distintas: cada evento sabe si tuvo costo o no, y el total de tiempo siempre incluye todos los eventos.

## Decisión de diseño 6 — Reloj monótono para latencia

**Decision**: Toda medición de latencia usa un reloj monótono (p. ej. `time.monotonic()`), nunca hora de pared (`time.time()` / `datetime.now()`).

**Rationale**: Un ajuste de reloj del sistema (NTP, cambio de huso horario, hibernación) con hora de pared puede producir duraciones negativas o saltos artificiales, lo que rompería silenciosamente el cuadre entre la suma de fases y el total de la petición (Decisión 5, SC-005). El reloj monótono no retrocede nunca dentro de un mismo proceso.

**Alternatives considered**: Hora de pared con corrección post-hoc — descartada porque añade complejidad para corregir un problema que el reloj monótono evita por construcción.

---

## Decisiones nuevas de este plan — no cubiertas por spec ni documento fuente

**[DECISIÓN NUEVA] Cliente para llamar a Bedrock — `boto3`**

**Decision**: Usar `boto3` (el SDK oficial de AWS para Python), específicamente el cliente `bedrock-runtime`, como la única vía para invocar cualquiera de los cinco slots de modelo.

**Rationale**: El documento fuente decide "modelos vía Amazon Bedrock" pero no nombra el SDK. `boto3` es el cliente oficial y el único soportado por AWS para Python; no hay una alternativa real a evaluar sin salirse de "vía Bedrock" tal como está decidido. Se documenta como decisión nueva porque, en sentido estricto, ningún texto fuente lo nombra literalmente.

**Alternatives considered**: Llamadas HTTP directas firmadas con SigV4 a mano — descartado por reinventar lo que `boto3` ya resuelve, sin ningún beneficio para un demo.

**[DECISIÓN NUEVA] Heurística de detección de bloqueo anti-bot**

**Decision**: Un dominio se marca como bloqueado y se abandona (Constitución II) cuando ocurre cualquiera de: (a) código de estado 403 sostenido — más de una respuesta 403 para ese dominio dentro de la corrida —, o (b) el cuerpo de la respuesta coincide con firmas conocidas de páginas de desafío (p. ej. marcado de Cloudflare/hCaptcha/reCAPTCHA en el HTML). Un 429 no marca bloqueo por sí solo: reduce la tasa de solicitudes futuras a ese dominio (p. ej. duplicando el intervalo mínimo entre peticiones respecto al límite base de 1/2s) — la solicitud que recibió el 429 no se reintenta, sigue sin reintentarse (FR-006); solo las solicitudes siguientes, para URLs aún no procesadas, salen a la tasa reducida. Únicamente si, ya con la tasa reducida, el dominio sigue devolviendo 429 de forma sostenida, se escala a bloqueo y abandono igual que un 403 sostenido. Esta heurística vive en `services/acquisition/`, es configurable (umbral de "sostenido", factor de reducción de tasa), y su lista de firmas de desafío es datos, no lógica dispersa.

**Rationale**: El documento fuente exige la regla de abandono ante bloqueo anti-bot (FR-007) pero no especifica cómo detectarlo, y por separado exige que un 4xx nunca se reintente (FR-006). Un 429 normalmente comunica "vas muy rápido", no "no eres bienvenido" — tratarlo igual que un 403 sostenido escala innecesariamente al abandono completo de un dominio por una señal que el limitador de tasa propio (1 petición/2s por dominio) ya debería evitar en la mayoría de los casos, y acerca el riesgo de no alcanzar los 300 productos mínimos sin necesidad. Reducir la tasa ante un 429 no es reintentar la solicitud que lo devolvió: son solicitudes nuevas, para URLs distintas, a un ritmo más lento.

**Alternatives considered**: Tratar 429 igual que 403 (abandono inmediato) — es lo que decía la versión anterior de esta heurística; se descarta por ser demasiado agresivo frente a una señal de control de tasa, no de rechazo. Ignorar el 429 por completo (sin reducir tasa ni poder escalar) — descartado porque un 429 que persiste incluso después de reducir la tasa sí es una señal legítima de que ese dominio no tolera ni la tasa reducida, y debe poder desembocar en abandono como último recurso, igual que un 403 sostenido.

**[DECISIÓN NUEVA] Algoritmo de hash perceptual para deduplicación de imágenes**

**Decision**: `pHash` (hash perceptual basado en DCT) para comparar imágenes de producto y deduplicar (FR-010), con un umbral de distancia de Hamming configurable en `config/models.yaml`.

**Rationale**: El documento fuente pide "hash perceptual de la imagen" sin nombrar el algoritmo. `pHash` es el más usado para este propósito porque tolera recompresión/redimensionado leve (común entre CDNs de distintas tiendas mostrando la misma foto de fabricante), a diferencia de un hash criptográfico exacto.

**Alternatives considered**: `dHash` (basado en gradiente) — también válido y más barato de calcular; se prefiere `pHash` por mejor tolerancia a variaciones de compresión, que es el caso más probable entre tiendas distintas. Hash criptográfico exacto (MD5/SHA) sobre los bytes de la imagen — descartado porque no detecta la misma foto servida en dos resoluciones o con metadata distinta, que es el caso real de productos duplicados entre listados.

**[DECISIÓN NUEVA] Dónde y cómo viven los umbrales configurables (confianza, similitud)**

**Decision**: El umbral de confianza de descomposición (documento fuente: 0.5) y el umbral mínimo de similitud (sin valor numérico en ningún documento) viven como valores por defecto en `config/models.yaml`, ajustables sin tocar código, tal como exige el spec (Assumptions: "criterios configurables cuyo valor exacto se ajusta durante la implementación"). Valor por defecto propuesto para el umbral de similitud: a determinar empíricamente contra el conjunto de evaluación (FR-034) durante la primera corrida real, documentado en ese archivo de config con un comentario de cuándo se fijó.

**Rationale**: El spec deliberadamente no fija el número de similitud (es tuning, no requisito de producto); el plan necesita decir *dónde* vive ese número aunque no *cuál* es, para que la implementación no lo hardcodee.

**Alternatives considered**: Ninguna — es una decisión de ubicación, no de valor.

**[DECISIÓN NUEVA] Sin framework de test de frontend**

**Decision**: Este plan no introduce un framework de test automatizado de UI (Vitest, React Testing Library, Playwright, etc.). La validación de frontend se hace manualmente contra `quickstart.md`, siguiendo la guía del proyecto de probar en navegador antes de reportar una funcionalidad de UI como terminada.

**Rationale**: Ni el spec ni el documento fuente deciden un framework de test de frontend, y no es una decisión de stack que este plan deba tomar por su cuenta sin que el usuario la revise — se deja explícitamente abierta en vez de introducir una dependencia nueva no solicitada.

**Alternatives considered**: Añadir Vitest + React Testing Library por defecto — descartado por ahora precisamente porque sería una decisión de stack nueva, y el mandato de este plan es organizar decisiones ya tomadas, no tomar decisiones nuevas de stack sin señalarlas.

**[DECISIÓN NUEVA] Orden de implementación de 14 pasos**

**Decision**: Ver plan.md — orden sintetizado a partir de las dependencias reales entre módulos (0→1→2→3→4→5→6) y las secciones de arquitectura/infraestructura del documento fuente.

**Rationale**: El usuario indicó que "el documento fuente ya trae uno de trece pasos". Tras leer el documento completo, no existe un listado numerado de trece pasos de implementación — solo la numeración de Módulos (0-6) y de Flujos (0-4), y una lista de 7 sub-pasos específica del Flujo 0 de adquisición. Se construyó un orden de 14 bloques a partir de las dependencias de datos entre módulos (p. ej. no se puede indexar sin haber enriquecido, no se puede enriquecer sin haber adquirido) y de la separación arquitectónica (capa de adaptadores/metering primero porque todo lo demás la usa; Docker al final porque el NFR exige que el proyecto funcione sin Docker en desarrollo). Se señala aquí explícitamente para que se revise antes de tratarlo como si viniera literalmente del documento fuente. El bloque de redacción del conjunto de evaluación se separó del bloque que lo ejecuta y quedó justo después del enriquecimiento, para que las 30-50 consultas se escriban sin haber visto todavía qué devuelve el sistema.

**Alternatives considered**: Seguir el orden de aparición de los Módulos 0-6 tal cual, sin intercalar la capa de adaptadores/metering al inicio — descartado porque instrumentar cada módulo *después* de construirlo obliga a modificar código ya escrito para envolverlo en `metering.instrument()`, en vez de escribirlo instrumentado desde el primer commit.
