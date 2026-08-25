# Feature Specification: Copiloto de Búsqueda Semántica de Ropa

**Feature Branch**: `001-busqueda-semantica-ropa`

**Created**: 2026-08-25

**Status**: Draft

**Input**: User description: "Construye la especificación a partir de Spec-First_Copiloto_Ropa.md — un demo de buscador de ropa que entiende descripciones en lenguaje natural, incluidas metáforas, y permite refinar resultados conversando sobre un producto concreto. El sistema construye su propio catálogo saliendo a la web, lo enriquece con atributos visuales, y mide de forma transparente el costo y el tiempo de cada operación."

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Construir el catálogo desde la web (Priority: P1)

El operador entrega una lista de 3 a 5 tiendas y, para cada una, la categoría de producto objetivo. El sistema sale a la web, descubre los productos de esa categoría, extrae su información y los normaliza a un catálogo propio, sin carga manual ni dataset descargado de antemano.

**Why this priority**: Es el primer paso del proyecto. Sin un catálogo real construido por el propio sistema, ninguna otra funcionalidad — búsqueda, similares, refinamiento, costos — tiene con qué operar.

**Independent Test**: Se puede probar de forma aislada configurando de 3 a 5 tiendas con sus categorías y ejecutando la adquisición; el resultado (productos incorporados y el reporte final) es verificable sin que exista todavía ninguna interfaz de búsqueda.

**Acceptance Scenarios**:

1. **Given** una configuración con 3 a 5 tiendas y su categoría objetivo cada una, **When** el operador ejecuta la adquisición, **Then** el sistema descubre las páginas de producto, respeta las reglas de acceso de cada dominio, y al finalizar reporta cuántos productos se intentaron, cuántos se incorporaron y el motivo de cada descarte.
2. **Given** que un dominio configurado bloquea el acceso automatizado, **When** la adquisición lo encuentra, **Then** el sistema abandona ese dominio por completo, registra el motivo, y continúa con los demás dominios sin detener la corrida.
3. **Given** que la corrida termina con menos de 300 productos incorporados, **When** se genera el reporte final, **Then** el sistema muestra una advertencia explícita indicando cuántos productos faltan y de qué tiendas se obtuvo menos de lo esperado, en vez de continuar como si el catálogo fuera suficiente.
4. **Given** un producto candidato sin precio numérico válido, sin moneda, sin imagen descargable en una resolución mínima utilizable, o sin URL de origen, **When** se evalúa para incorporación, **Then** el sistema lo descarta, registra el motivo, y no lo escribe al catálogo.
5. **Given** dos páginas que listan el mismo producto (misma tienda y referencia, o imagen visualmente idéntica), **When** ambas se procesan, **Then** el catálogo incorpora ese producto una sola vez.

---

### User Story 2 - Buscar ropa con lenguaje natural, incluidas metáforas (Priority: P2)

El comprador escribe una descripción libre en español — literal o metafórica, como "algo fresco tipo caipiriña" — y el sistema devuelve productos del catálogo que corresponden a esa intención, junto con una frase que explica cómo la interpretó.

**Why this priority**: Es la propuesta de valor central que el demo busca validar frente a clientes potenciales: entender intención y ambiente, no exigir vocabulario técnico de catálogo.

**Independent Test**: Con un catálogo ya construido (User Story 1), se puede probar de forma aislada escribiendo consultas — incluidas metafóricas — y verificando que los resultados y la línea de interpretación mostrada sean coherentes, sin usar ninguna otra funcionalidad.

**Acceptance Scenarios**:

1. **Given** un catálogo construido, **When** el comprador escribe una descripción metafórica como "algo fresco tipo caipiriña", **Then** el sistema muestra en una frase cómo interpretó la consulta y devuelve productos que un evaluador humano considera acertados.
2. **Given** una consulta que incluye una exclusión ("sin estampado", "que no sea de rayas"), **When** el sistema la procesa, **Then** esa exclusión se aplica como condición exacta antes de comparar por similitud, y ningún resultado que tenga esa característica aparece por haberse comparado la negación directamente.
3. **Given** una consulta cuya interpretación resulta de confianza insuficiente, **When** el sistema la procesa, **Then** pregunta al comprador para aclarar en lugar de mostrar resultados adivinados.
4. **Given** una consulta válida para la que ningún producto del catálogo supera el umbral mínimo de relevancia, **When** se muestran los resultados, **Then** el sistema lo indica explícitamente en vez de mostrar productos que no cumplen ese umbral.

---

### User Story 3 - Ver productos visualmente similares (Priority: P3)

Desde cualquier resultado, el comprador pide ver otros productos parecidos visualmente al que está mirando.

**Why this priority**: Extiende el valor de una búsqueda exitosa, permitiendo explorar el catálogo a partir de un producto de interés en lugar de reformular la consulta.

**Independent Test**: Con un catálogo indexado y un producto conocido, se puede pedir "similares" y verificar que el producto de origen no aparece entre los resultados y que estos son visualmente coherentes con él.

**Acceptance Scenarios**:

1. **Given** un producto seleccionado por el comprador, **When** pide productos similares, **Then** el sistema devuelve otros productos visualmente parecidos y excluye al producto de origen de esos resultados.

---

### User Story 4 - Refinar conversando sobre un producto (Priority: P4)

Con un producto de origen activo, el comprador escribe en lenguaje natural qué quiere cambiar o quitar — "igual pero manga larga y sin estampado" — y el sistema ajusta los resultados sin que el comprador tenga que reformular la búsqueda desde cero. Los cambios aplicados se acumulan y se pueden quitar individualmente.

**Why this priority**: Es lo que distingue la experiencia de un buscador de palabras clave: permite ajustar una búsqueda ya encaminada en vez de empezar de nuevo cada vez.

**Independent Test**: Con un producto de origen activo (resultado de User Story 3 o de una búsqueda), se puede escribir una instrucción de cambio y verificar que se aplique como atributo o condición exacta — nunca como una negación comparada por similitud — y que quede representada como un elemento removible individualmente.

**Acceptance Scenarios**:

1. **Given** un producto de origen activo, **When** el comprador escribe "igual pero manga larga y sin estampado", **Then** el sistema aplica ambos cambios como atributos o condiciones exactas, los muestra como dos elementos nuevos y removibles, y actualiza los resultados.
2. **Given** refinamientos ya acumulados, **When** el comprador quita uno de ellos, **Then** el sistema recalcula los resultados a partir de los refinamientos restantes, sin reiniciar la búsqueda por completo.
3. **Given** una instrucción de refinamiento que el sistema no logra interpretar, **When** se envía, **Then** el sistema responde con la lista de características que sí puede modificar, en lugar de fallar sin explicación.
4. **Given** un producto de origen activo con refinamientos acumulados, **When** el comprador suelta el producto de origen, **Then** la búsqueda continúa usando solo los atributos acumulados hasta ese momento.
5. **Given** cualquier resultado mostrado en cualquier momento, **When** el comprador lo observa, **Then** el enlace a la ficha del producto en la tienda de origen está siempre visible, sin requerir un clic adicional para revelarlo.

---

### User Story 5 - Ver el costo y el tiempo de cada operación (Priority: P5)

Tras cualquier consulta, el comprador o el operador pueden ver cuánto costó, cuánto tardó, y cómo se reparte ese costo y ese tiempo entre las distintas etapas del sistema — con el costo de construir el catálogo siempre separado del costo de cada consulta.

**Why this priority**: El costo por consulta es el número que un cliente potencial necesita para modelar su propio consumo; sin esta transparencia, el demo no cumple su propósito comercial.

**Independent Test**: Tras cualquier consulta ya ejecutada por otra historia, se puede revisar el desglose de costo y tiempo de forma aislada y verificar que las cifras sean coherentes, estén separadas por tipo, y no falten datos sobre operaciones fallidas.

**Acceptance Scenarios**:

1. **Given** que se acaba de ejecutar una consulta, **When** el usuario revisa su costo, **Then** ve el costo total de esa consulta, su desglose por etapa con las unidades consumidas y el tiempo de cada una, y la extrapolación de ese costo a un volumen de mil consultas.
2. **Given** varias consultas ya ejecutadas en la sesión, **When** el usuario ve el acumulado, **Then** el costo único de construir el catálogo aparece separado y nunca sumado al acumulado por consulta.
3. **Given** que falta la información de precio necesaria para calcular el costo de una operación, **When** se calcula el costo, **Then** el sistema lo marca explícitamente como no calculable, nunca como cero ni como una estimación.
4. **Given** una operación que falla después de haber consumido recursos, **When** se registra, **Then** su costo y su tiempo quedan igualmente contabilizados.
5. **Given** el tiempo total de una consulta, **When** el usuario lo compara contra el presupuesto de latencia definido, **Then** ve el porcentaje de ese presupuesto que se consumió.

---

### User Story 6 - Diagnosticar y evaluar la calidad de búsqueda (Priority: P6)

El operador revisa por qué una consulta dio el resultado que dio, y corre un conjunto fijo de consultas de referencia para medir objetivamente si un cambio en cómo el sistema interpreta o compara consultas mejora o empeora la calidad de búsqueda.

**Why this priority**: Permite mantener y mejorar la calidad del sistema con evidencia en vez de impresión, pero depende de que las demás capacidades ya estén generando datos que observar.

**Independent Test**: Se puede correr el conjunto de evaluación de forma aislada sobre un catálogo ya construido y verificar que produce una métrica reproducible, y se puede tomar el registro de cualquier consulta ya ejecutada y reconstruir a partir de él por qué salió cada resultado.

**Acceptance Scenarios**:

1. **Given** un catálogo construido, **When** el operador ejecuta el conjunto de evaluación de 30 a 50 consultas de referencia, **Then** obtiene una métrica de acierto.
2. **Given** que el operador cambia cómo el sistema interpreta o compara consultas, **When** vuelve a ejecutar la evaluación, **Then** puede comparar la nueva métrica contra la corrida anterior sobre el mismo conjunto de referencia.
3. **Given** una consulta ya registrada, **When** el operador la revisa, **Then** puede reconstruir el texto original, cómo se interpretó, qué se recuperó, qué se mostró finalmente y cuánto tardó cada etapa.

---

### Edge Cases

- ¿Qué pasa si una tienda configurada bloquea el acceso automatizado a mitad de la corrida? El dominio se abandona por completo, se registra el motivo, y la adquisición continúa con los demás dominios sin fallar.
- ¿Qué pasa si la adquisición no alcanza los 300 productos mínimos? La corrida termina con una advertencia explícita, nunca en silencio, indicando el déficit y su origen por tienda.
- ¿Qué pasa si un atributo visual generado para un producto no pertenece a ningún valor válido conocido, incluso después de reintentar? El atributo queda sin determinar y el producto se marca para revisión, nunca se acepta un valor inventado.
- ¿Qué pasa si la consulta del comprador es ambigua o de confianza insuficiente? El sistema pregunta para aclarar en vez de adivinar.
- ¿Qué pasa si ninguna coincidencia supera el umbral mínimo de relevancia? El sistema lo dice explícitamente en vez de mostrar resultados irrelevantes.
- ¿Qué pasa si una instrucción de refinamiento no es interpretable? El sistema responde con las características que sí puede modificar.
- ¿Qué pasa si falta el precio necesario para calcular el costo de una operación? Se marca como no calculable; nunca se reporta como cero ni se estima.
- ¿Qué pasa si una operación de interpretación o comparación falla después de haber consumido recursos? Su costo y su tiempo se registran igual; la operación fallida no desaparece del registro.
- ¿Qué pasa si dos productos son, en realidad, el mismo listado dos veces? Se deduplican, tanto por identificador de tienda repetido como por imagen visualmente idéntica.

### Out of Scope

- Autenticación, cuentas o perfiles de usuario.
- Carrito de compra, checkout o cualquier transacción.
- Integración como extensión de navegador.
- Actualización automática de precio o disponibilidad tras la construcción del catálogo.
- Soporte para más de una categoría de producto en esta versión.
- Cualquier funcionalidad que dependa de evadir un mecanismo de bloqueo automatizado de un sitio de origen.

## Requirements *(mandatory)*

### Functional Requirements

**Construcción del catálogo (adquisición)**

- **FR-001**: El sistema DEBE permitir al operador declarar, sin modificar código, entre 3 y 5 tiendas de origen y la categoría de producto objetivo dentro de cada una.
- **FR-002**: El sistema DEBE descubrir automáticamente las páginas de producto individuales dentro de la categoría configurada en cada tienda, sin intervención manual.
- **FR-003**: El sistema DEBE respetar las reglas de exclusión de rastreo publicadas por cada dominio de origen, y DEBE excluir de la adquisición cualquier dominio que las prohíba.
- **FR-004**: El sistema DEBE limitar sus solicitudes a un mismo dominio de origen a un máximo de una cada 2 segundos, sin solicitudes simultáneas a ese dominio.
- **FR-005**: El sistema DEBE identificarse ante los sitios de origen de forma que un operador humano responsable pueda ser contactado.
- **FR-006**: El sistema NUNCA DEBE reintentar una solicitud que reciba un código de estado HTTP 4xx; DEBE reintentar como máximo dos veces, con espera creciente entre intentos, una solicitud que reciba un código de estado HTTP 5xx.
- **FR-007**: El sistema NUNCA DEBE intentar evadir un mecanismo de bloqueo automatizado de un sitio de origen; ante tal bloqueo, DEBE abandonar ese dominio por completo, registrar el motivo, y continuar la adquisición con los dominios restantes.
- **FR-008**: Para cada producto candidato, el sistema DEBE obtener título, precio, moneda, disponibilidad e imagen principal, priorizando las fuentes de datos más confiables y estructuradas de la página antes de recurrir a interpretación asistida por IA, y sin inventar ningún valor que no pueda determinar por esas vías.
- **FR-009**: El sistema DEBE descartar cualquier producto candidato al que le falte título, precio numérico mayor que cero, moneda, imagen descargable en una resolución mínima utilizable, o URL de origen.
- **FR-010**: El sistema DEBE evitar incorporar productos duplicados, tanto por identificador de tienda repetido como por imagen visualmente idéntica a otra ya incorporada.
- **FR-011**: Al finalizar una corrida de adquisición, el sistema DEBE reportar cuántos productos se intentaron, cuántos se incorporaron, y el motivo de cada descarte.
- **FR-012**: El sistema DEBE considerar válida una corrida de adquisición solo si incorpora al menos 300 productos de una sola categoría; si no alcanza esa cantidad, DEBE terminar con una advertencia explícita indicando cuántos faltan y de qué tiendas se obtuvo menos de lo esperado, y nunca debe continuar en silencio como si el catálogo fuera suficiente.

**Enriquecimiento y capacidad de búsqueda**

- **FR-013**: Para cada producto incorporado, el sistema DEBE generar automáticamente, a partir de su imagen, un perfil de atributos visuales estructurados y una descripción visual en español de entre 30 y 60 palabras.
- **FR-014**: Todo atributo visual generado DEBE pertenecer a un conjunto cerrado de valores definido en configuración; el sistema NUNCA DEBE aceptar un valor fuera de ese conjunto — DEBE reintentar una vez y, si vuelve a fallar, dejar el atributo sin determinar y marcar el producto para revisión.
- **FR-015**: El sistema DEBE evitar reprocesar una imagen ya enriquecida previamente, reutilizando el resultado existente.
- **FR-016**: El sistema DEBE registrar, junto a cada perfil de atributos generado, con qué versión de modelo y de criterio de interpretación se generó, para poder saber qué filas quedan obsoletas si esos criterios cambian.
- **FR-017**: El sistema DEBE construir, a partir del catálogo enriquecido, la capacidad de recuperar productos por similitud visual y semántica frente a una consulta o a otro producto.

**Búsqueda semántica por texto**

- **FR-018**: El sistema DEBE permitir al comprador escribir una descripción libre en español, incluyendo metáforas o referencias no literales, para buscar productos.
- **FR-019**: El sistema DEBE interpretar la consulta separando las condiciones exactas (por ejemplo, tipo de prenda o color) de la intención visual o estética, y DEBE indicar si la consideró metafórica o literal.
- **FR-020**: El sistema DEBE traducir cualquier intención de exclusión expresada en la consulta a una condición exacta o a un atributo antes de compararla por similitud; NUNCA DEBE comparar por similitud una frase que contenga la negación tal cual.
- **FR-021**: El sistema DEBE mostrar al comprador, en una frase breve, cómo interpretó su consulta.
- **FR-022**: Cuando la interpretación de la consulta tenga una confianza insuficiente, el sistema NUNCA DEBE adivinar una respuesta: DEBE pedir al comprador que aclare, con una pregunta concreta.
- **FR-023**: Cuando ningún resultado supere el umbral mínimo de relevancia definido, el sistema DEBE decirlo explícitamente en lugar de mostrar resultados que no cumplen ese umbral.
- **FR-024**: El sistema DEBE devolver al comprador un conjunto acotado de los resultados más relevantes, ordenados por relevancia frente a la consulta original.

**Similares y refinamiento conversacional**

- **FR-025**: El comprador DEBE poder seleccionar un producto de los resultados y solicitar otros visualmente similares, excluyendo al producto de origen de esos resultados.
- **FR-026**: El comprador DEBE poder escribir en lenguaje natural qué característica cambiar o quitar del producto que está viendo, sin tener que reiniciar la búsqueda desde cero.
- **FR-027**: El sistema DEBE traducir cada instrucción de refinamiento en una modificación de atributo o en una condición exacta; NUNCA DEBE traducirla en una comparación por similitud que contenga una negación.
- **FR-028**: El sistema DEBE acumular los refinamientos aplicados y mostrarlos de forma individual y removible.
- **FR-029**: Al quitarse un refinamiento, el sistema DEBE recalcular los resultados a partir de los refinamientos restantes, sin reiniciar la búsqueda por completo.
- **FR-030**: El comprador DEBE poder soltar el producto de origen y continuar la búsqueda usando solo los atributos acumulados hasta ese momento.
- **FR-031**: Cuando una instrucción de refinamiento no sea interpretable, el sistema DEBE indicarle al comprador qué características sí puede modificar, en lugar de fallar sin explicación.
- **FR-032**: Cada resultado mostrado DEBE incluir, de forma siempre visible, un enlace a la ficha del producto en la tienda de origen.

**Observabilidad y evaluación**

- **FR-033**: El sistema DEBE registrar cada consulta realizada — el texto original, cómo se interpretó, qué se recuperó, qué se mostró finalmente, y cuánto tardó cada etapa — de forma suficiente para reconstruir por qué se devolvió cada resultado.
- **FR-034**: El operador DEBE poder ejecutar un conjunto fijo de entre 30 y 50 consultas de referencia con resultados esperados, y obtener una métrica de acierto.
- **FR-035**: El operador DEBE poder volver a ejecutar la evaluación después de cambiar cómo el sistema interpreta o compara consultas, y comparar el resultado contra la corrida anterior sobre el mismo conjunto de referencia.

**Transparencia de costos y tiempos**

- **FR-036**: El sistema DEBE registrar, para cada operación que consuma recursos de interpretación o comparación asistida, las unidades consumidas por esa operación, además del costo derivado de esas unidades.
- **FR-037**: El sistema DEBE presentar, siempre separados, el costo único de construir el catálogo (adquisición, enriquecimiento e indexación) y el costo generado por cada consulta en tiempo de uso; estos dos NUNCA DEBEN sumarse en un mismo acumulado.
- **FR-038**: El sistema DEBE mostrar, tras cada consulta, su costo total, su desglose por etapa, y el acumulado de costo de la sesión.
- **FR-039**: El sistema DEBE mostrar la extrapolación del costo por consulta a un volumen de mil consultas.
- **FR-040**: El sistema DEBE mostrar, para cada etapa de una consulta, las unidades consumidas, el tiempo que tomó, y el costo, de forma simultánea.
- **FR-041**: El sistema DEBE mostrar el costo unitario de construcción de catálogo por producto indexado.
- **FR-042**: El sistema DEBE mostrar, de forma visible junto a cualquier cifra de costo, la fecha de vigencia de los precios usados para calcularla.
- **FR-043**: Cuando falte la información de precio necesaria para calcular el costo de una operación, el sistema NUNCA DEBE reportarlo como cero ni estimarlo: DEBE marcarlo explícitamente como no calculable.
- **FR-044**: El sistema DEBE registrar el costo de una operación aunque esa operación termine en error, siempre que haya consumido recursos.
- **FR-045**: El sistema DEBE medir y mostrar el tiempo total de una consulta frente al presupuesto de latencia definido, junto con el porcentaje de ese presupuesto consumido.
- **FR-046**: El sistema DEBE mostrar los percentiles 50 y 95 de latencia acumulados de la sesión.
- **FR-047**: El operador DEBE poder consultar, desde línea de comandos, el costo histórico acumulado y el costo promedio por consulta.
- **FR-054**: El panel de costos y tiempos DEBE presentarse inicialmente contraído, mostrando solo las cifras totales; el usuario DEBE poder expandirlo para ver el desglose completo.
- **FR-055**: Cada etapa DEBE conservar la misma identidad visual entre la vista de costo y la vista de tiempo.
- **FR-056**: El sistema DEBE mostrar la interpretación de la consulta al usuario tan pronto esté disponible, sin esperar a que el resto de la consulta termine.

**Continuidad y protección del catálogo**

- **FR-048**: El sistema DEBE preservar el catálogo construido (productos, atributos, imágenes y capacidad de búsqueda) a través de reinicios o actualizaciones sucesivas del sistema; ninguna operación operativa habitual debe destruirlo.
- **FR-049**: El sistema DEBE mostrar las imágenes de producto de forma confiable independientemente de cambios o caídas posteriores del sitio de origen.

**Idioma y legalidad**

- **FR-050**: El sistema DEBE operar completamente en español: la interfaz del comprador, las descripciones generadas para cada producto, y las etiquetas de los atributos.
- **FR-051**: El sistema NUNCA DEBE almacenar datos personales de compradores ni de terceros.
- **FR-052**: El sistema DEBE conservar y mostrar siempre la atribución al retailer de origen de cada producto.
- **FR-053**: Las imágenes de producto NUNCA DEBEN redistribuirse ni publicarse fuera del propio sistema; su uso se limita a la demo y a la búsqueda.

### Key Entities

- **Producto**: Un artículo de la categoría objetivo incorporado al catálogo — título, precio, moneda, disponibilidad, imagen, tienda y URL de origen.
- **Perfil de atributos enriquecido**: El conjunto de atributos visuales estructurados y la descripción visual generados para un producto a partir de su imagen, junto con la versión de modelo/criterio que los produjo.
- **Refinamiento**: Un cambio o exclusión acumulado por el comprador sobre un producto de origen, expresado como atributo o como condición exacta — nunca como negación embebida.
- **Consulta registrada**: El texto original de una búsqueda, su interpretación, los productos recuperados y finalmente mostrados, y la latencia de cada una de sus etapas.
- **Evento de fase**: El registro de una operación individual (de construcción de catálogo o de una consulta) con sus unidades consumidas, su costo, su tiempo, y si terminó en error.
- **Tabla de precios vigente**: La referencia de configuración usada para convertir unidades consumidas en costo, con su fecha de vigencia.
- **Reporte de adquisición**: El resumen de una corrida de adquisición — productos intentados, incorporados y descartados con su motivo.
- **Conjunto de evaluación**: El grupo fijo de 30 a 50 consultas de referencia con resultados esperados, usado para medir la calidad de búsqueda de forma reproducible.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Con al menos 300 productos de una sola categoría en el catálogo, tres consultas metafóricas distintas devuelven resultados que un evaluador humano califica como acertados.
- **SC-002**: Un comprador puede completar la cadena buscar → abrir un producto → ver similares → refinar dos veces → abrir el enlace a la tienda original, sin recargar la página ni abrir una pestaña nueva.
- **SC-003**: El conjunto de evaluación de 30 a 50 consultas produce la misma métrica de acierto al repetirse sobre el mismo catálogo y el mismo criterio de interpretación.
- **SC-004**: El costo total mostrado para una consulta coincide, sin margen de error, con la suma de los costos registrados de cada una de sus etapas.
- **SC-005**: La suma de los tiempos por etapa de una consulta coincide con el tiempo total medido de esa consulta, con una diferencia inferior a 5 milisegundos.
- **SC-006**: El 95% de las búsquedas completan en menos de 2 segundos.
- **SC-007**: A partir del registro de cualquier consulta pasada, un operador puede reconstruir por qué se devolvió cada resultado, sin necesitar acceso a los sitios de origen.
- **SC-008**: Toda corrida de adquisición que no alcanza el mínimo de 300 productos termina visiblemente advertida, nunca en silencio ni como si el catálogo fuera suficiente.
- **SC-009**: El catálogo construido sigue disponible e íntegro después de reiniciar o actualizar el sistema, sin necesidad de repetir la construcción.
- **SC-010**: El sistema completo se levanta con un solo comando y queda operable desde el navegador, sin ningún paso de configuración manual adicional.

## Assumptions

- El catálogo de esta versión cubre una sola categoría de producto (camisas casuales de hombre), tal como delimita el documento fuente; ampliar a más categorías queda fuera de esta especificación.
- "Confianza insuficiente" y "umbral mínimo de relevancia" son criterios configurables cuyo valor exacto se ajusta durante la implementación y la evaluación continua; el requisito de producto es que, por debajo de ese umbral, el sistema nunca adivine ni muestre resultados sin advertirlo.
- El demo asume un solo usuario interactuando a la vez; no se diseña para carga concurrente.
- El operador tiene acceso a línea de comandos y no requiere una interfaz gráfica para las tareas de construcción y mantenimiento del catálogo.
- Se asume acceso a un modelo de interpretación de lenguaje, un modelo de visión, y una capacidad de comparación por similitud, sin comprometerse en esta especificación a un proveedor o producto concreto.
