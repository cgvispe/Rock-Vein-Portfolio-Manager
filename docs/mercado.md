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
| Plata, cobre, platino, níquel, estaño, petróleo Brent y gas de Europa y EE. UU. Los tres últimos sirven también para valorar petroleras | [Banco Mundial](https://www.worldbank.org/en/research/commodity-markets) | Mensual | CC BY 4.0 salvo datos de terceros. **El archivo cita a Bloomberg y a la bolsa de Londres: hay que preguntar antes de distribuir** |
| Bolsas de Canadá, EE. UU., Australia y Reino Unido | [OCDE](https://www.oecd.org/en/data/indicators/share-prices.html) | Mensual | Permite el uso comercial salvo datos de terceros. **Por comprobar antes de distribuir** |
| Divisas | Banco Central Europeo, ya en uso | Diaria | Reutilización libre citando la fuente |

FRED se descartó porque prohíbe guardar los datos, y el Fondo Monetario Internacional porque prohíbe la
descarga automática masiva.

No hay fuente para uranio, litio y tierras raras, ni para índices diarios de mineras.

## Metales en directo

Oro, plata, platino, paladio y cobre salen de [gold-api.com](https://gold-api.com/faqs), que el responsable aprobó el 28 de
diciembre de 2026 (`cartera/metals.py`). No necesita clave, permite el uso comercial y pide no consultar más de una
vez cada 30 segundos: se hace cada minuto, y cada hora en fin de semana. Se piden siempre los mismos cinco.

- **Fiabilidad**: la fuente no dice quién la lleva. El oro se compara con el del Banco Nacional de Polonia y se avisa
  si se separan más de un 5 %. Un metal que valga más del doble o menos de la mitad que su último dato oficial no se
  enseña; así se detecta también que el cobre deje de venir en dólares por libra. El paladio no tiene con qué
  compararse.
- **Variación**: la fuente no da el cierre anterior. Se usa el último precio que la aplicación guardó en la sesión
  anterior, que termina a las 17:00 de Nueva York, y se enseña su hora. Si la aplicación estuvo apagada, será de antes.
- **La hora** es la que da la fuente: cuándo renovó el precio.
- **Qué se guarda**: por cada metal, ese precio y el de la sesión anterior. Sus [condiciones](https://gold-api.com/terms)
  no hablan de guardar datos: hay que preguntarlo antes de distribuir la aplicación.

## En directo

La parte de arriba, «Ahora mismo», enseña precios de EE. UU. que se renuevan solos. Salen de Finnhub, la fuente
que el responsable ya había aprobado para «Ideas», y necesita su clave en Ajustes. Solo los ve quien puso la clave,
porque el plan gratuito es de uso personal.

- **Qué se pide**: siempre la misma lista entera, las compañías del catálogo que cotizan en EE. UU. y 19 fondos
  (`cartera/funds.py`). Nunca depende de la cartera, del seguimiento ni de la pantalla abierta.
- **Cada cuánto**: el plan gratuito admite 60 consultas por minuto, así que dar la vuelta a la lista lleva unos dos
  minutos. Con la bolsa abierta, una vuelta empieza 30 segundos después de la anterior; tras el cierre se hace una
  más, y luego nada hasta el día siguiente. Si no llega nada nuevo (festivo o avería) se espera 15 minutos.
  Decide `prices.keep_fresh`.
- **Quién lo pone en marcha**: las pantallas abiertas y a la vista, que preguntan a la propia aplicación cada 30
  segundos (`static/vivo.js`), y la revisión de las [alertas](alertas.md), cada minuto mientras la aplicación está
  encendida, aunque no haya ninguna pantalla abierta.
- **Hora y retraso**: cada precio lleva la hora de su última operación en la bolsa. El retraso de la fuente se mide
  con el dato más reciente de la última vuelta: los fondos grandes cambian de manos cada segundo. Que un valor
  pequeño diga «hace 25 min» suele significar que nadie lo ha comprado desde entonces.
- **Los fondos** sirven para seguir metales, energía y bolsas por su variación del día. Su precio no es el del metal,
  y los que usan contratos de futuros se separan de él con los meses.

Sin comprobar con una clave real: que la cuenta gratuita dé precios sin retraso y que incluya los 19 fondos. Lo dicen
terceros, no una página oficial que se haya podido leer, y sobre los fondos no coinciden. La pantalla lo aclara sola:
enseña el retraso medido y solo los fondos que llegan.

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
