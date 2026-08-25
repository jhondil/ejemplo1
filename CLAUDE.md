# CLAUDE.md

## Comandos

### Backend
```
cd back
uv sync
uv run uvicorn app.main:app --reload
uv run pytest
```

### Frontend (desarrollo local)
```
cd front
npm ci
npm run dev
```

### Comandos de operador (dentro de back/)
```
uv run python -m app.cli.acquire
uv run python -m app.cli.enrich
uv run python -m app.cli.reindex
uv run python -m app.cli.evaluate
uv run python -m app.cli.costs
```
Vía Docker (mismo entorno que producción): anteponer `docker compose run --rm back` a cualquiera de los comandos anteriores.

### Construir y levantar contenedores
```
cp .env.example .env   # completar credenciales de AWS antes de continuar
docker compose build
docker compose up -d
```

## Convenciones

- `pyproject.toml` es la única fuente de verdad de dependencias del backend; `uv.lock` se commitea y nunca se edita a mano.
- `config/sources.yaml`, `config/pricing.yaml`, `config/attributes.yaml`, `config/models.yaml` son la fuente de verdad de tiendas, precios, enums e identificadores de modelo — no hardcodear esos valores en código.
- `search()` es la única puerta de entrada a la búsqueda vectorial; ningún otro módulo toca las matrices numpy directamente.
- `phase_events` es la fuente de verdad de costos y tiempos; `query_log.cost_micro_usd` debe cuadrar exactamente con la suma de sus `phase_events`.
- Identificadores de modelo (Bedrock) viven en config, nunca hardcodeados.
- Los prompts de los modelos viven en archivos bajo `back/app/prompts/`, nunca inline como strings en código Python. Cada prompt lleva versión, y esa versión es la que se escribe en `prompt_version` en la tabla `attributes`.

## Trampas del proyecto

- Dependencias del backend solo con `uv` (`uv sync`, `uv run`). Nunca `pip install` ni `venv`/`virtualenv` manual.
- `back/data` debe montarse como volumen nombrado. Perderlo obliga a repetir adquisición + enriquecimiento completos — el error más caro y más silencioso del proyecto: todo sigue funcionando hasta que alguien nota el catálogo vacío. Nunca correr `docker compose down -v` en este stack.
- El build de la imagen del backend usa `uv sync --frozen --no-dev`: si el lock está desactualizado el build falla, en vez de resolver versiones distintas en silencio.
- Ninguna cadena con negación puede llegar a la función de embedding. Un refinamiento tipo "sin estampado" se traduce a atributo o filtro duro antes de embeber, nunca se embebe tal cual.
- Respetar `robots.txt` siempre, sin excepción. Si un dominio bloquea con anti-bot, se abandona ese dominio y se registra — nunca se intenta evadir.
- Máximo 1 petición cada 2s por dominio, sin concurrencia dentro del mismo dominio. Nunca reintentar 4xx; 5xx reintenta máximo dos veces con backoff exponencial.
- Cascada de extracción obligatoria y en orden: JSON-LD → OpenGraph → LLM. Nunca saltar a LLM sin agotar los dos anteriores. El LLM nunca inventa un campo faltante: devuelve `null`.
- Los enums de atributos son cerrados. Un valor fuera de enum reintenta una vez; si vuelve a fallar queda `null` y el producto se marca para revisión — nunca se acepta un valor fuera del enum declarado.
- El enriquecimiento se cachea por hash de imagen. Nunca volver a llamar al modelo de visión si el hash ya está cacheado.
- Se guardan las unidades crudas de cada llamada a modelo, no solo el costo calculado, para poder recalcular el histórico si `pricing.yaml` cambia; se almacenan como enteros en micro-dólares y como enteros exactos reportados por la API, nunca estimadas por longitud de texto ni guardando solo el dólar.
- Costos únicos de catálogo y costos por consulta son buckets separados en base e interfaz, nunca sumados juntos. Una llamada que falla tras consumir tokens igual se registra con su costo, y un modelo sin precio en `pricing.yaml` nunca se reporta como cero ni se estima: se marca "no calculable".
- Las fases de costo y las fases de tiempo son listas distintas; no reutilizar una para la otra. La latencia se mide con reloj monótono, nunca con hora de pared. Una fase que falla igual registra su latencia.
- Las imágenes de producto nunca se hotlinkean: se descargan al indexar y el backend las sirve como estáticos propios.
- `.env` nunca se copia dentro de la imagen ni se commitea; las credenciales de AWS solo entran como variables de entorno en runtime vía `docker compose`.
- El backend corre en el contenedor como usuario sin privilegios, nunca como root.
- Por debajo de 300 productos el demo no es válido. Si una corrida de adquisición no llega a esa meta, termina con advertencia explícita — no falla en silencio ni continúa como si nada.

## Mapa de carpetas

```
back/                 backend FastAPI, gestionado con uv
back/app/             código de la aplicación: routers, services, cli, schemas, db, config
back/app/prompts/     prompts versionados de los modelos — nunca inline en el código
back/config/          yaml de configuración: sources, pricing, attributes
back/data/            sqlite + imágenes descargadas — volumen montado, no se versiona
back/tests/           tests pytest
front/                frontend React + Vite, una sola pantalla
front/src/            código de la SPA: App.jsx, api/, components/, hooks/
```

## Active Technologies

## Recent Changes
