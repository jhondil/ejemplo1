<!--
Sync Impact Report
Version change: [TEMPLATE] → 1.0.0 (initial ratification)

Principles defined (11):
  I.    Sin negaciones embebidas
  II.   Adquisición respetuosa, nunca evasiva
  III.  Unidades crudas, nunca solo el costo calculado
  IV.   Instrumentación total y fuente única de verdad
  V.    Costo único de catálogo separado del costo por consulta
  VI.   Enums cerrados, ningún valor inventado
  VII.  Transparencia antes que adivinanza
  VIII. Reproducibilidad
  IX.   Protección de datos caros
  X.    Configuración y prompts como fuente única de verdad
  XI.   Credenciales y privilegio mínimo

Added sections:
  - Restricciones Técnicas (reglas de stack no negociables pero atadas a la
    implementación actual — uv, .dockerignore — separadas de Core Principles
    porque no sobreviven a un cambio de stack)
  - Governance (prevalencia, enmiendas versionadas, verificación en
    /speckit.plan y /speckit.analyze, justificación escrita de violaciones)

Removed sections: ninguna (ratificación inicial, el documento previo era el
  scaffold sin rellenar)

Templates reviewed for alignment:
  ✅ .specify/templates/plan-template.md — su sección "Constitution Check" es
     genérica (no cita principios por nombre), no requiere cambio
  ✅ .specify/templates/spec-template.md — no referencia principios por nombre
  ✅ .specify/templates/tasks-template.md — no referencia principios por nombre
  ✅ .specify/templates/checklist-template.md — no referencia principios por nombre
  (Este comando no modifica plantillas; ver Scope Guard de /speckit-constitution.)

Follow-up TODOs: ninguno — todos los placeholders quedaron resueltos.
-->

# Copiloto de Ropa Constitution

## Core Principles

### I. Sin negaciones embebidas

Ninguna cadena de texto que contenga una negación llega a la función de
embedding. Toda instrucción de exclusión — "sin estampado", "que no sea de
rayas" — se traduce a un atributo o a un filtro duro antes de embeber; la
negación nunca se embebe tal cual.

Los modelos de embedding no tienen operador de negación: el vector de "camisa
sin estampado" queda cerca del de "camisa con estampado", no lejos. Embeber la
negación produce el resultado opuesto al que pidió el usuario.

### II. Adquisición respetuosa, nunca evasiva

Se respeta `robots.txt` de cada dominio sin excepción, antes de solicitar
cualquier URL. El rate limit es de máximo 1 petición cada 2 segundos por
dominio, sin concurrencia dentro del mismo dominio. Ninguna respuesta 4xx se
reintenta; una 5xx reintenta como máximo dos veces con backoff exponencial. Si
un dominio bloquea con un mecanismo anti-bot, ese dominio se abandona por
completo y se registra — nunca se intenta evadirlo. Toda solicitud se
identifica con un `User-Agent` que incluye un correo de contacto, y la
atribución al retailer de origen se conserva y se muestra siempre, con link a
la ficha original.

### III. Unidades crudas, nunca solo el costo calculado

Toda llamada a un modelo guarda las unidades crudas que reporta la API —
tokens de entrada, tokens de salida, imágenes procesadas, documentos
reordenados — como enteros exactos, además del costo calculado en
micro-dólares. Las unidades nunca se estiman por longitud de texto.

Guardar solo el dólar hace ese dato irrecuperable: si la tabla de precios
cambia o estaba mal calculada, el histórico se recalcula desde las unidades
crudas. Sin ellas, ese recálculo es imposible.

### IV. Instrumentación total y fuente única de verdad

Toda llamada a un modelo queda registrada en `phase_events`, sin excepción y
sin muestreo — incluidas las llamadas que fallan tras consumir tokens y las
fases que no generan costo pero sí consumen tiempo. La latencia
se mide con reloj monótono, nunca con hora de pared. `phase_events` es la
única fuente de verdad de costos y tiempos: el costo mostrado en la interfaz y
el `cost_micro_usd` de `query_log` provienen exactamente de la suma de sus
`phase_events` correspondientes — nunca hay un segundo cálculo divergente.

Los errores cuestan, y los timeouts son los tramos más informativos del
registro; omitirlos porque la llamada falló esconde justo el dato que
explicaría un resultado caro o lento.

### V. Costo único de catálogo separado del costo por consulta

Los costos de adquisición, enriquecimiento e indexación son un bucket
separado del costo por consulta en tiempo de ejecución, tanto en base de
datos como en la interfaz. Nunca se suman entre sí ni se mezclan en un mismo
acumulado.

Mezclarlos distorsiona por completo el número por consulta, que es
precisamente el número que un cliente necesita para modelar su propio
consumo.

### VI. Enums cerrados, ningún valor inventado

Todo atributo de producto pertenece a un enum cerrado declarado en
configuración. Un modelo nunca devuelve un valor fuera de ese enum: si lo
hace, se reintenta una vez; si vuelve a fallar, el campo queda `null` y el
producto se marca para revisión.

Un enum abierto hace que el modelo invente valores y eso rompe los filtros
que dependen de él.

### VII. Transparencia antes que adivinanza

Ante ambigüedad o falta de datos, el sistema nunca rellena con una respuesta
de apariencia segura. Pregunta cuando la confianza de la interpretación es
insuficiente, advierte explícitamente cuando ningún resultado supera el
umbral mínimo en vez de mostrar candidatos irrelevantes, y marca un costo
como "no calculable" cuando falta el precio de un modelo en configuración. El
LLM de extracción nunca inventa un campo obligatorio que no pudo determinar:
devuelve `null`.

### VIII. Reproducibilidad

El lock de dependencias queda versionado en el repositorio y el build de
producción falla si está desactualizado, en vez de resolver versiones
distintas en silencio. Cada fila que registra un resultado de modelo guarda
la versión del modelo y, cuando aplica, la versión del prompt que la
produjeron. Cada fila de costo guarda la versión de la tabla de precios
vigente en el momento de la llamada, y esa tabla guarda la fecha en que fue
consultada.

Sin estos tres anclajes, ninguna corrida pasada es reconstruible ni
comparable de forma confiable contra la siguiente.

### IX. Protección de datos caros

El catálogo enriquecido — productos, atributos, imágenes, vectores — se
persiste fuera del ciclo de vida de cualquier contenedor, en almacenamiento
que sobrevive a la reconstrucción o eliminación de esos contenedores. Ninguna
operación de este proyecto destruye ese almacenamiento junto con los
contenedores.

Perder el catálogo obliga a repetir adquisición y enriquecimiento completos:
vuelve a pagarse el costo único de catálogo y a esperar las horas de
procesamiento. Es el error más caro del proyecto, y el más silencioso — todo
sigue funcionando hasta que alguien nota que el catálogo está vacío.

### X. Configuración y prompts como fuente única de verdad

Tiendas, precios, enums de atributos e identificadores de modelo viven
exclusivamente en los archivos de configuración declarados para ese fin;
ningún valor de estos se hardcodea en código. Los prompts de los modelos
viven en archivos versionados, nunca inline como strings en código, y cada
prompt lleva una versión propia que queda registrada junto a cada resultado
que produjo.

Esto es distinto de la reproducibilidad: aquella garantiza que se pueda
reconstruir qué produjo una fila; este principio garantiza que exista un solo
lugar donde esa verdad vive. Si el valor puede vivir tanto en config como en
código, dos personas pueden terminar operando sobre versiones distintas de la
misma verdad sin saberlo.

### XI. Credenciales y privilegio mínimo

El proceso de la aplicación corre siempre como usuario sin privilegios, nunca
como root. Las credenciales de infraestructura solo entran como variables de
entorno en tiempo de ejecución; el archivo que las contiene nunca se commitea
al repositorio ni se copia dentro de una imagen. Ninguna imagen construida
contiene credenciales.

## Restricciones Técnicas

Estas reglas son tan no negociables como los principios anteriores, pero
están atadas a las decisiones de stack vigentes — Python gestionado con `uv`,
empaquetado con Docker — y dejarían de aplicar tal como están escritas si ese
stack cambiara. Por eso viven separadas de Core Principles:

- **Solo `uv`, nunca instalación manual.** Las dependencias del backend se
  gestionan exclusivamente con `uv sync` / `uv run`. Nunca se usa `pip
  install` directo ni se crea un entorno virtual a mano con `venv` o
  `virtualenv`.
- **`.dockerignore` obligatorio en cada carpeta empaquetada.** Sin esto, el
  contexto de build arrastra datos y entornos virtuales que no deberían
  entrar a la imagen.

## Governance

Esta constitución prevalece sobre cualquier otra práctica, convención o
preferencia individual documentada en el proyecto. Ante un conflicto entre
esta constitución y `CLAUDE.md`, un README, o una convención de código no
escrita, gana esta constitución.

Toda enmienda se documenta en este archivo con fecha y motivo, y actualiza el
número de versión según versionado semántico: MAJOR cuando se elimina o
redefine un principio de forma incompatible con su versión anterior, MINOR
cuando se agrega un principio o se expande materialmente su alcance, PATCH
cuando se aclara redacción sin cambiar la regla.

`/speckit.plan` y `/speckit.analyze` verifican cumplimiento de esta
constitución antes de avanzar. Una violación nunca se resuelve con una
excepción silenciosa: se justifica por escrito en la tabla de Complejidad del
plan, indicando qué principio se tensiona, por qué la alternativa más simple
no alcanza, y qué mitigación se aplica.

**Version**: 1.0.0 | **Ratified**: 2026-08-25 | **Last Amended**: 2026-08-25
