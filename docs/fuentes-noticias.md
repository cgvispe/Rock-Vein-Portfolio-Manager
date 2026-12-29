# Fuentes de notas de prensa y movimientos de insiders

Revisado el 27 de diciembre de 2026. Solo está conectada la SEC, aprobada por el responsable ese día. Las demás necesitan su visto bueno.
Condiciones y precios cambian: compruébalos en los enlaces antes de construir nada.

| Fuente | Qué da | Condiciones | Conclusión |
|---|---|---|---|
| [SEC EDGAR](https://www.sec.gov/about/webmaster-frequently-asked-questions) (EE. UU.) | Notas de prensa que se presentan como 8-K o 6-K, e insiders en los formularios 3, 4 y 5 | Gratis. Permite acceso con programas y reutilizar lo publicado. Máximo 10 peticiones por segundo y hay que identificarse con un contacto | **Conectada** |
| SEDI (Canadá) | Insiders de todas las canadienses | Su web rechaza a los programas y no se han podido leer sus condiciones. No se intenta esquivar | Descartada |
| [TMX, fichero de insiders](https://www.tmxwebstore.com/products/canadian-insider-transaction-feed) (Canadá) | Los datos de insiders de Canadá en ficheros diarios de todo el mercado | De pago, precio solo con cuenta. Prohíbe redistribuir sin permiso escrito | Para más adelante |
| [ASX ComNews](https://asxonline.com/content/dam/asxonline/public/documents/asx-comnews-direct-internal-use.pdf) (Australia) | Anuncios, con los de participación de consejeros | De pago. Prohíbe guardarlos en una base de datos y pasarlos a terceros | Descartada |
| [RNS](https://www.lseg.com/content/dam/lseg/en_us/documents/rns/rns-information-licence-pricing-policy-guidelines-2027.pdf) (Reino Unido) | Anuncios y operaciones de directivos | Redistribuir con retraso, 18.500 GBP al año. El histórico no paga esa tarifa, pero exige contrato. Usarlo con un modelo de IA requiere permiso escrito | Descartada |
| [Archivo de la FCA](https://www.fca.org.uk/markets/primary-markets/regulatory-disclosures/national-storage-mechanism) (Reino Unido) | Información regulada, gratis y a mano | Prevé una interfaz de descarga masiva que todavía no es pública. Reutilización sin confirmar | Volver a mirar |
| [TMX Newsfile](https://feeds.newsfilecorp.com/industry/mining-metals) (Canadá) | Las diez últimas notas de minería, solo un extracto | No se han encontrado condiciones de uso del canal | Pedir permiso antes |
| [Insiders Trades](https://insiders-trades.com/pricing/) | Insiders de los cuatro países | 39 EUR al mes, en beta cerrada. Deja pedir países enteros. Prohíbe revender datos en bruto | Alternativa si abre |
| [MarketNewsAPI](https://marketnewsapi.com/about) | Notas de cinco agencias, entre ellas Newsfile y GlobeNewswire | Cuenta gratuita con 15 minutos de retraso, o 15 USD al mes. Solo uso personal; distribuir se negocia | No por ahora |
| [InsiderScreener](https://www.insiderscreener.com/en/api-pricing) | Insiders de los cuatro países (Australia en pruebas) | 49 USD al mes, solo uso interno; distribuir se negocia. [Deja pedir países enteros por fechas](https://www.insiderscreener.com/faq/api/how-to-retrieve-and-filter-insider-transactions-with-the-api) | No por ahora |

## Hasta dónde llega EDGAR

- Notas de prensa: compañías registradas en la SEC. En el catálogo, 69 de 173 cotizan en EE. UU.; es un
  máximo, porque algunas de mercados OTC pueden no presentar nada.
- Insiders: estadounidenses y, desde marzo de 2026, directivos de extranjeras registradas. Los de Canadá y
  Reino Unido [pueden quedar exentos](https://www.nortonrosefulbright.com/en/insights/publications/2026/03/sec-issues-order-exempting-directors-and-officers)
  si ya informan en su país. Australia no figura entre los exentos.
- El resto queda sin fuente automática: el usuario puede pegar la nota de prensa.

## Cómo se enciende

1. En «Ajustes», abre «SEC de EE. UU.» y escribe un correo tuyo. La SEC lo pide para avisar si algo va mal.
   Mejor uno que no sea el personal.
2. En «Seguimiento», pulsa «Actualizar noticias». La primera vez trae los últimos 30 días y puede tardar
   varios minutos. Después se actualiza al arrancar la aplicación, con lo demás.

Límites: una compañía que entra más tarde en el catálogo no recupera lo anterior. El titular se deduce del
texto y puede fallar: las portadas, los certificados y las cartas se quedan sin él. De los documentos largos se guarda el principio. Un formulario corregido (`4/A`) aparece
además del original.

## Cómo pedirlo sin revelar la cartera

1. Se descarga el índice diario de toda la SEC, que es igual para cualquiera.
2. De ese índice se bajan los documentos de todas las compañías del catálogo, no solo de las seguidas.
3. El cruce con la cartera y el seguimiento se hace en local. Una compañía añadida a mano no se consulta,
   y la aplicación lo dice.

La SEC ve la dirección de Internet y el contacto declarado. El contacto se escribe en «Ajustes» y conviene que
no sea el correo personal.

## Canadá, Australia y Reino Unido

No se ha encontrado una fuente oficial de estos países que permita, gratis, la descarga automática.
**El responsable eligió el 27/12/2026 solo enlaces oficiales**: cada ficha enlaza a SEDAR+, SEDI, ASX y RNS
(`cartera/links.py`) y las notas se pegan a mano en «Análisis». Lo que sigue no se ha contratado:

| País | Notas de prensa: MarketNewsAPI | Insiders: InsiderScreener |
|---|---|---|
| Canadá | Lee las agencias que usan las mineras canadienses | Sí |
| Reino Unido | [Nombra Londres](https://marketnewsapi.com/coverage), pero no dice que incluya RNS | Sí |
| Australia | Nombra Australia, pero no dice que incluya los anuncios de ASX | Sí, en pruebas |

- InsiderScreener deja pedir por país y fecha, sin decir qué compañías interesan. MarketNewsAPI parece
  permitirlo también; hay que confirmarlo. Los dos sabrían el correo y la forma de pago del titular.
- **Sin comprobar:** cuántas compañías del catálogo cubren y cómo obtienen permiso de SEDI, ASX o RNS.
  Hay que medirlo durante el primer mes, antes de depender de ellos.
- Los canales RSS de [GlobeNewswire](https://www.globenewswire.com/rss/list) y Newsfile son gratis, tienen
  secciones de minería y no revelan nada, pero no se han podido leer sus condiciones.
- **Al distribuir la aplicación**, cada usuario tendría que poner su propia clave o habría que firmar una licencia
  comercial. Los precios de arriba son para una persona.
