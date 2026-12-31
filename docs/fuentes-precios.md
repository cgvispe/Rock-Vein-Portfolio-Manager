# Fuentes de precios estudiadas

Comparadas el 27 de diciembre de 2026. El 28, el responsable eligió conectar gold-api.com; el resto sigue sin conectar. La decisión es del responsable. Lo que no lleva enlace a la
propia fuente lo dice un tercero, y se indica.

## Acciones de Canadá, Australia y Reino Unido

141 de las 213 compañías del catálogo no cotizan en EE. UU. y hoy no tienen precio.

| Fuente | Cobertura | Retraso | Límite gratuito | Guardar y distribuir |
|---|---|---|---|---|
| [Twelve Data](https://twelvedata.com/exchanges) | Canadá y Londres desde el plan de pago Grow; Australia, con un suplemento aparte | Cierre del día en Canadá y Londres; 20 min en Australia | No incluye estas bolsas | El plan gratuito es solo para uso interno, [según terceros](https://www.stashgamma.com/stock-market-api-comparison) |
| [Alpha Vantage](https://www.alphavantage.co/documentation/) | Toronto, TSX Venture y Londres. Australia no aparece en lo que se pudo leer | Cierre del día | 25 consultas al día, según terceros: la lista entera tardaría una semana | [Uso personal y no comercial](https://alphavantage.co/terms_of_service). No habla de guardar |
| [EODHD gratis](https://eodhd.com/pricing) | Sus documentos se contradicen | Cierre; 15 min en su precio «en vivo» | 20 consultas al día | [Uso personal](https://eodhd.com/help/personal-use) |
| [EODHD de pago](https://eodhd.com/pricing) | Dice cubrir EE. UU., Europa y Australia; Canadá, por confirmar con un valor | Cierre. El precio «en vivo» va incluido, sin decir con qué retraso | 19,99 USD al mes. Deja pedir bolsas enteras de una vez, así que no revela valores | Uso personal; distribuir exige un contrato comercial |
| [Interactive Brokers](https://www.interactivebrokers.com/en/pricing/research-news-marketdata.php) | Las tres | 15 min en Toronto y Londres, 20 en Australia | Datos con retraso para clientes, donde los hay | **Descartado por seguridad**: exige un programa local con [inicio de sesión diario](https://fincodelabs.com/en/blog/interactive-brokers-api-key) y ese acceso también sirve para operar |

Yahoo, Google Finance, SEDAR+ y CEO.CA quedan fuera porque sus condiciones prohíben la descarga automática.

**No hay una fuente gratuita y permitida que dé precio en directo de estas tres bolsas.**

El 28 de diciembre el responsable eligió la vuelta al catálogo con el plan gratuito de EODHD: un cierre con su fecha y el dinero
que se negocia de normal, cada tres semanas. Está en [el screener](screener.md#precio-y-dinero-negociado).

La recomendación anterior, en dos pasos:

1. Comprobar gratis si EODHD cubre las tres, con la clave que ya está aprobada: en «Ajustes», abrir «EODHD» y pulsar
   «Comprobar». Pregunta por cinco compañías conocidas, siempre las mismas, y dice qué bolsas cubre el plan.
2. Si las cubre, el plan de 19,99 USD al mes es la única opción estudiada que daría el cierre diario de todo el
   catálogo sin revelar qué valores interesan. Si no, mejor seguir sin precio que con uno de hace una semana.

## Canadá durante la sesión

Comparado el 31 de diciembre de 2026. El responsable eligió probar EODHD con la clave gratuita antes de pagar nada.

| Fuente | TSX, TSXV y CSE | Retraso | Coste al mes | Condiciones |
|---|---|---|---|---|
| [EODHD](https://eodhd.com/financial-apis/live-realtime-stocks-api) | [Las dos primeras](https://eodhd.com/list-of-stock-markets) | 15 a 20 min. Su documentación no nombra Toronto | 19,99 USD. Una consulta por valor y 100.000 al día: cabe el catálogo canadiense entero cada 5 minutos, sin revelar valores | [Uso personal](https://eodhd.com/help/personal-use), [permite guardar](https://eodhd.com/help/storage) |
| [Interactive Brokers](https://www.interactivebrokers.com/en/pricing/research-news-marketdata.php) | Las tres | En directo; 15 min gratis en TSX y TSXV | 9 CAD, 9 CAD y 2,50 USD | [Programa local con sesión iniciada](https://www.interactivebrokers.com/support/faq/articles/web-api-56690616). Trae [activado un modo de solo lectura](https://interactivebrokers.github.io/tws-api/initial_setup.html) |
| [FMP](https://site.financialmodelingprep.com/api/pricing-md) | Canadá, sin detallar bolsas | Dice tiempo real | 69 USD | Uso personal |
| [Twelve Data](https://twelvedata.com/exchanges?country=Canada) | Las tres | Solo el cierre | De pago | Uso personal |
| Símbolo OTC con Finnhub | Según la compañía | Sin confirmar | 0 | Muchas se negocian poco: el precio puede ser viejo |

La prueba está en «Ajustes», «EODHD», «Probar Canadá»: enseña el precio, el volumen y los minutos de retraso.

## Oro, plata, platino y cobre

| Fuente | Metales | Retraso | Límite gratuito | Guardar y distribuir |
|---|---|---|---|---|
| [gold-api.com](https://gold-api.com/faqs) | Oro, plata, platino, paladio y cobre | Se renueva cada 30 segundos | 6 consultas por segundo, [sin clave](https://goldprice.dev/comparison/gold-api-com-review) ni cuenta | [Permite el uso comercial](https://gold-api.com/terms). No habla de guardar ni dice qué empresa hay detrás |
| [goldprice.dev](https://goldprice.dev/comparison/best-free-gold-price-api) | Los mismos | 15 minutos | 5.000 consultas al mes | Permite el uso comercial, no revender los datos |
| [MetalCharts](https://metalcharts.org/free-metals-api) | 13, con níquel, litio y uranio | No lo dice | 200 consultas al mes, con cuenta | [Permite guardar](https://metalcharts.org/api-terms) y el uso comercial, con un enlace a su web |

**Recomendación: gold-api.com.** Es la única sin cuenta ni clave: solo vería la dirección de Internet y que se piden
cinco metales, siempre los mismos. Como no dice quién la lleva, su oro se compararía cada día con el del Banco Nacional
de Polonia, que ya se usa, y se avisaría si se separan. Para distribuir la aplicación habría que preguntar si se pueden
guardar los datos.

## Bolsas de metales

Estudiadas el 31 de diciembre de 2026. Ninguna permite descargar sus precios con un programa y repartirlos gratis.

| Fuente | Qué impide usarla |
|---|---|
| LME | Prohíbe la descarga automática. Distribuir cuesta 26.000 USD al año, o 4.000 una vez con el dato del día siguiente |
| SHFE | Exige contrato, aunque la licencia con retraso está exenta de pago por ahora |
| COMEX y NYMEX (CME) | Su web es de uso personal y sin programas |
| LBMA y LPPM | Licencia de ICE |
| SGX | Exige contrato |
| DCE y GFEX | Sus webs no se pudieron abrir |
| Metals.Dev | LBMA y LME, de pago desde el 1 de enero de 2027. Quedan 9 metales al contado y 100 consultas al mes: sirve de reserva |
| Twelve Data | El plan gratuito no incluye materias primas |
| FMP | El plan gratuito solo da 4 símbolos |
| FRED | Prohíbe guardar los datos |

El responsable eligió el boletín de Cochilco y las posiciones de la CFTC, con un reloj propio. Detalle en
[mercado.md](mercado.md#bolsas-de-metales).

## Petróleo y gas

| Fuente | Qué da | Retraso | Condiciones |
|---|---|---|---|
| Banco Mundial, ya aprobado | Brent y gas de Europa y EE. UU., media mensual | Un mes | CC BY 4.0 salvo datos de terceros |
| Fondos USO, BNO y UNG, con Finnhub, ya aprobado | Variación del día del petróleo y del gas de EE. UU. | El de Finnhub | Uso personal. No hay un fondo equivalente para el gas europeo en la lista |
| [EIA](https://www.eia.gov/opendata/) | Petróleo y gas de EE. UU., diario | Se publica cada semana, [según terceros](https://www.oilpriceapi.com/blog/free-commodity-price-api) | Clave gratuita con registro. [Permite analizar y mostrar](https://www.eia.gov/opendata/terms-of-service.php), pero sus precios [son de Refinitiv y otros](https://www.eia.gov/todayinenergy/prices.php) |
| [ACER](https://acer.europa.eu/gas/lng-price-assessment) | Precio oficial del gas licuado que llega a Europa, diario | El mismo día, por la tarde | No se encontró permiso de reutilización |
| [OilPriceAPI](https://www.oilpriceapi.com/blog/free-commodity-price-api) | Brent, WTI y gas europeo | Varias veces por hora | 50 consultas al día, con cuenta. Condiciones sin revisar |

**Recomendación: no conectar nada más por ahora.** El movimiento del día lo dan los fondos y la tendencia, el Banco
Mundial. Si hace falta el gas europeo a diario, la candidata es OilPriceAPI, después de leer sus condiciones.
