# Implementation Plan: Copiloto de Búsqueda Semántica de Ropa

**Branch**: `001-busqueda-semantica-ropa` | **Date**: 2026-08-25 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `/specs/001-busqueda-semantica-ropa/spec.md`

## Summary

Construir, desde cero, un demo de búsqueda semántica de ropa: el sistema sale a la web y construye su propio catálogo (adquisición → enriquecimiento visual → indexación), expone búsqueda por lenguaje natural con soporte de metáforas, similares y refinamiento conversacional acumulativo, y mide de forma transparente y total el costo y el tiempo de cada operación, con el costo de catálogo siempre separado del costo por consulta.

El stack ya está decidido (backend Python/FastAPI gestionado con `uv`, frontend React/Vite de una sola pantalla, SQLite sin ORM, búsqueda por similitud con numpy en memoria, modelos vía Amazon Bedrock, dos contenedores orquestados con docker compose); este plan organiza esas decisiones contra el spec y la constitución, define el esquema de datos, los contratos de API/CLI, y las seis decisiones de diseño no obvias que el usuario pidió dejar explícitas, sin reabrir ninguna decisión de stack ya tomada.

## Technical Context

**Language/Version**: Python 3.12 (backend) · JavaScript (ES2020+) vía React 18 + JSX (frontend)

**Primary Dependencies**: FastAPI + Uvicorn + Pydantic, gestionados con `uv` (backend) · React 18 + Vite, sin router ni librería de estado global (frontend) · cliente del SDK de AWS para Bedrock Runtime — ver research.md, decisión no cubierta literalmente por el documento fuente

**Storage**: SQLite, un solo archivo en `back/data/`, SQL directo sin ORM; imágenes de producto descargadas y servidas como estáticos propios (nunca hotlink)

**Testing**: `pytest` para el backend (contract tests de los endpoints, unit tests de la cascada de extracción / traducción de negaciones / normalización de uso Bedrock / cálculo de fase `otros`) — ya es convención del proyecto (`uv run pytest` en CLAUDE.md). Para el frontend no hay framework de test decidido ni en el spec ni en el documento fuente; este plan usa `quickstart.md` como guía de validación manual en navegador y deja explícitamente abierta la decisión de un framework de test de UI — ver research.md.

**Target Platform**: Contenedores Linux vía Docker Compose (paridad dev/producción); navegador moderno de escritorio para el frontend; también debe correr sin Docker en desarrollo local (`uv run uvicorn --reload` + `npm run dev`, proxy de Vite a `/api`)

**Project Type**: Web application — dos carpetas raíz independientes, `back/` y `front/`, cada una con su propio Dockerfile multi-etapa

**Performance Goals**:
- p95 de una búsqueda completa < 2000 ms (spec SC-006)
- descomposición de intención < 500 ms (presupuesto interno de esa sub-fase, documento fuente §6)
- búsqueda por similitud en memoria < 10 ms (documento fuente §6)
- overhead propio de la instrumentación de costos/tiempos < 5 ms por consulta (documento fuente §6)

**Constraints**:
- margen de cuadre entre la suma de fases y el reloj de pared de la petición < 5 ms (spec SC-005)
- 1 petición cada 2 s por dominio en adquisición, sin concurrencia dentro del mismo dominio (spec FR-004)
- 1 usuario concurrente; no se optimiza para carga (spec Assumptions)
- `back/data` DEBE persistir como volumen nombrado, nunca destruido junto con los contenedores (Constitución IX)
- ninguna negación llega a la función de embedding (Constitución I)

**Scale/Scope**: catálogo de 300 a 1.000 productos de una sola categoría (camisas casuales de hombre), 3 a 5 tiendas de origen, conjunto de evaluación de 30 a 50 consultas

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

No se marcan casillas: para cada artículo se indica el mecanismo concreto del plan que lo garantiza. Los once principios y las dos restricciones técnicas quedan cubiertos; ninguno queda sin mecanismo.

- **I. Sin negaciones embebidas** — El servicio de descomposición (`services/search/decompose.py`, modelo de descomposición) y el de refinamiento (`services/search/refine.py`) corren *antes* del embedding y producen `{filtros_duros, descripcion_literal}`; el adaptador de embedding (`services/indexing/embed.py`) solo acepta ese `descripcion_literal` ya despojado de exclusiones — no existe ninguna ruta de código que pase el texto crudo del usuario o de la instrucción de refinamiento directo al embedder.
- **II. Adquisición respetuosa, nunca evasiva** — `services/acquisition/` consulta `robots.txt` antes de encolar cualquier URL, aplica un limitador por dominio (1 req/2 s, sin concurrencia) implementado como cola secuencial por dominio, descarta sin reintento cualquier 4xx, reintenta 5xx con backoff exponencial acotado a 2 intentos, y ante una señal de bloqueo automatizado marca el dominio como abandonado y continúa — sin rotación de user-agent, proxy ni otra técnica de evasión.
- **III. Unidades crudas, nunca solo el costo calculado** — La capa de adaptadores Bedrock (decisión de diseño #4) devuelve un `UsageRecord(units_in, units_out, unit_kind)` parseado directo del cuerpo de respuesta de cada familia de modelo, antes de cualquier multiplicación por precio; ese registro crudo, no solo el USD derivado, es lo que `metering.instrument()` escribe en `phase_events`.
- **IV. Instrumentación total y fuente única de verdad** — Todo punto de llamada a un modelo o a la búsqueda vectorial pasa por `metering.instrument()` (un context manager con temporizador monótono) que escribe su fila de `phase_events` en un bloque `try/finally`, así la llamada termine en éxito o en excepción; el endpoint de consulta calcula el `cost`/`timing` que devuelve sumando exclusivamente las filas de `phase_events` de esa petición — no hay una variable de costo calculada aparte en el router.
- **V. Costo único de catálogo separado del costo por consulta** — `phase_events.query_id` es `NULL` para las tres fases de catálogo (`extraccion`, `enriquecimiento`, `indexacion`) y obligatorio para las fases de consulta; el endpoint de costos y el comando de operador agregan estos dos conjuntos con dos consultas SQL disjuntas (`WHERE query_id IS NULL` vs `WHERE query_id = :id`), nunca con una sola suma.
- **VI. Enums cerrados, ningún valor inventado** — `config/attributes.yaml` se carga en un modelo Pydantic con campos restringidos a los enums declarados; el servicio de enriquecimiento valida la respuesta del modelo de visión contra ese esquema, reintenta una vez ante un valor fuera de enum, y en el segundo fallo deja el campo `null` y marca el producto para revisión — la validación ocurre en la frontera Pydantic, no confiando en la salida del modelo.
- **VII. Transparencia antes que adivinanza** — Una confianza de descomposición por debajo del umbral configurado retorna `status: needs_clarification` antes de ejecutar cualquier recuperación; cero candidatos sobre el umbral de similitud retorna `status: low_confidence_results`; una fila de `phase_events` con `cost_status = no_calculable` (precio ausente en `pricing.yaml`, distinto de `sin_costo` para fases que legítimamente no cuestan nada — ver data-model.md) propaga `calculable: false` al objeto `Cost` de esa consulta en vez de calcular con un valor por defecto — las tres son ramas explícitas del flujo de manejo de la petición, no un valor de respaldo silencioso.
- **VIII. Reproducibilidad** — `uv.lock` se commitea y el build de la imagen backend usa `uv sync --frozen --no-dev` (falla si está desactualizado); cada fila de `attributes`/`embeddings` guarda `model_version` (y `prompt_version` cuando aplica); cada fila de `phase_events` guarda `pricing_version` — un hash del contenido completo de `pricing.yaml` que `config.py` calcula en cada carga, nunca un valor que el operador declare a mano, así que editar precios sin "subir la versión" es estructuralmente imposible: el hash cambia solo con el contenido. `pricing_snapshots` guarda, por cada hash visto, la tabla de precios completa y su fecha; si un hash ya tiene snapshot, `config.py` verifica que el contenido recién leído coincida y falla de forma ruidosa si no — nunca continúa en silencio con un `pricing_version` desalineado de su contenido.
- **IX. Protección de datos caros** — `docker-compose.yml` monta `back/data` como volumen nombrado (no bind-mount efímero, no volumen anónimo); ningún comando documentado en este proyecto (CLI de operador, README, quickstart) incluye `docker compose down -v`.
- **X. Configuración y prompts como fuente única de verdad** — `sources.yaml`, `pricing.yaml`, `attributes.yaml` y `models.yaml` son el único lugar donde viven tiendas, precios, enums e identificadores de modelo, cargados una vez por `config.py` al arrancar; los prompts viven como archivos versionados bajo `app/prompts/`, cargados por ruta — ningún módulo de servicio construye un prompt como string literal en Python.
- **XI. Credenciales y privilegio mínimo** — La etapa final del Dockerfile de backend crea y cambia a un usuario sin privilegios antes del `CMD`; las credenciales de AWS entran solo vía `environment:` de docker-compose desde `.env` (en `.gitignore`), nunca `COPY`eadas a la imagen; `.env.example` documenta las claves sin valores.
- **Restricción técnica — Solo `uv`** — La etapa 1 del Dockerfile de backend ejecuta `uv sync --frozen --no-dev`; ningún script del proyecto invoca `pip install` ni crea un entorno con `venv`/`virtualenv`.
- **Restricción técnica — `.dockerignore` obligatorio** — `back/.dockerignore` excluye `.venv`, `data`, `__pycache__`, `.pytest_cache` y el HTML crudo de adquisición; `front/.dockerignore` excluye `node_modules` y `dist`.

**Resultado del gate**: PASA. Los 13 artículos (11 principios + 2 restricciones técnicas) tienen mecanismo concreto asignado en este plan; ninguno queda como violación declarada.

**Re-chequeo post Fase 1**: `data-model.md` y `contracts/` no introdujeron ningún mecanismo, tabla o endpoint que no estuviera ya cubierto por los mecanismos de arriba — en particular, el esquema de `phase_events` (columna `query_id` nullable, `latency_ms` siempre poblado, `pricing_version` por fila) y el contrato de `Cost.calculable` terminaron de concretar los artículos III, IV, V, VII y VIII sin abrir ninguna tensión nueva. El gate sigue en PASA.

## Project Structure

### Documentation (this feature)

```text
specs/001-busqueda-semantica-ropa/
├── plan.md              # Este archivo
├── research.md          # Fase 0 — decisiones de diseño y su justificación
├── data-model.md        # Fase 1 — esquema de datos, config y enums
├── quickstart.md        # Fase 1 — guía de validación end-to-end
├── contracts/
│   ├── api.md            # Contratos HTTP del backend
│   └── cli.md             # Contratos de los comandos de operador
└── tasks.md              # Fase 2 — generado por /speckit-tasks (no por este comando)
```

### Source Code (repository root)

```text
back/
├── pyproject.toml          # dependencias y metadatos
├── uv.lock                 # versionado, se commitea
├── .python-version         # versión fijada de Python
├── Dockerfile               # multi-etapa
├── .dockerignore
├── app/
│   ├── main.py               # arranque FastAPI, healthcheck, CORS de dev
│   ├── config.py             # carga de sources/pricing/attributes/models.yaml + env
│   ├── db.py                  # conexión y migraciones SQLite (SQL directo)
│   ├── schemas/               # modelos Pydantic de request/response (contracts/api.md)
│   ├── routers/                # endpoints HTTP: products, search, similar, refine, costs
│   ├── services/
│   │   ├── acquisition/         # Módulo 0: robots.txt, rate limit, cascada de extracción
│   │   ├── enrichment/           # Módulo 1: modelo de visión, validación de enum, caché por hash
│   │   ├── indexing/              # Módulo 2: dos vectores por producto, interfaz search()
│   │   ├── search/                 # Módulos 3-4: decompose, retrieve, rerank, refine
│   │   ├── bedrock/                 # adaptadores por familia de modelo (decisión de diseño #4)
│   │   └── metering/                 # Módulo 6: instrument(), fase `otros`, agregados de costo
│   ├── prompts/                # prompts versionados (Constitución X) — nunca inline
│   └── cli/                    # acquire, enrich, reindex, evaluate, costs (contracts/cli.md)
├── config/
│   ├── sources.yaml           # tiendas y categorías
│   ├── pricing.yaml            # tabla de precios con fecha de vigencia
│   ├── attributes.yaml          # enums cerrados del esquema de atributos
│   └── models.yaml               # identificadores de modelo por slot, pesos de fusión, umbrales
├── data/                      # sqlite + imágenes descargadas — volumen nombrado, no se versiona
└── tests/
    ├── contract/                # un test por endpoint de contracts/api.md
    ├── integration/               # flujos completos (US1-US6) contra un catálogo de prueba
    └── unit/                       # cascada de extracción, traducción de negaciones, adaptadores

front/
├── package.json
├── vite.config.js
├── Dockerfile                  # multi-etapa: build Node → nginx
├── .dockerignore
├── nginx.conf                   # sirve el build y proxy de /api al backend
└── src/
    ├── App.jsx                    # pantalla única
    ├── api/                        # cliente HTTP tipado hacia contracts/api.md
    ├── components/                  # grilla, tarjeta, panel de producto, chips, panel de costos/tiempos
    └── hooks/                        # estado de búsqueda, refinamientos acumulados, sesión de costos

docker-compose.yml               # servicios back + front, back/data como volumen nombrado
.env.example                     # claves de AWS documentadas sin valores
```

**Structure Decision**: Aplicación web de dos carpetas raíz independientes (`back/`, `front/`), cada una con su propio Dockerfile y sin dependencias compartidas — exactamente la estructura ya declarada en el documento fuente y en el "Mapa de carpetas" de `CLAUDE.md`. Se omite el directorio contenedor `copiloto/` del documento fuente porque este repositorio ya ocupa esa raíz. Los servicios internos del backend se agrupan por módulo funcional del spec (`acquisition`, `enrichment`, `indexing`, `search`, `metering`) más `bedrock/` como capa transversal de adaptadores, siguiendo la separación de responsabilidades que el spec exige (p. ej. FR-017: la capacidad de búsqueda por similitud construida a partir del catálogo enriquecido) y que la constitución exige mantener aislada de las llamadas a modelos concretos.

## Complexity Tracking

*Sin violaciones que justificar.* El Constitution Check no encontró ninguna tensión entre el diseño de este plan y los 11 principios o las 2 restricciones técnicas de la constitución — la tabla de Complejidad se deja vacía intencionalmente, no por omisión.

| Violation | Why Needed | Simpler Alternative Rejected Because |
|-----------|------------|---------------------------------------|
| *(ninguna)* | — | — |

## Decisiones de diseño explícitas

Estas seis decisiones vienen del documento fuente y de la petición explícita del usuario de dejarlas argumentadas por escrito, porque no son obvias y una implementación ingenua las hace mal. El detalle de cada una, con alternativas consideradas, está en [research.md](./research.md); aquí el resumen ejecutable:

1. **Dos vectores por producto, fusión ponderada por modo** — un vector de imagen y uno de descripción visual enriquecida, combinados con pesos declarados en `config/models.yaml` (no en código) que cambian según el modo (texto / similares / refinar). Ver data-model.md §Fusión de vectores.
2. **Cascada de extracción estrictamente ordenada** — JSON-LD → OpenGraph → LLM, sin saltarse niveles. Llamar al LLM primero gasta dinero en algo que el marcado estructurado resuelve gratis y de forma determinista; el orden se aplica como una cadena de responsabilidad donde cada nivel solo se invoca si el anterior deja campos incompletos.
3. **Refinamiento por mutación de atributos + reembedding, nunca aritmética vectorial** — la instrucción del comprador modifica el JSON de atributos del producto de origen (o se traduce a filtro duro), y ese JSON resultante se vuelve a convertir en descripción y se reembebe; no se suman ni restan vectores. La aritmética vectorial es frágil y rara vez produce el resultado esperado.
4. **Capa de adaptadores Bedrock que normaliza el uso** — cada familia de modelo reporta el consumo distinto (Claude en un campo de tokens, embeddings de otra forma, el rerank sin hablar de tokens); un adaptador por familia normaliza siempre a `(unidades_entrada, unidades_salida, tipo_de_unidad)` antes de que `metering` toque el dato. Esta pieza es la que hace posible el criterio de cuadre exacto del spec (SC-004).
5. **`phase_events` nombrada por fase, no por costo; fase `otros` residual** — cubre fases con costo y sin costo (la búsqueda vectorial local cuesta cero pero tarda); nombrarla por el costo llevaría a omitir esas fases locales. La fase `otros` se calcula al cerrar la petición como `reloj_de_pared_total − Σ(fases medidas)`, garantizando que los tramos siempre sumen el total (SC-005).
6. **Latencia medida con reloj monótono** — nunca con hora de pared, para que un ajuste de reloj del sistema no produzca duraciones negativas ni rompa el cuadre de la fase `otros`.

## Riesgos

| Riesgo | Impacto | Mitigación |
|---|---|---|
| Los sitios objetivo bloquean la adquisición (anti-bot, `robots.txt` restrictivo, o ambos) | No se alcanza el mínimo de 300 productos; el demo queda inválido | Configurar de entrada más de 3 tiendas candidatas (hasta 5) para tener margen si alguna se cae; el reporte de adquisición (FR-011) hace visible el déficit por tienda de inmediato, no al final del proyecto; nunca se evade el bloqueo (Constitución II), así que la única mitigación válida es diversificar fuentes, no forzar el acceso |
| La categoría elegida (camisas casuales de hombre) queda poco densa en las tiendas configuradas | Catálogo por debajo de 300, o por encima pero con poca variedad visual, lo que hace la búsqueda semántica menos sorprendente | Verificar densidad estimada de catálogo por tienda antes de la corrida completa (conteo rápido de URLs descubiertas vía sitemap/paginación antes de extraer); si una tienda aporta muy pocas, sustituirla en `sources.yaml` sin tocar código |
| La calidad del enriquecimiento visual es insuficiente (atributos poco discriminantes, descripciones genéricas) | Búsquedas metafóricas devuelven resultados mediocres; SC-001 no se cumple | El caché por hash de imagen (FR-015) permite iterar el prompt de enriquecimiento sin repetir el gasto; el conjunto de evaluación de 30-50 consultas (FR-034/FR-035) cuantifica la mejora entre versiones de prompt antes de dar por buena una iteración |
| La tabla de tarifas (`pricing.yaml`) queda desactualizada frente a los precios vigentes de Bedrock | El costo mostrado deja de ser confiable para que un cliente potencial modele su consumo | `pricing.yaml` guarda su fecha de consulta y esa fecha se muestra siempre junto a cualquier cifra de costo (FR-042); al guardarse unidades crudas (Constitución III) el histórico se puede recalcular por completo el día que se actualice la tabla, sin perder datos |
| Se pierde el catálogo por almacenamiento efímero (contenedor reconstruido sin volumen persistente) | Hay que repetir adquisición + enriquecimiento completos: vuelve a pagarse el costo único de catálogo y las horas de procesamiento | `back/data` como volumen nombrado obligatorio en `docker-compose.yml` (Constitución IX); `quickstart.md` incluye un paso explícito de verificación — destruir y recrear los contenedores y confirmar que el catálogo sigue ahí — antes de dar el demo por listo (criterio de aceptación 11 del documento fuente / SC-009 del spec) |
| Los límites de tasa o cuota de Bedrock frenan la adquisición/enriquecimiento en lote | Corridas de catálogo mucho más lentas de lo esperado, o llamadas fallidas que igual consumen presupuesto | El adaptador Bedrock (decisión #4) es el punto único donde añadir backoff/retry ante *throttling*; como toda llamada pasa por `metering.instrument()`, una llamada que falla tras consumir tokens igual queda registrada (Constitución IV), así que el costo nunca se pierde aunque la corrida se alargue |

## Orden de implementación sugerido

**Nota sobre el origen de este orden**: el documento fuente no trae un listado numerado de trece pasos de implementación — se revisó completo y solo contiene numeración de Módulos (0-6) y de Flujos (0-4), más una lista de 7 sub-pasos específica del Flujo 0 de adquisición. El orden siguiente es una síntesis de este plan a partir de las dependencias reales de datos entre módulos y de la arquitectura del documento fuente — no una transcripción. Está marcado en el resumen de decisiones nuevas para que se revise antes de pasar a `/speckit-tasks`. Cada bloque es del tamaño de una sesión de implementación secuencial.

1. **Scaffolding del backend** — `pyproject.toml`, `uv.lock` inicial, `.python-version`, estructura de `app/`, arranque mínimo de FastAPI con healthcheck. *Sin dependencias previas.*
2. **Config y esquema de datos** — `sources.yaml`/`pricing.yaml`/`attributes.yaml`/`models.yaml`, conexión SQLite y creación de las cinco tablas (data-model.md). *Depende de (1).*
3. **Capa de adaptadores Bedrock + `metering.instrument()`** — normalización de uso por familia de modelo (decisión de diseño #4), reloj monótono (decisión #6), escritura en `phase_events` con fases con y sin costo (decisión #5). *Depende de (2). Prerrequisito de todo módulo que llama a un modelo o ejecuta búsqueda vectorial — (4), (5), (7), (8), (9) —, para que cada uno se instrumente desde el primer commit, no después. El paso (6) no la necesita: redactar el conjunto de evaluación no invoca ningún modelo.*
4. **Módulo 0 — Adquisición** — `robots.txt`, limitador por dominio, descubrimiento de URLs, cascada de extracción (decisión #2), validación/descarte/dedup (incluye pHash), reporte final, CLI `acquire`. *Depende de (3).*
5. **Módulo 1 — Enriquecimiento** — llamada al modelo de visión, validación de enum, caché por hash de imagen, `model_version`/`prompt_version`, CLI `enrich`. *Depende de (4): necesita productos ya adquiridos.*
6. **Redacción del conjunto de evaluación** — las 30-50 consultas de referencia con sus resultados esperados (FR-034), escritas a mano inspeccionando el catálogo ya enriquecido. *Depende de (5): necesita atributos/descripciones ya generados para poder escribir consultas realistas y saber qué producto debería devolver cada una — pero deliberadamente NO depende de (7)/(8)/(9): se redacta antes de que exista búsqueda, para que las consultas no se sesguen hacia lo que el sistema ya sabe responder bien. Redactarlas mirando resultados reales convertiría el conjunto en una descripción del comportamiento actual, no en un instrumento de medición.*
7. **Módulo 2 — Indexación** — dos vectores por producto (decisión #1), guardado como BLOB, carga a numpy al arrancar, interfaz única `search()`. *Depende de (5): necesita atributos/descripción enriquecidos.*
8. **Módulo 3 — Búsqueda por texto** — descomposición, traducción de negaciones a filtro (Constitución I), embedding, recuperación + rerank, endpoint `POST /api/search` con `needs_clarification`/`low_confidence_results`. *Depende de (7).*
9. **Módulo 4 — Similares y refinamiento** — `POST /api/similar`, `POST /api/refine` con mutación de atributos + reembedding (decisión #3), acumulación de chips. *Depende de (8): reutiliza el mismo camino de embedding/búsqueda.*
10. **Módulo 5 — Observabilidad y evaluación** — `query_log` completo; CLI `evaluate` ejecuta el conjunto redactado en (6) contra el pipeline real y produce la métrica. *Depende de (6) [el conjunto ya redactado] y de (8) y (9) [pipeline de consulta completo generando datos reales].*
11. **Módulo 6 — Superficie de costos y tiempos** — `GET /api/costs/session`, CLI `costs`, extrapolación a 1.000, marcado "no calculable". *Depende de (3) para el código; depende de (4), (5) y (7)-(10) para tener datos reales con los que validarlo.*
12. **Frontend — pantalla única** — grilla de resultados, panel de producto, chips de refinamiento, línea de interpretación en streaming (FR-056). *Depende de (8) y (9): consume esos endpoints.*
13. **Frontend — panel de costos/tiempos** — cajón colapsable (FR-054), barra apilada, cascada de tiempos, colores consistentes entre vistas (FR-055). *Depende de (11) y (12).*
14. **Dockerización y persistencia** — Dockerfiles multi-etapa (backend con usuario sin privilegios; frontend Node→nginx), `docker-compose.yml` con volumen nombrado para `back/data`, `.dockerignore`, `.env.example`; verificación explícita de que destruir y recrear los contenedores conserva el catálogo (SC-009). *Depende de que (1)-(13) ya corran en modo desarrollo sin Docker — el NFR de "desarrollo local sin Docker" exige que ambos modos funcionen, así que Docker se valida al final, no como prerrequisito de lo demás.*

## Próxima fase

Fase 0 (`research.md`) y Fase 1 (`data-model.md`, `contracts/`, `quickstart.md`) generados a continuación. Este comando se detiene después de la Fase 1; `/speckit-tasks` es el siguiente paso.
