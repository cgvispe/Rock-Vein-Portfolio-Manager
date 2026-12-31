# Guía de la aplicación

Rock Vein Portfolio Manager lleva y analiza una cartera de mineras y petroleras. Se usa en el propio ordenador. No envía órdenes de
compra o venta y no recomienda comprar ni vender.

## Primeros pasos [inicio]
La aplicación sirve desde el primer día sin conectar nada: el screener, las ideas, el mercado y el análisis de
ejemplo ya funcionan. Para ver tu cartera:

1. En [Ajustes](/ajustes), elige el idioma y tu residencia fiscal.
2. Trae tus operaciones. Con Interactive Brokers, sube el informe Flex o conecta la cuenta. Con DeGiro, sube sus
   archivos. Para otros bancos, crea una cuenta manual en [Importar](/importar).
3. Mira en [Cuadre](/cuadre) si los títulos coinciden con los del bróker. Si faltan años, tráelos desde ahí.
4. Abre [Valores](/valores) y completa lo que salga en «Solo falta esto».
5. Conecta lo que te interese en [Ajustes](/ajustes). Primero la SEC, que es gratis y trae noticias, insiders y
   cuentas.

### Moverse por la aplicación
- Arriba están las pantallas. «Datos» es un desplegable con Operaciones, Valores, Importar y Cuadre.
- La lupa, o la tecla /, busca una compañía desde cualquier sitio y abre su ficha.
- El ojo tapa con asteriscos los importes y los títulos para compartir capturas: no cambia nada más.
- La campana lleva a las alertas y dice cuántas hay sin leer.
- El signo de interrogación abre esta ayuda por el apartado de la pantalla en la que estás.
- «Ajustes» es otro desplegable: «Todos los ajustes», los colores y «Salir».
- La roca, abajo a la derecha, abre el asistente, que contesta con esta misma guía.
- Junto al nombre de cada compañía van su símbolo y la bolsa en la que cotiza, como PNB · TSX. Si solo se sabe el país,
  sale el país: el catálogo no distingue NYSE de NASDAQ.
- Lo que no se puede recuperar, como anular una operación o borrar un análisis, pide confirmación.

### Pestañas con candado
Las pestañas que no sirven sin su conector van al final, con un candado: Análisis sin una IA y Seguimiento sin la
SEC. Al configurarlo vuelven a su sitio. Donde faltan datos por un conector sale «Activar función», que explica para
qué sirve, dónde se consigue y qué cuesta, y abre ese conector en Ajustes. Solo lo ve quien administra la
instalación. Fiscalidad sale al final, como «Próximamente», si el país no es España.

### Antes de entrar
Lo primero que se ve es la presentación: qué hace cada parte, con compañías y cifras inventadas. «Entrar» lleva a la
pantalla de acceso. Desde ella, «Volver a la presentación» lleva otra vez al principio.

En tu ordenador, con Docker o en Windows, la primera vez esa pantalla crea tu cuenta, que se queda en tu equipo. Si ya
tienes una, pide entrar. «Mirar con una cartera inventada» entra de invitado, sin contraseña: se puede ver todo menos los ajustes, y no
se guarda nada.

## Cartera (/)
Valor en euros, evolución, exposición por metal, país, fase y divisa, mapa de proyectos y tabla de posiciones.

### Usarla
- «Actualizar» descarga el informe de Interactive Brokers, que sale una vez al día, tras el cierre. Necesita la
  conexión en Ajustes. También renueva los tipos de cambio del Banco Central Europeo.
- El periodo se elige arriba y cambia la gráfica, el mapa de posiciones y la tabla. Con «Rentabilidad» la gráfica
  deja de enseñar el valor.
- Al pulsar un metal, un país, una fase o una divisa se filtra la pantalla. El filtro se quita arriba.
- Al pulsar una compañía se abre su ficha: precio, operaciones, de dónde sale el resultado, tendencia, proyectos,
  análisis y noticias. Desde ahí se puede seguir o «Crear una alerta de precio».
- «Dónde están los proyectos» tiene dos vistas. «Países» colorea los países y filtra al pulsar uno. «Proyectos» sitúa cada
  proyecto: al pasar el ratón enseña fase, metales, tipo de depósito, sistema geológico, rocas, edad y recursos medidos, indicados
  e inferidos, según lo que se conozca de cada uno, y las cifras del estudio económico si las encontró tu último análisis. Los recursos son los
  que publica la compañía, con enlace a su web; algunas dan solo su parte, y se indica. Se acerca con los botones, con doble clic o, tras pulsar el mapa, con la rueda; un círculo con
  un número junta varios. Viene la ubicación de dos de cada cinco del catálogo; los demás salen en la lista como «Sin ubicación conocida».
- La tabla de posiciones se ordena al pulsar el título de una columna.

### Completar un proyecto
«Buscar los datos que faltan» está encima del mapa, en el cuadro de cada proyecto y en la ficha de cada compañía. Lleva a
«Completar proyectos», con los que están sin situar de las compañías en cartera y en seguimiento.

- **Ubicación a mano:** escribe la latitud y la longitud, por ejemplo copiadas de un mapa, y pulsa «Guardar». Valen los decimales, los grados,
  minutos y segundos, y UTM con su zona. «Buscar en Google Maps» abre su web con el nombre y el país del proyecto; allí, el botón
  derecho sobre el punto copia sus coordenadas. Si el punto cae fuera del país del proyecto, no se guarda. Déjalo en blanco para quitarlo.
- **Con la IA:** es opcional, necesita Claude conectado y solo busca al pulsar «Buscar lo que falta»: ubicación, tipo de depósito, geología, recursos y
  reservas. Antes enseña el coste estimado. Lee la web oficial de cada compañía y la SEC, no SEDAR+ ni ASX, que no admiten programas.
- Cada dato se guarda solo si está escrito en el documento, con su frase, su enlace y su fecha si consta. Si las toneladas, la ley y el
  contenido no cuadran entre sí, se descarta. Compruébalos: la IA puede haber cogido otra zona de la misma propiedad.
  «Quitar» borra uno.
- Mientras busca, la pantalla dice por qué compañía va. Al terminar cuenta, en «Qué pasó con cada compañía», cuántos documentos abrió,
  qué guardó y por qué descartó lo demás. Si se corta, lo que faltó se puede repetir al momento.
- Los recursos son mineral estimado; las reservas, la parte que un estudio considera rentable extraer. Van separados y no se suman,
  porque muchas compañías incluyen las reservas dentro de los recursos. Un proyecto en exploración no tiene reservas.
- **Qué recibe la IA:** los nombres de tus compañías, en cartera y en seguimiento, con proyectos sin situar o con datos por completar, y los de esos
  proyectos. No le dice cuáles tienes ni manda cantidades o importes. Desde la ficha de una compañía, solo va esa.
- Lo que escribe la persona manda sobre el catálogo, y el catálogo sobre lo que encuentra la IA. Lo que no aparece se vuelve a
  incluir a los tres meses, o antes con «Buscar otra vez».

### Qué significa cada cifra
- «Sin vender» está en la divisa de cada valor y no incluye dividendos. El resultado total suma ventas, dividendos y
  efecto de la divisa; sale vacío si faltan operaciones, que se completan en Cuadre.
- En la exposición, una compañía con varios metales o países cuenta entera en cada uno, así que la suma puede pasar
  del 100 %.
- La rentabilidad no cuenta aportaciones ni retiradas: es ponderada por tiempo si hay informes seguidos y, si faltan,
  la TIR del periodo sin anualizar. La pantalla dice cuál es.

## Seguimiento (/seguimiento)
Compañías que se vigilan sin tenerlas, con una nota propia. Enseña operaciones de insiders en mercado y noticias.

### De dónde salen las noticias
- **SEC de EE. UU.:** notas de prensa e insiders. Necesita un correo de contacto en Ajustes.
- **Newsfile:** agencia en la que publican muchas compañías de Canadá. No necesita nada.
- **Mining Weekly:** prensa sobre Australia y Europa. Sale con la palabra «Prensa», porque lo escribe un periodista y no
  es un anuncio oficial de la compañía.
- De Newsfile y la prensa se enseñan el titular, la fecha y el enlace a su web, durante 180 días. Se apagan en
  Ajustes, en «Canales de noticias».

### Usarlo
- Busca la compañía por nombre, símbolo, metal o país y pulsa «Seguir». Si no está, abre «Añadir una que no está en
  el catálogo». Las de tu cartera se siguen desde su ficha.
- La nota se escribe en la ficha de la compañía, y «Dejar de seguir» está al lado.
- «Actualizar noticias» busca lo nuevo en todas. La primera descarga de la SEC puede tardar varios minutos. Las demás se
  leen solas mientras la aplicación está encendida, y si una web no responde, la pantalla lo dice.
- Una nota de prensa de la SEC se puede leer con la IA: ábrela y busca «Analizar esta nota con la IA». Cuesta dinero.

### Vídeos de YouTube
- En la ficha de una compañía en cartera o en seguimiento, «Buscar vídeos» trae análisis, entrevistas y pódcast de YouTube,
  también de terceros. Necesita una clave gratuita de Google en Ajustes.
- La búsqueda propone el nombre y, si se sabe, el símbolo con su bolsa. El texto se puede cambiar. Si salen vídeos de otra compañía, añade una palabra, como su metal.
- «Más recientes» y «Más relevantes» son los dos órdenes de YouTube. La estrella marca un favorito, y «Solo favoritos» deja
  esos.
- Las miniaturas se descargan al buscar. Los resultados se borran a los 30 días, porque lo exige YouTube. Los favoritos se quedan, pero sin título ni imagen hasta que se
  vuelve a buscar.
- Cada búsqueda gasta dos de las 100 consultas gratuitas al día.

### Varias carteras de seguimiento
- «Nueva cartera» crea una; al abrirla, abajo se cambia su nombre o se borra. «Todas» las enseña juntas.
- Para repartir compañías, se marcan en la tabla y se elige moverlas, añadirlas a otra cartera o quitarlas. También
  se elige en la ficha. Una compañía puede estar en varias, con la misma nota.
- Al quitar una compañía de la única cartera en la que está, se deja de seguir y se borra su nota. Al borrar una
  cartera, las que solo estaban en ella pasan a la primera, salvo que se pida dejar de seguirlas.
- Las alertas, el screener y Mercado cuentan las compañías de todas las carteras de seguimiento.

### Qué no cubre
No hay una fuente gratuita con todos los anuncios de Canadá, Australia y Reino Unido, así que pueden faltar noticias, y
las compañías que solo publican allí no tienen insiders. En su ficha hay enlaces a sus registros. Newsfile y la
prensa solo se cruzan con las compañías del catálogo, no con las que añades a mano, y no entran en las alertas.

### Recursos y sondeos en Australia
La ficha de algunas compañías con proyectos en Australia enseña los primeros recursos que publicaron de un depósito en 2025
y sus tramos de sondeo destacados. Los publica Geoscience Australia, el servicio geológico del país, y vienen con la
aplicación. No son todos sus recursos ni entran en los análisis. Si una compañía no sale en esas tablas, el apartado no
aparece.

## Screener (/screener)
El catálogo entero en una tabla con filtros. No usa IA ni cuesta dinero.

### Usarlo
- Empieza por una de las búsquedas preparadas o combina filtros. En «Más filtros: señales y cifras» están la caja, el
  valor en bolsa, los insiders y las notas de prensa.
- Se ordena pulsando el título de una columna. Los botones de encima de la tabla cambian las columnas que se ven.
- «Guardar esta búsqueda» la deja arriba y avisa de quién entra y quién sale. Marca de dos a cinco compañías y pulsa
  «Comparar» para verlas en columnas. «Descargar en Excel» se lleva la tabla.

### Cómo filtra
- Metal, país y fase se piden al mismo proyecto. Todo se compara en dólares de EE. UU.
- Un dato que falta no es un no: esas compañías se cuentan aparte. Nada se estima.
- Las cuentas de más de 200 días salen en gris y no cuentan en los filtros, salvo que se pida.
- El precio de las que no cotizan en EE. UU. y el dinero negociado llegan poco a poco con la clave de EODHD, 15
  compañías al día.

## Ideas (/ideas)
Repasa el catálogo con reglas fijas y trae cinco compañías como mucho, dos por metal. No usa IA. Es un filtro para
saber por dónde empezar, y sus puntos son un criterio sin comprobar con datos históricos.

### Usarlas
- Elige metal o mercado, si quieres, y pulsa «Buscar ideas». Cada idea dice sus motivos, «Qué la invalidaría» y
  «Falta por comprobar».
- Las búsquedas quedan guardadas para volver a ellas.

### Cómo se puntúa
- Suman: proyecto en construcción (+2) o desarrollo (+1), ninguna mina en producción (+1), metal en tendencia alcista
  (+2), moneda del país a la baja (+1), compras de insiders en 90 días (+1, o +2 con dos personas), una nota de
  avance (+1), caja para 24 meses o que genera dinero (+1), y caja del 25 % o más del valor en bolsa (+1).
- Restan: metal a la baja (−2), moneda del país al alza (−1), menos de la mitad del proyecto (−1), nota de ampliación
  de capital o de un problema (−1), caja para menos de 12 meses (−1) y un 15 % más de acciones en un año (−1).
- Desde 4 puntos los motivos se consideran suficientes. No dice si una acción está barata.

## Mercado (/mercado)
Describe hacia dónde van metales, dólar, tipos, divisas y bolsas. No predice.

### Usarlo
- Arriba, los precios en directo: una gráfica grande, los últimos cambios y tablas de metales, energía, mineras, bolsas
  y tus compañías. Pulsa una fila o una casilla del catálogo para verla en la gráfica, de 15 minutos, 1 hora o la sesión.
- Una cifra se ilumina cuando su precio cambia. Cada una lleva su hora y nada se mueve sin un precio nuevo. «Pausar» lo
  deja quieto.
- Oro, plata, platino, paladio y cobre se renuevan cada 30 segundos, sin clave. Los precios de EE. UU. necesitan la clave
  gratuita de Finnhub: hasta 50 valores fijos llegan en continuo y el resto, cada uno o dos minutos. Canadá, Australia y
  el Reino Unido no tienen precio en directo.
- Si la gráfica del día empieza tarde, la aplicación estaba apagada: el recorrido se guarda mientras está encendida.
- En «Bolsas de metales», una franja por bolsa enseña cuándo abre y cierra hoy, en hora peninsular, y debajo están las
  próximas subastas de Londres. Los festivos están revisados hasta el final de 2027; después, la pantalla avisa.
- Debajo salen los cierres de Londres y el litio, el cobre guardado en los almacenes de tres bolsas y qué apuestan los
  fondos en Nueva York. No necesitan clave: se renuevan una vez al día y con «Actualizar». Los cierres de cada día se
  publican a primera hora de la tarde, y las posiciones de los fondos, una vez por semana.
- Elige un indicador y un periodo para ver su gráfica con las dos medias. Cada bloque dice si va a favor o en contra
  de las mineras.
- La tendencia de un valor propio necesita 200 sesiones de precios guardados.

### Qué significa cada cifra
- Media larga: el precio medio de unas 200 sesiones. Tendencia alcista: el precio y su media corta están por encima
  de la larga; bajista, los dos por debajo; sin dirección, si no coinciden.
- Impulso: cuánto ha cambiado en 1, 3, 6 y 12 meses. RSI: de 0 a 100, la rapidez del movimiento en unas 14 sesiones;
  más de 70 es una subida muy rápida y menos de 30, una caída muy rápida.
- Inventarios: si bajan, suele faltar metal a corto plazo; si suben, suele sobrar. También cambian cuando el cobre se
  traslada de un país a otro.
- Diferencia: los contratos de fondos que apuestan a que sube menos los que apuestan a que baja. «Frente al último año»
  la sitúa entre su mínimo y su máximo. Una posición extrema no dice hacia dónde irá el precio.

## Tus valores en la sesión (/sesion)
Lo que tienes y lo que sigues, en vivo, valor a valor. Se abre con «Sesión en vivo» en Cartera y en Seguimiento, o desde
Mercado.

### Usarla
- Arriba, cuánto se mueve en la sesión la parte de tu cartera que tiene precio en directo, en porcentaje y en dinero, con su gráfica. Solo cuenta las acciones con
  precio en directo, y dice qué parte de la cartera son. No incluye los cambios de divisa.
- Debajo, una ficha por valor: precio, variación, recorrido del día, mínimo y máximo, peso y lo que aporta. Se filtra por
  cartera o seguimiento y se ordena por movimiento, subida, peso o nombre.
- Solo hay precio en directo de lo que cotiza en EE. UU., con la clave gratuita de Finnhub. Si compraste la acción en
  Canadá, enseña la de EE. UU., en dólares.
- «En continuo» llega en segundos; «Por vueltas», cada uno o dos minutos.
- «Sin precio en directo» lista lo demás, con su último cierre conocido y el motivo.
- No hay volumen: la fuente gratuita no da el total del día.

## Análisis (/analisis)
Un equipo de agentes de IA estudia una compañía. Hace falta conectar una IA en Ajustes. Hay un ejemplo que no la
necesita. Un análisis tarda varios minutos, y el coste estimado se ve antes de enviar.

### Pedir uno
1. Busca la compañía por nombre o símbolo. Buscar no envía nada fuera del equipo.
2. Comprueba la web oficial y el precio de la acción. Puedes añadir documentos públicos tuyos.
3. Lee qué se envía, a quién y cuánto cuesta, y confírmalo. La página se puede cerrar: el trabajo sigue mientras la
   aplicación esté encendida.
4. Si se para a medias, lo hecho queda guardado y «Continuar» no lo repite.

### Cómo trabaja
- Pasos: buscar documentos en la web oficial y la SEC (solo con Claude), sacar cifras con su cita, geología,
  finanzas, riesgos, valoración, un contrario que intenta tumbar el análisis, un auditor y la portada.
- El programa comprueba que cada cita esté en su documento y hace todas las cuentas. La IA propone los supuestos que
  la persona no haya fijado.
- «Tus ajustes de análisis» se abre desde aquí o desde Ajustes. Fija la rentabilidad exigida, el precio a largo plazo
  de los metales, la diferencia entre escenarios, la prudencia y unas instrucciones escritas. Los números los pone el
  programa en las cuentas; la prudencia y las instrucciones las siguen los agentes que opinan. Todo es opcional.
- Esos ajustes valen para los análisis nuevos. En uno ya hecho, «Ajustes con los que se hizo» enseña los suyos, y si
  hoy son otros deja ver las cuentas con los de hoy, gratis, o repetir la valoración, con un coste que sale en el
  botón.

### Leer el resultado
- Va en seis capítulos, que se abren de uno en uno: Resumen, Valoración, La compañía, Geología, Finanzas y riesgos, y
  Comprobaciones. Las tarjetas de arriba sirven para cambiar de capítulo, y cada una lleva un semáforo y su motivo.
- El color lo pone el programa con reglas fijas, sin coste. Es una ayuda para orientarse, no una recomendación. Gris
  significa que faltan datos.
- Resumen: verde si la tesis resiste, ámbar si resiste con condiciones y rojo si no resiste, según el contrario.
- Valoración: compara el valor base con la cotización. Verde si queda un 20 % o más por encima, rojo si queda un 20 % o más
  por debajo o si la cotización supera los tres escenarios, y ámbar entre medias. Sin valor por acción, compara con la estimación por supuestos.
- La compañía: la nota de la dirección. Verde desde 7, ámbar desde 4 y rojo por debajo.
- Geología: lo que el especialista ve a favor y en contra. Verde si pesa más lo favorable y su confianza no es baja,
  rojo si hay dos o más cosas en contra y ninguna a favor, y ámbar en el resto.
- Finanzas y riesgos: la peor de dos respuestas de la portada, si genera dinero y si puede pagar lo que debe. Un riesgo
  probable y de impacto alto impide el verde. Sin portada, se decide como en Geología.
- Comprobaciones: verde si el auditor aprueba, ámbar si aprueba con salvedades y rojo si rechaza.
- Valor por acción: proyecto, caja y otros proyectos, menos deuda y gastos generales, en dinero de hoy. Hay tres
  escenarios: prudente, base y favorable. Es una estimación, no un precio objetivo.
- «Los supuestos y las cuentas» deja cambiar precio, coste o impuesto y ver el efecto: es gratis y no se guarda.
- «Metal que justifica la cotización» es el precio con el que las cuentas darían lo que hoy cuesta la acción.
- AISC es el coste total de mantenimiento por onza o libra: operación, regalías, mantenimiento y gastos generales.
- PEA, PFS y FS son los estudios económicos de una mina, del más preliminar al definitivo.
- La curva de Lassonde es el recorrido habitual del precio de una minera: sube con el descubrimiento, baja mientras
  se estudia y se financia, y vuelve a subir cerca de producir.
- Una minera que solo explora no lleva valor por acción, sino una estimación por supuestos, con la caja y el metal
  posible. Una petrolera sin producción ni reservas enseña la caja y las prospecciones ponderadas.

### Los documentos leídos
- «Documentos leídos», en la cabecera del análisis, enseña cada documento con lo que leyeron de él los agentes. Si era
  un PDF, se abre entero, también por la página de cada fragmento, y se puede descargar. De una web se guarda el texto.
- Las copias están en tu instalación. Guardarlas no cuesta nada, y se borran con el análisis si ningún otro las usa.
- Los análisis anteriores a esta función no tienen esas copias: enseñan los fragmentos leídos y el
  enlace al original. Tampoco las tienen los documentos que pegas ni las notas de la SEC, de los que se guarda el texto.

### Tus notas
- «Escribir tu conclusión», en el Resumen, guarda tu postura, lo que piensas, qué te haría cambiar de opinión y, si
  quieres, tu valor por acción, que sale junto al del análisis.
- «Añadir una nota», al final de cada capítulo, guarda un comentario sobre él. «Mis notas» las enseña todas juntas.
- No se envían a ninguna IA, tampoco al asistente, y no cambian las cuentas ni el semáforo.
- Al actualizar, rehacer o repetir un análisis, las notas pasan al nuevo con su fecha. Una segunda opinión de otra IA
  empieza sin notas. Se borran con el análisis.

### Comparar, actualizar y exportar
- La lista dice qué IA hizo cada análisis. «Comparar resultados» junta de dos a cuatro terminados de una compañía:
  valor, veredictos, argumentos y los supuestos que separan los resultados. Es gratis.
- «Pedir la opinión de otra IA», en «Más acciones» dentro de un análisis, lo repite con los mismos documentos, precio y ajustes, sin
  enseñarle lo que concluyó la primera. Cuesta otro análisis, sin la búsqueda. Antes hay que añadir otra IA a la
  lista de Ajustes. Que varias coincidan no garantiza que acierten.
- «Actualizar este análisis» lee solo lo nuevo y suele costar menos que repetirlo. Conviene rehacerlo entero si hay
  un estudio nuevo, una fusión o han pasado más de seis meses.
- «Exportar en PDF» abre una versión para guardar desde el navegador: resumen o informe completo, en español o
  inglés. La primera traducción tiene un coste, que sale en el botón. Tus notas solo salen si marcas «Incluir mis
  notas», y no se traducen.

## Fiscalidad (/fiscalidad)
Estima el IRPF de España según la zona fiscal elegida en «Ajustes»: territorio común (también Canarias, Ceuta y
Melilla), Navarra, Álava, Bizkaia o Gipuzkoa. Sin zona elegida no calcula nada. Para otros países dice
«Próximamente», porque todavía no hay reglas. No es asesoramiento.

### Usarla
- Elige el ejercicio arriba. La pantalla dice primero cuánto saldría y después la cuenta, paso a paso.
- En «Prueba qué pasaría si vendes», marca posiciones y pulsa «Simular la venta» para ver el efecto en el impuesto.
- La simulación de ventas no envía ninguna orden.
- Hay un informe por año para el gestor, en Excel y PDF, siempre en español.

### Cómo se calcula
- Orden de venta FIFO por ISIN, juntando todas las cuentas y con comisiones. La ganancia de las acciones se calcula
  en su divisa y se pasa a euros al cambio del día de la venta.
- Si se vende con pérdida y se recompra dentro del plazo, la pérdida se aplaza. Plazo: 2 meses en bolsas de EE. UU. y
  Australia, y 1 año en Canadá y Reino Unido. Fuera de EE. UU. es una interpretación.
- Las pérdidas compensan ganancias y, en territorio común y Navarra, hasta el 25 % de dividendos e intereses. En el
  País Vasco no rebajan dividendos ni intereses. Lo que sobra vale cuatro años.
- Tipos del ahorro en 2026: del 19 % al 30 % en territorio común, del 20 % al 28 % en Navarra y del 19 % al 28 % en
  el País Vasco.
- En el País Vasco, además, el coste se actualiza con el coeficiente del año de compra y los primeros 1.500 € de
  dividendos al año están exentos.

## Operaciones (/operaciones)
Lista de movimientos, con filtros por valor, tipo, fecha y estado. En «Tipo» se pueden elegir varios a la vez.

### Añadir o quitar
- Para apuntar algo a mano hace falta una cuenta manual, que se crea en Importar. Después abre «Añadir una
  operación».
- Permite añadir a mano compras, ventas, dividendos, retenciones y gastos. Compras y ventas llevan títulos, precio y
  gastos; el resto, solo el importe, en positivo. Londres en peniques se escribe GBX.
- «Anular» quita una operación de las cuentas y la deja en la lista, tachada. Para corregir un dato, anula y vuelve a
  apuntarla.
- «Por revisar» señala lo que la aplicación no ha sabido interpretar. Compruébalo y pulsa «Revisada».
- Para hacerlo con varias a la vez, marca su casilla, o la de la cabecera para toda la página, y pulsa «Marcar como
  revisadas» o «Anular las seleccionadas» al pie de la lista. El filtro se conserva.

## Valores (/valores)
Cada valor con su metal, país, fase y proyectos. Se rellena solo con el catálogo, los análisis y el informe del
bróker. Lo que corrige la persona manda siempre.

### Corregir un dato
- «Solo falta esto» reúne lo que no se ha podido clasificar.
- Abre un valor para ver sus proyectos y su fuente. «Añadir un proyecto» suma otro y «Corregir» cambia uno; dentro,
  «Volver al dato del catálogo» deshace el cambio.
- Si la compañía reconocida no es la buena, elígela en la lista y pulsa «Cambiar».
- «Añadir precio» sirve para los fondos, la cartera privada y lo que ningún bróker actualiza.

## Importar (/importar)
Sube informes Flex de Interactive Brokers en XML o un CSV de otros bancos con la plantilla. Repetir un informe no
duplica operaciones. Aquí se crean las cuentas manuales.

### Interactive Brokers
- El informe Flex se crea en la web del bróker, en **Reporting** y **Flex Queries**, en formato XML. Si le falta un
  campo imprescindible, la importación se detiene y dice cuál.
- Si guardas la clave Flex y el número de consulta en Ajustes, no hace falta subir nada: basta con «Actualizar» en
  Cartera.

### DeGiro
- DeGiro no permite conectar la cuenta con otras aplicaciones. En su web se exportan en CSV **Transacciones** (desde
  la primera compra), **Estado de cuenta** y **Cartera**, y se suben juntos aquí. Repetirlos no duplica nada. Nunca
  se pide su usuario ni su contraseña.
- De DeGiro no se importa el saldo en efectivo. Los precios se actualizan al subir otra vez **Cartera**; si faltan o
  tienen más de 10 días, la línea de evolución de la cartera no dibuja esos días.

### Otros bancos
Escribe un nombre y pulsa «Crear cuenta». Luego apunta las operaciones una a una en Operaciones, o usa «Descarga la
plantilla», rellénala y sube el CSV. Si una línea tiene un error, no se importa nada y se dice cuál es.

## Cuadre (/cuadre)
Compara los títulos que salen de las operaciones con los que declara Interactive Brokers. Si no cuadran, suelen
faltar años: «Traer años anteriores» los descarga, y puede tardar varios minutos.

- Si Interactive Brokers ya no entrega nada anterior y sigue sin cuadrar, abre «Añadir la compra que falta» y escribe
  su fecha y su precio.
- Mientras un valor no cuadra, la cartera usa los títulos que declara el bróker, y su resultado total y sus impuestos
  pueden salir vacíos.

## Alertas (/alertas)
Avisos dentro de la aplicación, sin correos. Solo se revisan con la aplicación encendida.

### Qué avisa
- De serie: movimiento del 10 % en compañías propias o seguidas y del 3 % en el oro, compras y ventas de insiders,
  notas de prensa, caja para menos de 12 meses, una compañía con más del 20 % de la cartera y las búsquedas guardadas
  del screener.
- En «Crear una regla» se añaden las de precio, de movimiento y de peso. Más abajo se cambian, se silencian o se
  apagan.
- «No avisar más de esto» calla esa regla solo para esa compañía.

## Ajustes (/ajustes)
Idioma de las pantallas y de lo que escribe la IA, claves de las conexiones y consumo de la IA.

### Colores
- «Oscuro», «Claro», «Rock», que lleva los colores de la presentación, y «Como el sistema», que sigue el modo claro u
  oscuro del equipo. También se eligen en el desplegable de arriba.
- Se guardan en ese navegador. El informe de análisis en PDF sale siempre en claro.

### Conexiones y datos
- Residencia fiscal: país y, en España, zona. De ella depende «Fiscalidad».
- Conexiones, en tres grupos. Cada una dice dónde se consigue y su precio.
  - Proveedores de datos: SEC (gratis, un correo de contacto), EODHD y Finnhub (clave gratuita para uso personal),
    YouTube (clave gratuita de Google) y los canales de noticias, que ya vienen encendidos. En EODHD, «Probar Canadá» enseña con qué retraso llega el precio
    de Toronto durante la sesión; todavía no lo usa ninguna pantalla.
  - Brókers: Interactive Brokers (clave Flex, solo lectura) y DeGiro, que no lleva clave y se importa con archivos.
  - Conectores de IA: inteligencia artificial, de pago por uso y con clave de API. Una suscripción de chat no sirve.
- Las IA son una lista. La principal hace los análisis; con «Añadir una IA» se suman hasta diez para comparar. Pueden
  ser otro modelo del mismo proveedor, con la misma clave, u otro proveedor con la suya, que recibe los documentos.
  «Quitar de la lista» borra su clave y conserva sus análisis.
- Los cuadros de letras y colores junto a cada servicio son de esta aplicación, no logotipos oficiales.
- Una clave se escribe solo en Ajustes, nunca en el asistente. Una vez guardada no se vuelve a enseñar, y vale al
  momento, sin reiniciar. Cada cambio pide la contraseña.
- El gasto máximo por análisis se fija ahí. El consumo es lo que anota la aplicación, no la factura.

### Copias de seguridad
- Mientras la aplicación está encendida se guarda una copia al día, y otra antes de cada actualización del programa.
  Quedan las 14 últimas diarias y una por mes durante un año.
- Están en la carpeta **copias**, junto a la aplicación. Llevan la cartera sin cifrar, pero no las claves.
- Los documentos de los análisis van aparte, una sola vez, en la carpeta **documentos** de dentro. Si mueves las copias a
  otro sitio, llévala también.
- En el mismo ordenador no protegen de una avería o un robo: llévalas de vez en cuando a un disco externo cifrado.
- Para volver a una, abre el archivo **Restaurar.cmd**. Antes de cambiar nada guarda otra copia de lo que hay.
- En la aplicación para Windows están en `%LOCALAPPDATA%\Rock Vein\copias`. Para volver a una, o para traer una de Docker,
  cierra la aplicación y arrastra el archivo sobre **Restaurar copia.cmd**. Las claves hay que escribirlas otra vez.

### Conectar un servicio
1. Abre el servicio en «Conexiones y claves». «Dónde se consigue» explica cómo pedir la clave.
2. Pega la clave, escribe tu contraseña de la aplicación y pulsa «Guardar».
3. Si sale «Encendida», ya funciona. «Hay que revisarla» dice qué falla.

Solo la primera cuenta creada en la instalación ve y cambia las conexiones.

## El asistente [asistente]
Se abre con la roca de abajo a la derecha. Gris y quieta significa que no hay ninguna IA conectada: se conecta en
Ajustes. Contesta con esta guía y, si la persona lo deja marcado, con el análisis que tiene abierto. No ve la
cartera, los importes, los impuestos ni los demás análisis, y no puede cambiar nada ni buscar en Internet.

- Si hay varias IA, «Contesta» deja elegir cuál, y debajo dice a qué proveedor va la pregunta y cuánto suele costar.
- Al cambiar de IA, la nueva recibe también lo ya hablado; «Borrar conversación» lo evita.
- Con Claude se empieza por el modelo que lee documentos, más barato que el de los análisis.

## Privacidad [privacidad]
- La cartera, los importes y los impuestos se guardan en tu instalación. La aplicación no lleva publicidad ni mide lo
  que haces.
- La conexión con el bróker solo lee: no puede enviar órdenes.
- A la IA le llegan documentos públicos de la compañía que pides y tus ajustes de análisis, nunca la cartera. Si le pides
  situar proyectos en el mapa, recibe los nombres de tus compañías con proyectos sin situar, sin decir cuáles tienes. No
  escribas datos personales en tus instrucciones ni en una pregunta al asistente.
- Las descargas automáticas de la SEC, Finnhub y EODHD piden datos del catálogo sin mirar cuáles tienes, para no
  revelarlo. Al preparar un análisis, EODHD sí puede recibir el símbolo de esa compañía.
- Los canales de noticias se leen enteros, iguales para todos, y las compañías se buscan en tu equipo. Esas webs ven tu
  dirección de Internet, no qué compañías te interesan. Al abrir una noticia sí ven cuál abres.
- YouTube solo recibe algo cuando pulsas «Buscar vídeos»: el texto que ves, tus favoritos de esa compañía, tu clave y tu
  dirección de Internet. Google puede deducir así qué compañías te interesan, pero no si las tienes ni cuánto.
- «Ver en X», «Ver fuente» y los demás enlaces abren otras webs en tu navegador, y esas webs sí ven tu visita.

## Si algo no sale [problemas]
- **No hay línea en la gráfica de Cartera.** Hacen falta al menos dos informes completos de fechas distintas. Cada
  día que actualices se añade un punto.
- **El resultado total sale vacío.** Faltan operaciones antiguas. Tráelas en [Cuadre](/cuadre).
- **Un valor sale sin clasificar.** Complétalo en [Valores](/valores).
- **El precio de un fondo es antiguo.** Nadie lo actualiza por ti: ponlo en Valores con «Añadir precio».
- **Falta el precio o los insiders de una compañía.** Puede que solo cotice o publique en Canadá, Australia o Reino
  Unido, donde no hay una fuente gratuita. Una raya quiere decir que no hay dato, no que sea cero.
- **No llegan alertas.** Solo se revisan con la aplicación encendida, y en Windows con la ventana abierta, y nunca son más recientes que los datos.
- **La cartera no se actualiza sola.** Con la clave Flex guardada, se actualiza al arrancar y cada día a partir de las
  8:00, hora de Madrid. La aplicación tiene que estar encendida.
- **«Actualizar» falla.** La clave Flex caduca como mucho al año. Crea otra en la web de Interactive Brokers y
  cámbiala en [Ajustes](/ajustes).
- **Un análisis se ha parado.** Ábrelo y lee el motivo. Puede faltar saldo en el proveedor o haberse llegado al gasto
  máximo. «Continuar» sigue donde lo dejó.
- **No puedo entrar.** Tras diez contraseñas mal escritas hay que esperar hasta quince minutos. Todavía no hay forma
  de recuperar una contraseña olvidada desde la aplicación.

## Palabras que conviene conocer [palabras]
- **Insider:** directivo, consejero o gran accionista que declara lo que compra y vende de su propia compañía.
- **Dilución:** cuando una compañía emite acciones nuevas, cada una de las tuyas pasa a ser una parte menor.
- **Exploración, desarrollo, construcción y producción:** las fases de una mina, de buscar el metal a venderlo.
- **Ley:** cuánto metal hay en la roca, en gramos por tonelada o en porcentaje.
- **Recursos y reservas:** los recursos son el metal calculado con sondeos. Las reservas son la parte que un estudio
  demuestra que se puede extraer ganando dinero.
- **Meses de dinero:** cuánto dura la caja al ritmo de gasto de las últimas cuentas.
- **Valor en bolsa:** el precio de la acción por el número de acciones.
- **FIFO:** al vender, se cuenta que salen primero los títulos comprados antes.
- **TIR:** rentabilidad que tiene en cuenta cuánto dinero se aportó o se retiró, y cuándo.
- **SEC:** el supervisor de la bolsa de EE. UU. Publica gratis lo que declaran las compañías.
