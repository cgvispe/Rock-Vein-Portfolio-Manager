# Buscador de ideas

La pantalla «Ideas» repasa el catálogo y trae unas pocas compañías para mirar. Es un filtro para decidir
por dónde empezar, no una recomendación de compra. No usa IA, no cuesta dinero y no se conecta a nada:
lee lo que ya descargan «Mercado», «Seguimiento» y el botón «Actualizar cotizaciones».

## Reglas (versión 3)

| Qué se mira | Puntos | Por qué |
|---|---|---|
| Proyecto en construcción / en desarrollo | +2 / +1 | Cuanto más cerca de producir, menos riesgo queda por delante |
| No consta ninguna mina en producción | +1 | El proyecto puede cambiar la compañía entera. No se da si falta la fase de algún otro proyecto |
| Tiene menos de la mitad del proyecto | −1 | No lo controla |
| Tendencia del metal principal | +2 / 0 / −2 | Es lo que vende |
| Moneda del país del proyecto | +1 si baja, −1 si sube | Abarata o encarece los costes |
| Compras de insiders en mercado, 90 días | +2 con dos o más personas, +1 con una | Ponen su dinero. Las compras programadas no cuentan y las ventas no restan, porque se vende por muchos motivos |
| Nota de prensa, 60 días | +1 avance, −1 ampliación de capital, −1 problema | Se reconoce por palabras del titular en inglés, así que puede fallar |
| Caja, según las cuentas en la SEC | +1 si genera dinero o le llega para 24 meses, −1 si no le llega para 12 | Quien se queda sin dinero emite acciones. El ritmo es el del último periodo que cierra en la fecha de la caja, llevado a un año, con la inversión en minas. Con cuentas de más de 200 días se enseña sin puntuar, y sin dato de inversión no suma |
| Acciones emitidas, según la SEC | −1 si crecen un 15 % o más en un año | Cada acción representa menos compañía. Un cambio enorme no puntúa: suele ser un desdoblamiento o una fusión |
| Caja frente al valor en bolsa | +1 si es el 25 % o más | Se paga menos por los proyectos. No descuenta deudas |

El metal y el país son los del proyecto más cerca de producir. Si no hay ninguno en construcción o
desarrollo, los que más se repiten.

- Para salir hace falta un motivo propio: un proyecto en marcha, compras de insiders o un avance. El
  viento del mercado no basta. Tampoco salen las que suman cero o menos.
- Desde 4 puntos se dice que los motivos son suficientes. Por debajo se enseñan como las más cercanas.
- Salen cinco como mucho, dos por metal salvo que se filtre por uno. A igualdad de puntos van antes las
  que tienen menos proyectos, y la pantalla dice cuántas se han quedado fuera empatadas.
- Las compañías que se tienen o se siguen no salen, salvo que se pida. Ese cruce se hace en local.

**Los puntos son un criterio razonado, no comprobado con datos.** No hay detrás ninguna prueba histórica.

## Lo que no sabe

- Cotización de las que no cotizan en EE. UU. (ver «Cotización»).
- Si una acción está barata: ni la cotización ni la caja valoran sus minas. Si hay un análisis guardado, enseña su valor
  base, sin puntuar.
- Caja y acciones de quien no presenta cuentas en la SEC. Muchas extranjeras lo hacen solo una vez al año.
- Deuda y créditos sin usar. Una mina en obras suele pagarse con préstamos, y ahí el −1 de caja exagera.
- Las cuentas trimestrales de casi todas las extranjeras, que van a la SEC sin etiquetas. El 27/12/2026, de 91 compañías
  del catálogo registradas en la SEC, 64 tenían una caja legible de los últimos 550 días y solo 19, de los últimos 200.
- Precio de uranio, litio, tierras raras y otros. Esas compañías salen aparte, porque sin lo que más pesa
  su puntuación no se puede comparar.
- Noticias e insiders de quien no publica en la SEC. Se enlazan los registros de su país.

Un dato que falta no suma ni resta, y se dice en cada idea. Un dato de mercado antiguo cuenta como no
mirado. Aun así queda un sesgo: de las que publican en la SEC se saben más cosas, buenas y malas.

## Cotización

Sale de [Finnhub](https://finnhub.io/), elegido por el responsable el 27/12/2026, y solo de EE. UU. (`cartera/prices.py`). Está
apagada hasta escribir la clave:

1. Lee las [condiciones](https://finnhub.io/terms-of-service): el plan gratuito es para uso personal, y no se ha podido
   comprobar qué dicen de guardar datos. La aplicación guarda solo el último precio de cada compañía, y el que aparece en
   una búsqueda guardada.
2. Crea la cuenta gratuita y copia la clave.
3. En «Ajustes», abre «Finnhub» y escribe la clave. No la pegues en un chat ni en un correo.
4. Abre «Ideas» y pulsa «Actualizar cotizaciones». Tarda unos dos minutos. Con «Mercado» abierto y la bolsa en marcha se
   descargan solas.
   Después, repite la búsqueda: la que estaba en pantalla no cambia. «Verlos en el screener» los enseña todos.

- Solo la ve quien la guardó en «Ajustes» o, si está en `.env`, el usuario de `AI_USER_EMAIL` o `FLEX_USER_EMAIL`; si el correo no coincide, la pantalla lo dice. Para distribuir la aplicación, cada persona necesitará su
  clave o hará falta un contrato.
- El valor en bolsa es el precio por las acciones de las últimas cuentas en la SEC. No se calcula en las que cotizan en Australia
  o Reino Unido y no en Canadá, porque su título en EE. UU. puede equivaler a varias acciones.
- Yahoo Finance no es una fuente: sus [condiciones](https://legal.yahoo.com/xw/en/yahoo/terms/otos/index.html) prohíben
  recoger datos por medios automáticos. Cada idea solo lo enlaza. En Canadá hace falta saber la bolsa, que sale de la lista de
  símbolos; si no consta, el enlace abre el buscador de Yahoo.
- CEO.CA tampoco: sus [condiciones](https://ceo.ca/terms-of-use) prohíben los programas y copiar su contenido. Las compañías que
  cotizan en Canadá llevan un enlace en cada idea y en su ficha. Es un foro: sus comentarios no están comprobados.
- Para otro mercado se añade una fuente a `SOURCES`, después de que el responsable la apruebe.

## Medir si acierta

Cada búsqueda guarda la fecha, la versión de las reglas, el estado del mercado y los puntos de **todas** las
compañías, no solo de las elegidas. Así se podrá comparar a las elegidas con el resto. Repetir la misma
búsqueda el mismo día no añade otra. Al cambiar una regla hay que subir `RULES` en `cartera/ideas.py`: los
resultados de reglas distintas no se mezclan.

Falta para medirlo un historial de cotizaciones de todos los mercados. Cuando lo haya, hay que contar también las compañías que
hayan dejado de cotizar, y esperar a tener bastantes búsquedas: con unas pocas, acertar es suerte.

## De la idea al análisis

«Seguir» la añade a «Seguimiento». «Preparar análisis con IA» abre el formulario de «Análisis» con la
compañía; allí se ve el coste máximo antes de enviar nada.
