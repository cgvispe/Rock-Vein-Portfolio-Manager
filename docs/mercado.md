# Pulso del mercado

La pantalla «Mercado» describe hacia dónde van los precios que más afectan a las mineras y qué ha hecho
cada valor de la cartera. No predice ni recomienda.

## Fuentes

Las aprobó el responsable el 27 de diciembre de 2026. Todas son oficiales, gratuitas y sin clave. La petición es
igual para todos los usuarios, así que ninguna conoce la cartera; sí ven la dirección de Internet.

| Dato | Fuente | Frecuencia | Uso al distribuir la aplicación |
|---|---|---|---|
| Oro | [Banco Nacional de Polonia](https://api.nbp.pl/en.html), en eslotis por gramo, pasado a dólares con el BCE | Diaria | Permite reutilizarlo citando fuente y fecha. No menciona el uso comercial |
| Tipos a 10 años, normal y real | [Tesoro de EE. UU.](https://home.treasury.gov/treasury-daily-interest-rate-xml-feed) | Diaria | No se encontraron condiciones escritas |
| Dólar, índice amplio | [Reserva Federal, informe H.10](https://www.federalreserve.gov/releases/h10/) | Diaria, publicada cada semana | Dominio público, citando la fuente |
| Plata, cobre, platino, níquel, estaño, aluminio, zinc, plomo, mineral de hierro, carbón australiano, petróleo Brent y gas de Europa y EE. UU. Los tres últimos sirven también para valorar petroleras | [Banco Mundial](https://www.worldbank.org/en/research/commodity-markets) | Mensual | CC BY 4.0 salvo datos de terceros. **El archivo cita a Bloomberg y a la bolsa de Londres: hay que preguntar antes de distribuir** |
| Bolsas de Canadá, EE. UU., Australia y Reino Unido | [OCDE](https://www.oecd.org/en/data/indicators/share-prices.html) | Mensual | Permite el uso comercial salvo datos de terceros. **Por comprobar antes de distribuir** |
| Cierre al contado de seis metales en Londres, carbonato de litio e inventarios de cobre de LME, COMEX y SHFE | [Cochilco, boletín «La Rueda»](https://www.cochilco.cl/web/la-rueda-diaria/), aprobado el 31 de diciembre de 2026 | Diaria; el litio y Shanghái, semanal | Permite reproducir citando la fuente. **Los precios se los facilita LSEG: hay que preguntar antes de distribuir** |
| Posiciones de los fondos en oro, plata, cobre, platino, paladio y litio | [CFTC](https://publicreporting.cftc.gov/), aprobada el 31 de diciembre de 2026 | Semanal | Dominio público |
| Divisas | Banco Central Europeo, ya en uso | Diaria | Reutilización libre citando la fuente |

FRED se descartó porque prohíbe guardar los datos, y el Fondo Monetario Internacional porque prohíbe la
descarga automática masiva.

No hay fuente para uranio y tierras raras, ni para índices diarios de mineras.

## Bolsas de metales

**Reloj** (`cartera/venues.py`, `static/reloj.js`). No pide nada a nadie: los horarios y los festivos están escritos en el
código, con la hora local de cada bolsa, y el navegador solo resta. `KNOWN` dice hasta cuándo se han revisado; pasado ese
día la pantalla avisa. **Cada diciembre hay que añadir los del año siguiente.**

| Bolsa | De dónde salen los festivos de 2027 |
|---|---|
| LME | Aviso 26/231 de la propia bolsa |
| SHFE | [Calendario de la bolsa](https://www.shfe.com.cn/eng/CircularNews/Circular/202612/t20261218_834544.html). Antes de un festivo no hay sesión de noche |
| Subastas de Londres | [Calendario de ICE](https://www.ice.com/publicdocs/Gold_Holiday_Calendar_2027.pdf). Su texto no distingue bien mañana y tarde: se ha entendido que en Nochevieja no hay subastas de tarde |
| COMEX y NYMEX | Webs de terceros. No coinciden en el cierre del 18 de junio (13:00 o 14:30); se usa el más temprano |
| DCE, GFEX y SGX | Webs de terceros: las oficiales no se pudieron abrir |

El 24 y el 31 de diciembre no se pudo confirmar el horario de LME y SGX, y la pantalla lo dice.

**Boletín de Cochilco** (`cartera/cochilco.py`). Es un PDF. Se descargan solo los que faltan, hasta 20. Cada cifra se comprueba antes
de guardarla: el precio por tonelada con el de la libra, el inventario con su variación y la fecha con la del nombre del
archivo. Si algo no cuadra, ese boletín se descarta entero y se avisa. Los festivos de Londres solo trae inventarios y litio.
Sale hacia las 14:20 de Madrid, así que la actualización de las 8:00 trae el del día anterior.

**Posiciones de la CFTC** (`cartera/cftc.py`). Son los contratos del grupo «managed money», los fondos que gestionan dinero
ajeno. La primera vez se pide un año; después, el último mes. `cartera/bourses.py` calcula la diferencia, su parte del
total de contratos y dónde cae entre el mínimo y el máximo del último año.

Las bolsas y agencias que se descartaron están en [fuentes-precios.md](fuentes-precios.md#bolsas-de-metales).

## Metales en directo

Oro, plata, platino, paladio y cobre salen de [gold-api.com](https://gold-api.com/faqs), que el responsable aprobó el 28 de
diciembre de 2026 (`cartera/metals.py`). No necesita clave, permite el uso comercial y pide no consultar más de una
vez cada 30 segundos: se hace a ese ritmo con la pantalla abierta, cada minuto sin ella y cada hora en fin de semana.
Se piden siempre los mismos cinco.

- **Fiabilidad**: la fuente no dice quién la lleva. El oro se compara con el del Banco Nacional de Polonia y se avisa
  si se separan más de un 5 %. Un metal que valga más del doble o menos de la mitad que su último dato oficial no se
  enseña; así se detecta también que el cobre deje de venir en dólares por libra. El paladio no tiene con qué
  compararse.
- **Variación**: la fuente no da el cierre anterior. Se usa el último precio que la aplicación guardó en la sesión
  anterior, que termina a las 17:00 de Nueva York, y se enseña su hora. Si la aplicación estuvo apagada, será de antes.
- **La hora** es la que da la fuente: cuándo renovó el precio.
- **Qué se guarda**: por cada metal, ese precio, el de la sesión anterior y el recorrido de cinco días. Sus [condiciones](https://gold-api.com/terms)
  no hablan de guardar datos: hay que preguntarlo antes de distribuir la aplicación.

## En directo

La parte de arriba junta metales, fondos, las compañías propias y el catálogo de EE. UU. en una sola pantalla que se
renueva sola (`static/directo.js`). Cada cambio es un precio real recibido, con su hora: si no llega ninguno, nada se
mueve. Los precios de EE. UU. salen de Finnhub, la fuente
que el responsable ya había aprobado para «Ideas», y necesita su clave en Ajustes. Solo los ve quien puso la clave,
porque el plan gratuito es de uso personal.

- **Qué se pide**: siempre la misma lista entera, las compañías del catálogo que cotizan en EE. UU. y 19 fondos
  (`cartera/funds.py`). Nunca depende de la cartera, del seguimiento ni de la pantalla abierta.
- **Canal continuo** (`cartera/stream.py`): con la bolsa abierta, Finnhub envía cada operación de 50 valores en cuanto
  se cruza. El límite del plan gratuito es ese según terceros; otros dicen 30, y por eso la lista va por orden de interés. Es fija e
  igual para todos: diez fondos, grandes mineras y, al final, el resto. Se escribe una vez por segundo. Si se
  corta, se espera 5 segundos, luego el doble cada vez, hasta 15 minutos, y mientras tanto siguen las vueltas.
- **Vueltas** (`cartera/prices.py`): dan el cierre anterior, que el canal no trae, y el precio de los demás. El plan
  gratuito admite 60 consultas por minuto: la lista entera lleva unos dos minutos y, con el canal en marcha, menos de
  uno, porque lo que ya llega solo no se pregunta. Con la bolsa abierta, una empieza 30 segundos después de la anterior; tras el cierre
  se hace una más. Si no llega nada nuevo (festivo o avería) se espera 15 minutos.
- **Precios sueltos**: una operación que se aparte más de un 5 % de la anterior no se cree hasta que otra la confirma.
  Las de fuera del horario normal no se usan.
- **Quién lo pone en marcha**: las pantallas abiertas y a la vista, que preguntan a la propia aplicación cada 2 segundos
  con el canal en marcha y cada 5 sin él, y la revisión de las [alertas](alertas.md), cada minuto mientras la aplicación
  está encendida, aunque no haya ninguna pantalla abierta.
- **Recorrido** (`cartera/trail.py`, tabla `price_points`): el último precio de cada minuto, durante cinco días, para
  las gráficas. Un minuto sin operaciones no tiene punto y un hueco de más de 15 minutos no se une. Las condiciones de
  Finnhub no se han podido leer con un programa: hay que mirar si limitan guardar datos antes de distribuir la aplicación.
- **Hora y retraso**: cada precio lleva la hora de su última operación en la bolsa. El retraso de la fuente se mide
  con el dato más reciente de la última vuelta: los fondos grandes cambian de manos cada segundo. Que un valor
  pequeño diga «hace 25 min» suele significar que nadie lo ha comprado desde entonces.
- **Los fondos** sirven para seguir metales, energía y bolsas por su variación del día. Su precio no es el del metal,
  y los que usan contratos de futuros se separan de él con los meses.

Sin comprobar con una clave real: que la cuenta gratuita dé precios sin retraso, que incluya los 19 fondos y cuántos
valores admite el canal. Lo dicen
terceros, no una página oficial que se haya podido leer, y sobre los fondos no coinciden. La pantalla lo aclara sola:
enseña el retraso medido, cuántos valores llegan en continuo y solo los fondos con precio.

**Tus valores en la sesión** (`/sesion`, `cartera/mine.py`, `static/sesion.js`) usa esos mismos precios. La página lleva qué
valores son de la persona y los cruza en el navegador con la respuesta de `/mercado/directo`, que es igual para todos: a
Finnhub no le llega nada nuevo. La variación del conjunto pondera cada acción por su peso; el importe usa los títulos
y el último cambio del BCE. No suma las compañías australianas y británicas, porque su título de EE. UU. puede equivaler a
varias acciones. Con los importes ocultos, la página no lleva los títulos.

Otra pantalla puede enseñar un precio que se actualice solo: `data-vivo="clave de la compañía"` y, dentro,
`data-campo="precio"`, `"cambio"` u `"hora"`, con `vivo.js` cargado.

Para otros mercados, ver la comparación de [fuentes de precios](fuentes-precios.md).

## Descarga

`market_sources.py` se ejecuta con la actualización diaria y con el botón «Actualizar», después de la
cartera. Cada fuente va por separado: si una falla, las demás siguen y la pantalla avisa de lo que falta
o se ha quedado antiguo. La primera vez trae cuatro años y puede tardar medio minuto; después, solo lo
nuevo. Los meses se vuelven a pedir enteros porque los organismos los corrigen. Abrir la pantalla no
descarga ninguno de estos datos.

Antes de guardar se comprueba el nombre y la unidad de cada columna de metales. Si cambian, se prefiere
quedarse sin dato.

## Cálculos

Están en `technical.py` y sirven para cualquier serie.

- **Medias**: 50 y 200 sesiones. Con datos mensuales, 3 y 10 meses.
- **Tendencia**: alcista si el último dato y la media corta superan a la larga; bajista si los dos están por
  debajo; sin dirección si no coinciden.
- **Impulso**: variación en 1, 3, 6 y 12 meses. Los tipos de interés se comparan en puntos.
- **RSI**: el de Wilder, con 14 sesiones. Exige 60 seguidas, porque con menos depende de dónde se empiece.
- **Máximo y mínimo**: de cierre, del último año completo.

Si faltan sesiones por medio, la cifra queda vacía. Por eso muchos valores no tendrán tendencia al
principio: solo se guardan los precios que llegan en los informes de Interactive Brokers.

«A favor» o «en contra» es la relación habitual: metal que sube, dólar y tipos que bajan, moneda local
que baja y bolsas que suben favorecen a las mineras. No siempre se cumple.
