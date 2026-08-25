# Spec-First — Copiloto de búsqueda semántica de ropa

**Demo funcional · Cari AI · v1.4**

Este documento es la especificación completa del demo. Está escrito para que un agente de codificación pueda implementarlo sin decisiones ambiguas. Todo enum, contrato de API y criterio de aceptación es normativo: si algo no está aquí, se pregunta antes de asumir.

---

## Sección 1 — Visión del producto

Un buscador de ropa que entiende descripciones en lenguaje natural — incluidas metáforas y referencias de ambiente — en lugar de palabras clave, y que permite refinar los resultados conversando sobre un producto concreto.

**Problema que resuelve:** el buscador de cualquier tienda online exige que el comprador ya sepa el nombre técnico de lo que quiere. Nadie busca «camisa de lino verde lima con estampado cítrico»; la gente piensa «algo fresco tipo caipiriña». Ese salto entre la intención y el vocabulario del catálogo es donde se pierden las ventas.

### Alcance de esta versión

Esto es un demo técnico destinado a validar la calidad de la búsqueda semántica y a mostrárselo a clientes potenciales. No es un producto en producción. Explícitamente fuera de alcance:

- Autenticación, cuentas o perfiles de usuario.
- Carrito, checkout o cualquier transacción.
- Extensión de navegador (queda para una fase posterior).
- Actualización automática de precio o stock.
- Soporte multi-categoría. Solo camisas casuales de hombre.

---

## Sección 2 — Usuarios y casos de uso

### Usuario A — Comprador (usuario final del demo)

Persona a la que se le muestra el demo. No tiene cuenta, no configura nada, llega y busca.

- Busca prendas escribiendo una descripción libre, incluso metafórica.
- Selecciona un producto y pide otros visualmente similares.
- Refina conversando: pide cambiar o quitar características del producto que está viendo.
- Abre el link del producto en la tienda original.

### Usuario B — Operador (nosotros)

Quien prepara y mantiene el catálogo del demo. Trabaja por línea de comandos, no necesita interfaz.

- Ejecuta la adquisición de productos desde una lista de tiendas y categorías.
- Ejecuta el enriquecimiento y la indexación sobre los productos adquiridos.
- Revisa el log de consultas para diagnosticar resultados malos.
- Corre el set de evaluación y compara la métrica entre versiones de prompt o modelo.

---

## Sección 3 — Funcionalidades

### Módulo 0 — Adquisición de catálogo

**Este es el paso 1 del proyecto y lo ejecuta la IA. No es carga manual ni un dataset descargado: el sistema sale a la web, encuentra productos reales y los normaliza a un esquema canónico.**

#### Qué hace

- El operador entrega un archivo de configuración con 3 a 5 tiendas y la URL de la categoría objetivo en cada una.
- El sistema descubre las URLs de producto individuales, vía `sitemap.xml` cuando existe, o recorriendo la paginación de la categoría.
- Para cada URL de producto el sistema descarga el HTML y extrae los campos en cascada de tres niveles.
- El sistema descarga la imagen principal y la guarda localmente.
- El sistema valida, deduplica y escribe cada producto en SQLite.
- El sistema reporta al final: intentados, extraídos, descartados y el motivo de cada descarte.

#### Cascada de extracción — en este orden, sin saltarse niveles

1. **JSON-LD.** Buscar en el HTML un bloque `schema.org/Product`. Si trae nombre, precio, imagen y disponibilidad, se usa directo. Es gratis, determinista y es la fuente preferida.
2. **Meta tags OpenGraph.** Si no hay JSON-LD, intentar `og:title`, `og:image`, `product:price:amount`.
3. **Extracción por LLM.** Solo si los dos anteriores fallan o quedan incompletos. Se limpia el HTML (se eliminan `script`, `style`, `nav`, `footer`), se recorta a un máximo razonable de tokens y se le pide al LLM el JSON canónico. Si el LLM no logra un campo obligatorio, devuelve `null`; nunca inventa.

#### Reglas de extracción — obligatorias

- Respetar `robots.txt` de cada dominio antes de solicitar cualquier URL.
- Máximo 1 petición cada 2 segundos por dominio. Sin concurrencia dentro de un mismo dominio.
- `User-Agent` identificable con un correo de contacto.
- No reintentar respuestas 4xx. Reintentar 5xx máximo dos veces con backoff exponencial.
- Si un dominio responde con bloqueo anti-bot, se abandona ese dominio y se registra. **No se intenta evadir.**
- Guardar el HTML crudo en disco durante la corrida, para poder reprocesar sin volver a pedirlo.

#### Validación y descarte

Un producto se descarta si le falta cualquiera de estos: título, precio numérico mayor que cero, moneda, imagen descargable de al menos 400 px en su lado menor, o URL de origen. Se deduplica por la pareja `(retailer, sku)` y adicionalmente por hash perceptual de la imagen, para eliminar el mismo producto listado dos veces.

#### Meta de volumen

**Mínimo aceptable 300 productos. Objetivo 500 a 800. Todos de la misma categoría.** Por debajo de 300 el demo no funciona: cada búsqueda devolvería una fracción demasiado grande del catálogo y ningún resultado se sentiría sorprendente.

### Módulo 1 — Enriquecimiento

- El sistema envía cada imagen de producto a un modelo de visión y obtiene un JSON de atributos con enums cerrados, más una descripción visual de 30 a 60 palabras en español.
- El sistema valida que todo valor devuelto pertenezca al enum declarado. Un valor fuera de enum reintenta una vez; si vuelve a fallar, el campo queda `null` y el producto se marca para revisión.
- El sistema cachea el resultado por hash de la imagen, de modo que reprocesar el catálogo no vuelve a llamar al modelo.
- El sistema registra en cada fila la versión del modelo y del prompt usados.

### Módulo 2 — Indexación

- El sistema genera dos vectores por producto: uno de la imagen y otro de la descripción visual enriquecida.
- El sistema guarda ambos vectores en SQLite como BLOB, junto con su dimensión y versión de modelo.
- Al arrancar, el backend carga todos los vectores a memoria como matrices numpy y mantiene el mapeo índice a `product_id`.
- La búsqueda se expone tras una interfaz única `search(vector, filtros, k)`, para poder cambiar la implementación sin tocar el resto del código.

### Módulo 3 — Búsqueda por texto

- El usuario escribe una descripción libre en español.
- El sistema descompone la consulta en filtros duros más una descripción visual literal, y clasifica si la consulta es metafórica o literal.
- El sistema embebe la descripción literal y recupera 100 candidatos aplicando los filtros duros como prefiltro.
- El sistema reordena los 100 candidatos contra la consulta original del usuario y devuelve los 20 mejores.
- El sistema muestra al usuario, en una línea, cómo interpretó su consulta.
- Si la confianza de la descomposición es menor a 0.5, el sistema no adivina: pregunta para desambiguar.
- Si ningún candidato supera el umbral mínimo de similitud, el sistema lo dice explícitamente en lugar de mostrar resultados irrelevantes.

### Módulo 4 — Similares y refinamiento

- El usuario selecciona un producto y el sistema devuelve los visualmente más parecidos, usando el vector de imagen y excluyendo el producto de origen.
- El usuario escribe en lenguaje natural qué quiere cambiar respecto al producto que está viendo.
- El sistema traduce esa instrucción a una modificación del JSON de atributos o a un filtro duro, y **nunca embebe una negación**.
- El sistema acumula los refinamientos y los muestra como chips removibles individualmente.
- El usuario puede soltar el producto de origen y seguir buscando solo con los atributos acumulados.
- Cada tarjeta de resultado muestra el link a la tienda original de forma permanente, no detrás de un clic adicional.

### Módulo 5 — Observabilidad y evaluación

- El sistema registra cada consulta: texto original, JSON descompuesto, IDs recuperados, IDs tras reordenar, latencia por etapa y modelos usados.
- El sistema expone un script de evaluación que corre un set fijo de 30 a 50 consultas con resultados esperados y reporta una métrica de acierto.
- El sistema permite reejecutar la evaluación tras cambiar un prompt o un modelo y comparar contra la corrida anterior.

### Módulo 6 — Medición de costos y tiempos

**Toda llamada a un modelo se contabiliza. El objetivo no es solo curiosidad técnica: el costo por consulta es el número que un cliente necesita para modelar su propio consumo.**

#### Qué hace

- El sistema captura, en cada llamada a Bedrock, las unidades consumidas: tokens de entrada, tokens de salida, imágenes procesadas o documentos reordenados según el modelo.
- El sistema calcula el costo en USD aplicando una tabla de precios cargada desde configuración, nunca hardcodeada.
- El sistema guarda una fila por llamada a modelo en `phase_events`, enlazada a la consulta que la originó.
- El sistema devuelve, en cada respuesta de la API, el costo desglosado por modelo y el total de esa operación.
- El frontend muestra un panel con el costo de la última consulta, el desglose por modelo y el acumulado de la sesión.
- El frontend muestra la extrapolación a 1.000 consultas, porque el valor unitario en fracciones de centavo no comunica nada por sí solo.
- El frontend muestra, por cada fase, las unidades de entrada y de salida por separado: tokens de entrada, tokens de salida, o documentos según corresponda al modelo.
- El frontend muestra una barra proporcional apilada con el reparto del costo entre fases, con su leyenda de porcentajes.
- El frontend muestra en la sesión los acumulados de tokens de entrada, tokens de salida y documentos, además del costo.
- El frontend muestra el costo de catálogo desglosado por sus tres fases, con tokens y costo de cada una.
- El frontend muestra el costo unitario por producto indexado, que es el número que permite extrapolar a catálogos mayores.
- El frontend muestra la fecha de la tabla de precios vigente, para que ningún número se lea como actual cuando no lo es.
- El sistema mide la latencia de cada fase por separado y su desplazamiento desde el inicio de la petición.
- El sistema calcula la fase `otros` como la diferencia entre el reloj de pared de la petición y la suma de las fases medidas, de modo que los tramos siempre sumen el total.
- El frontend muestra una cascada donde cada fase es una barra posicionada por su desplazamiento y dimensionada por su duración.
- El frontend muestra el total de la petición contra el presupuesto de latencia definido en requisitos no funcionales, con el porcentaje consumido.
- El frontend muestra p50 y p95 de latencia de la sesión.
- El sistema mantiene los costos únicos de catálogo (adquisición + enriquecimiento + indexación) en un contador separado que nunca se suma al acumulado por consulta.
- El operador puede consultar el costo total acumulado histórico y el costo promedio por consulta desde la línea de comandos.

#### Reglas — obligatorias

- Se guardan las unidades crudas además del costo calculado. Si la tabla de precios cambia o estaba mal, se recalcula el histórico desde las unidades. Guardar solo el dólar hace ese dato irrecuperable.
- La tabla de precios vive en `pricing.yaml`, con la fecha en que se consultó la página de precios de Bedrock. Cada fila de `phase_events` guarda la `pricing_version` usada.
- Los costos únicos de catálogo y los costos por consulta son buckets separados en la interfaz y en la base. Mezclarlos distorsiona por completo el número por consulta.
- Si una llamada a modelo falla tras consumir tokens, igual se registra el costo. Los errores cuestan.
- El panel muestra USD como moneda principal. La conversión a COP es opcional, con tasa configurable y fecha visible.
- Las fases de tiempo no son el mismo conjunto que las fases de costo. Reutilizar una sola lista para ambos hace que los tramos nunca cuadren contra el reloj de pared.
- La latencia se mide con reloj monótono, no con hora de pared, para que un ajuste de reloj no produzca duraciones negativas.
- Una fase que falla registra igual su latencia. Los timeouts son los tramos más informativos del registro.

#### Panel de costos — requisitos de interfaz

El panel es un cajón colapsable accesible desde cualquier estado de la interfaz. Se actualiza automáticamente tras cada consulta. Contiene, en este orden:

1. Costo total de la última consulta en cifra grande, con la extrapolación a 1.000 consultas al lado.
2. Barra apilada horizontal con la proporción de costo por fase y leyenda con porcentajes.
3. Tabla por fase con cinco columnas: fase, modelo, unidades de entrada, unidades de salida, costo. Las unidades llevan su sufijo, `tok` o `doc`, porque no todas las fases se miden igual. Un guion cuando la fase no tiene salida.
4. Fila de sesión con número de consultas, acumulado de tokens de entrada, de salida, de documentos, y costo total.
5. Bloque de catálogo visualmente separado, con fondo distinto, desglosado por sus tres fases y con el costo unitario por producto indexado.
6. Fecha de la tabla de precios vigente, visible en el encabezado del panel.
7. Vista de tiempos con la cascada: una fila por fase, con ejecutor, barra posicionada y duración en milisegundos.
8. Total de la petición contra el presupuesto de latencia, con porcentaje consumido.
9. Fila de sesión con p50 y p95 de latencia.

Todas las cifras numéricas se presentan en fuente monoespaciada y alineadas a la derecha, para que las magnitudes se comparen de un vistazo. Los miles llevan separador según convención local.

#### Colores consistentes entre vistas

Cada fase usa el mismo color en la vista de costos y en la de tiempos. Es lo que permite leer de un vistazo que la fase que domina el gasto no es la que domina la latencia.

#### Por qué se muestran unidades y costo juntos

Las unidades y el costo no correlacionan: modelos distintos tienen precios por unidad muy diferentes. En una consulta típica la descomposición consume la mayoría de los tokens pero una fracción menor del gasto, mientras el rerank hace lo contrario. Mostrar solo tokens lleva a optimizar la fase equivocada. Mostrar solo dólares oculta de dónde viene el consumo. El panel debe mostrar ambos, lado a lado, siempre.

Lo mismo aplica al tiempo, y con un orden distinto: en una consulta típica el rerank domina el costo mientras la descomposición domina la latencia. Son tres rankings diferentes sobre las mismas fases. Por eso las tres dimensiones — unidades, costo y tiempo — deben ser visibles simultáneamente.

#### Precisión

Los costos se almacenan como enteros en micro-dólares para evitar errores de punto flotante al acumular miles de fracciones. La conversión a decimal ocurre solo al presentar.

Las unidades se almacenan como enteros exactos tal como las reporta la API del modelo. Nunca se estiman ni se calculan a partir de la longitud del texto.

---

## Sección 4 — Flujos de usuario

### Flujo 0 — Adquisición de catálogo (operador)

1. El operador edita `sources.yaml` con las tiendas y URLs de categoría.
2. Ejecuta el comando de adquisición.
3. El sistema lee `robots.txt` de cada dominio y descarta los que no permiten el acceso.
4. Descubre las URLs de producto y las guarda en cola.
5. Recorre la cola respetando el rate limit y aplica la cascada de extracción.
6. Descarga imágenes, valida, deduplica y escribe en SQLite.
7. Imprime el reporte final con conteos y motivos de descarte.

> **Error — un dominio bloquea:** se registra, se salta ese dominio completo y se continúa con los demás. La corrida no falla.
>
> **Error — no se alcanzan 300 productos:** el sistema termina con advertencia explícita indicando cuántos faltan y de qué dominios se obtuvo menos de lo esperado.

### Flujo 1 — Búsqueda por texto (comprador)

1. El usuario escribe «camisa que parezca una caipiriña» y presiona enviar.
2. El frontend llama a `POST /api/search`.
3. El backend descompone, embebe, recupera 100, reordena y devuelve 20.
4. El frontend muestra la línea de interpretación y la grilla de resultados.

> **Error — confianza baja:** el backend responde con `needs_clarification` y una pregunta concreta. El frontend la muestra en lugar de la grilla.
>
> **Error — sin resultados sobre el umbral:** el backend responde con `low_confidence_results` y el frontend antepone un aviso a la grilla.

### Flujo 2 — Similares desde un producto

1. El usuario hace clic en una tarjeta de resultado.
2. El frontend abre el panel de producto en la misma pantalla, sin navegar ni abrir pestaña.
3. El frontend llama a `POST /api/similar` con el `product_id`.
4. La grilla se reemplaza en el sitio con los similares. El producto de origen aparece como chip.

### Flujo 3 — Refinamiento conversacional

1. Con un producto de origen activo, el usuario escribe «igual pero manga larga y sin estampado».
2. El frontend llama a `POST /api/refine` con `product_id`, los refinamientos ya acumulados y la instrucción nueva.
3. El backend carga los atributos del origen, aplica la instrucción sobre el JSON, decide qué es cambio de atributo y qué es filtro duro.
4. Reembebe la descripción resultante, busca, reordena y devuelve.
5. El frontend actualiza la grilla en el sitio y añade los chips nuevos.

> **Error — instrucción no interpretable:** el backend devuelve la lista de atributos que sí puede modificar y el frontend la muestra como sugerencia.
>
> **Regla de acumulación:** cada refinamiento se apila sobre los anteriores. Quitar un chip recalcula desde el estado restante. Nunca se reinicia solo.

### Flujo 4 — Consultar costos (comprador u operador)

1. Tras cualquier consulta, el panel de costos se actualiza automáticamente con el valor de esa operación.
2. El usuario abre el panel y ve el desglose por modelo de la última consulta.
3. El usuario ve el acumulado de la sesión y el número de consultas que lo componen.
4. El usuario ve, en un bloque separado y visualmente distinto, el costo único de indexación del catálogo.

> **Error — falta el precio de un modelo en `pricing.yaml`:** el sistema registra las unidades, marca el costo como no calculable y lo muestra en la interfaz como pendiente. Nunca reporta cero ni estima.

---

## Sección 5 — Arquitectura

### Stack

| | |
|---|---|
| **Frontend** | React 18 + Vite. Una sola pantalla. Sin router, sin librería de estado global. Incluye un panel de costos colapsable, visible desde cualquier estado de la interfaz. |
| **Backend** | Python 3.12 + FastAPI + Uvicorn. Pydantic para validar todo request y response. Gestión de dependencias y entorno virtual con uv. |
| **Base de datos** | SQLite. Un solo archivo. Sin ORM; SQL directo. |
| **Búsqueda vectorial** | numpy en memoria. Producto punto sobre vectores normalizados. Detrás de la interfaz `search()`. |
| **Imágenes** | Descargadas al indexar y servidas por el backend como estáticos. Nunca hotlink. |
| **Empaquetado** | Dos contenedores independientes, uno por carpeta, orquestados con docker compose. |
| **Hosting** | Local en desarrollo. Los mismos contenedores sirven para mostrarlo remoto. |

### Modelos — cinco slots distintos

| Slot | Cuándo corre | Modelo | Criterio |
|---|---|---|---|
| Extracción HTML | Offline, nivel 3 | Claude Haiku (Bedrock) | Barato, tarea mecánica |
| Enriquecimiento | Offline, 1× por SKU | Claude Sonnet (Bedrock) | Calidad; volumen mínimo |
| Descomposición | Runtime, cada consulta | Claude Haiku (Bedrock) | Latencia bajo 500 ms |
| Embedding | Offline y runtime | Nova 2 Multimodal Embeddings | 1024 dims, us-east-1 |
| Rerank | Runtime, cada consulta | Cohere Rerank 3.5 (Bedrock) | Cross-encoder |

Los identificadores de modelo viven en config, nunca hardcodeados. Las tablas de atributos y embeddings guardan `model_version` para saber qué filas quedan obsoletas al cambiar de modelo.

### Estructura de carpetas

Dos carpetas raíz independientes, cada una con su propio Dockerfile. No comparten dependencias ni build.

```
copiloto/
  back/
    pyproject.toml          dependencias y metadatos
    uv.lock                 versionado, se commitea
    .python-version         version fijada de Python
    Dockerfile
    .dockerignore
    app/
      main.py               arranque FastAPI
      config.py             carga de yaml y variables de entorno
      db.py                 conexion y migraciones SQLite
      schemas/              modelos Pydantic de request y response
      routers/              endpoints HTTP
      services/
        acquisition/        modulo 0: descubrimiento y extraccion
        enrichment/         modulo 1: VLM y atributos
        indexing/           modulo 2: embeddings y matrices
        search/             modulos 3 y 4: consulta y refinamiento
        bedrock/            adaptadores por familia de modelo
        metering/           modulo 6: costos y tiempos
      cli/                  comandos de operador
    config/
      sources.yaml          tiendas y categorias
      pricing.yaml          tabla de precios con fecha
      attributes.yaml       enums del esquema de atributos
    data/                   sqlite e imagenes, montado como volumen
    tests/
  front/
    package.json
    vite.config.js
    Dockerfile
    .dockerignore
    nginx.conf              sirve el build y proxy a /api
    src/
      App.jsx
      api/                  cliente HTTP tipado
      components/
      hooks/
  docker-compose.yml
  .env.example
```

### Entorno Python — uv

- Las dependencias se declaran en `pyproject.toml`. No se usa `requirements.txt` ni `pip` directamente.
- El entorno virtual lo crea y gestiona uv en `back/.venv` mediante `uv sync`. No se crea a mano con `venv` ni `virtualenv`.
- `uv.lock` se commitea al repositorio. Es lo que garantiza que la corrida de hoy y la de dentro de tres meses instalen exactamente lo mismo.
- La versión de Python se fija en `.python-version` y se declara en `requires-python` dentro de `pyproject.toml`.
- Los comandos se ejecutan con `uv run`, sin activar el entorno manualmente. Por ejemplo `uv run uvicorn app.main:app --reload`.
- Las herramientas de desarrollo, pruebas y linting van en el grupo `dev` de dependencias, para poder excluirlas de la imagen de producción.
- Los comandos de operador se exponen como módulos ejecutables bajo `app/cli` y se invocan con `uv run python -m app.cli.<nombre>`.

### Dockerización

Un Dockerfile por carpeta, ambos multi-etapa. Ninguna imagen contiene credenciales.

**Backend:**

- Etapa 1: imagen con uv, se copia `pyproject.toml` y `uv.lock`, se ejecuta `uv sync --frozen --no-dev` para construir el entorno. La bandera `--frozen` hace que el build falle si el lock está desactualizado, en lugar de resolver versiones distintas en silencio.
- Etapa 2: imagen slim de Python, se copia únicamente el entorno construido y el código de `app`. Sin uv, sin compiladores, sin caché de build.
- Se ejecuta como usuario sin privilegios, no como root.
- Expone el puerto 8000 y define un healthcheck contra un endpoint de salud.

**Frontend:**

- Etapa 1: imagen de Node, `npm ci` y build de Vite.
- Etapa 2: nginx sirviendo los estáticos del build, con proxy de `/api` hacia el contenedor del backend.
- La URL del backend se inyecta en build time como variable de Vite, no se hardcodea.

**docker-compose:**

- Dos servicios, `back` y `front`. El front depende del back.
- Las credenciales de AWS y la región se pasan como variables de entorno desde `.env`, nunca dentro de la imagen. `.env` está en gitignore; `.env.example` documenta las claves esperadas sin valores.
- Los comandos de operador se ejecutan dentro del contenedor con `docker compose run --rm back uv run python -m app.cli.<nombre>`, para que el entorno sea idéntico al de la aplicación.

### Persistencia — el punto que no se puede equivocar

**La carpeta `back/data` se monta como volumen nombrado. Contiene la base SQLite y las imágenes descargadas.**

Si ese volumen no está montado, cada reconstrucción del contenedor borra el catálogo enriquecido. Recuperarlo significa volver a ejecutar adquisición y enriquecimiento, es decir volver a pagar el costo único de catálogo completo y esperar las horas de procesamiento. Es el error más caro que se puede cometer en este proyecto y es silencioso: todo parece funcionar hasta que alguien nota que el catálogo está vacío.

### .dockerignore — obligatorio en ambas carpetas

- En `back`: excluir `.venv`, `data`, `__pycache__`, `.pytest_cache` y los HTML crudos guardados durante la adquisición.
- En `front`: excluir `node_modules` y `dist`.

Sin esto el contexto de build incluye cientos de megabytes de imágenes de producto y del entorno virtual, y cada `docker build` tarda minutos en lugar de segundos.

### Desarrollo local sin Docker

Ambos modos deben funcionar. En desarrollo se corre el backend con `uv run uvicorn --reload` y el front con `npm run dev`, y Vite hace proxy de `/api` hacia el puerto 8000. La configuración de CORS del backend debe permitir el origen del servidor de desarrollo de Vite.

### Esquema de base de datos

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

El campo `kind` en `embeddings` toma los valores `image` o `text`. Hay dos filas por producto.

En `phase_events`, `phase` toma los valores `extraccion`, `enriquecimiento`, `indexacion`, `descomposicion`, `embedding`, `busqueda_vectorial`, `rerank` u `otros`. Las tres primeras son costo único de catálogo; las demás son por consulta. `query_id` es null para las de catálogo. `unit_kind` indica si las unidades son tokens, imágenes o documentos.

**La tabla se llama `phase_events` y no `cost_events` porque no toda fase tiene costo.** La búsqueda vectorial corre en local: cuesta cero pero tarda. La fase `otros` agrega red y serialización, que no pertenecen a ninguna fase concreta. Ambas llevan `cost_micro_usd` en cero o null, y `latency_ms` siempre poblado.

El campo `seq` da el orden de ejecución y `started_at_offset_ms` el desplazamiento desde el inicio de la petición, que es lo que permite dibujar la cascada sin recalcular nada en el frontend.

### Esquema de atributos — enums cerrados, normativos

Un enum abierto hace que el modelo invente valores y rompe los filtros. Estos son los únicos valores válidos.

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

### Contratos de API

```
GET  /api/products?limit=60&offset=0
     -> { items: [ProductCard], total: int }

POST /api/search
     { query: string }
     -> { interpretation: string, is_metaphor: bool,
          confidence: float, status: 'ok' | 'needs_clarification'
                  | 'low_confidence_results',
          clarification: string | null,
          items: [ProductCard] }

POST /api/similar
     { product_id: int, limit: int }
     -> { items: [ProductCard] }

POST /api/refine
     { product_id: int | null,
       refinements: [Refinement],
       instruction: string }
     -> { interpretation: string,
          refinements: [Refinement],
          items: [ProductCard] }

GET  /api/costs/session
     -> { queries: int, total_usd: float,
          avg_per_query_usd: float,
          per_1000_usd: float,
          tokens_in: int, tokens_out: int, docs: int,
          catalog: { one_time_usd, products,
                     usd_per_product,
                     phases: [ { phase, tokens_in,
                                 tokens_out, usd } ] },
          latency_p50_ms: int, latency_p95_ms: int,
          pricing_version: string,
          pricing_date: string }

Timing       { total_ms, budget_ms, pct_of_budget,
               phases: [ { phase, executor, seq,
                           offset_ms, duration_ms } ] }

Cost         { total_usd, per_1000_usd, calculable: bool,
               pricing_date: string,
               breakdown: [ { phase, model_id, units_in,
                              units_out, unit_kind,
                              usd, pct_of_total } ] }

ProductCard  { id, title, price, currency, image_url,
               source_url, retailer, score }
Refinement   { label, field, value, kind: 'attribute'|'filter' }
```

Las respuestas de `/api/search`, `/api/similar` y `/api/refine` incluyen todas un campo `cost` y un campo `timing` con esas formas.

### Fusión de vectores

La búsqueda combina ambos vectores con pesos según el modo. Los pesos van en config para poder tunearlos sin tocar código.

```
modo texto      0.7 * texto  +  0.3 * imagen
modo similares  0.3 * texto  +  0.7 * imagen
modo refinar    0.7 * texto  +  0.3 * imagen
```

---

## Sección 6 — Requisitos no funcionales

### Rendimiento

- Respuesta completa de búsqueda por debajo de 2 segundos en el percentil 95.
- Descomposición de intención por debajo de 500 ms.
- Búsqueda vectorial en memoria por debajo de 10 ms.
- La línea de interpretación se transmite en streaming para que la percepción sea inmediata.

### Escala

- Diseñado para 300 a 1.000 productos. No se optimiza más allá.
- Un usuario concurrente. Es un demo, no soporta carga.
- La interfaz `search()` permite migrar a S3 Vectors u OpenSearch sin refactorizar, cuando el catálogo supere unas decenas de miles de productos.

### Idioma

- Toda la interfaz en español.
- Las descripciones enriquecidas se generan en español, no traducidas del inglés.
- Los enums se almacenan en español con guion bajo, como están declarados arriba.

### Legalidad y ética de la adquisición

- Se respeta `robots.txt` sin excepción.
- No se evaden mecanismos anti-bot de ningún tipo.
- Se conserva y se muestra siempre la atribución al retailer de origen, con link a la ficha original.
- No se almacenan datos personales de ningún tipo.
- Las imágenes se usan únicamente para el demo interno y la búsqueda; no se redistribuyen ni se publican.

### Costos y su medición

- Enriquecimiento de 500 productos: unos pocos dólares, una sola vez.
- Embeddings de 1.000 vectores: costo despreciable.
- Runtime por consulta: fracciones de centavo. El caché de enriquecimiento evita repetir el gasto al iterar prompts.
- Ninguna llamada a modelo ocurre sin quedar registrada en `phase_events`. La cobertura debe ser total, no muestral.
- El costo mostrado en la interfaz y el registrado en la base provienen del mismo cálculo. No hay dos fuentes de verdad.
- Los precios de la tabla se toman de la página de precios vigente de Bedrock al momento de escribirla, no de memoria ni de documentación antigua. La fecha de consulta queda en el archivo.
- El overhead de la contabilidad de costos y tiempos debe ser inferior a 5 ms por consulta.
- La suma de las latencias de todas las fases, incluida `otros`, debe igualar el reloj de pared de la petición con un margen menor a 5 ms.

### Criterios de aceptación del demo

El demo se considera terminado cuando, con al menos 300 productos indexados:

1. Tres consultas metafóricas distintas devuelven resultados que una persona califica como acertados.
2. La cadena completa buscar → abrir producto → ver similares → refinar dos veces → abrir el link funciona sin recargar la página ni abrir pestañas.
3. El set de evaluación corre y produce una métrica reproducible.
4. El log de consultas permite reconstruir por qué salió cada resultado.
5. El panel de costos muestra el desglose por modelo de la última consulta, el acumulado de la sesión y el costo único de catálogo en bloques separados.
6. La suma de `phase_events` de una consulta coincide exactamente con el `cost_micro_usd` de esa fila en `query_log`.
7. El panel muestra tokens de entrada y de salida por separado en cada fase, y una barra proporcional del reparto del costo.
8. El costo unitario por producto indexado es visible y permite extrapolar a un catálogo de otro tamaño sin recalcular a mano.
9. La vista de tiempos muestra la cascada con una barra por fase, y la suma de los tramos coincide con el total de la petición.
10. `docker compose up` levanta ambos servicios y el demo funciona completo desde el navegador, sin pasos manuales adicionales.
11. Destruir y recrear los contenedores conserva el catálogo indexado, verificando que el volumen de datos persiste.
