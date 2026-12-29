# Screener

La pantalla «Screener» enseña el catálogo entero en una tabla. Los filtros se combinan, se ordena por cualquier columna y
hay cuatro vistas: resumen, dinero y tamaño, señales y proyectos. El código está en `cartera/screener.py`.

No usa IA ni cuesta dinero. La pantalla no se conecta a nada: lee lo que ya descargan «Mercado», «Seguimiento» y los precios.
Lo que se filtra no sale del equipo. «Ideas» sigue siendo otra cosa: aplica reglas fijas y propone cinco.

## Decisiones

- **Un dato que falta no es un no.** Cada filtro responde sí, no o no se sabe. Las que no incumplen nada pero no tienen algún
  dato se cuentan aparte, con un enlace para verlas. Al ordenar van siempre al final. Nada se estima.
- **Metal, país y fase se piden al mismo proyecto.** «Cobre», «Chile» y «Construcción» busca una mina de cobre en obras en
  Chile, no una compañía que tenga cada cosa en un sitio distinto.
- **Todo se compara en dólares de EE. UU.**, al cambio del Banco Central Europeo. El precio se enseña en su divisa.
- **Las cuentas de más de 200 días** salen en gris y no cuentan en los filtros, salvo que se pida.
- **Los meses de dinero** solo salen si las cuentas declaran lo invertido en minas; sin eso, durarían menos de lo que parece.
- **El valor en bolsa** es el precio por las acciones de las últimas cuentas en la SEC. Falta en las que cotizan en Australia
  o Reino Unido y no en Canadá: su título en EE. UU. puede equivaler a varias acciones.
- **Lo que está en cartera** usa el precio de los informes del usuario si es más nuevo que el descargado.
- **La búsqueda entera va en la dirección**, así que se puede guardar en el navegador. Lo que no se reconoce se ignora.

- **Una búsqueda guardada recuerda quién cumplía** la última vez que se dio por vista, y dice quién entra y quién sale. Un
  cambio puede venir de la compañía o de un dato que faltaba y ha llegado: la pantalla lo avisa.

Con JavaScript solo se cambian los resultados; sin él, el formulario recarga la página. «Descargar en Excel» lleva todas las
columnas y la fecha de cada dato.

Cualquier compañía del catálogo tiene ficha en `/ficha/<clave>`, con el bloque «Datos clave». Si se tiene o se sigue, esa
dirección abre su ficha de siempre.

## Lo que no sabe

Lo mismo que [«Ideas»](ideas.md): no hay precio en directo de las que solo cotizan en Canadá, Australia o Reino Unido, ni caja o
insiders de quien no presenta cuentas en la SEC, ni deudas de nadie. La pantalla dice cuántas compañías tienen cada dato.

Las petroleras y los fabricantes de grafeno del catálogo salen sin puntos, porque las reglas de «Ideas» son para mineras.

`/comparar?c=clave&c=clave` pone hasta cinco compañías en columnas, con los mismos datos y la misma regla: lo que falta es
una raya. No señala una ganadora, porque más caja o menos acciones nuevas no bastan para decidir.

## Precio y dinero negociado

Con la clave gratuita de EODHD, `cartera/closes.py` da vueltas al catálogo mientras la aplicación está encendida. Cada consulta
trae un año de cierres de una compañía; se guardan el último, con su fecha, y el dinero negociado al día en tres meses.

- **Son 15 compañías al día**, así que una vuelta tarda unas tres semanas de uso diario. Un cierre de más de 45 días no se enseña.
- **No dice si hoy hay más volumen de lo normal**: para eso está el enlace de «Popularidad».
- **El orden no depende de lo que se tiene, se sigue o se busca.** Preguntar antes por unas revelaría cuáles interesan.
  Van primero las que no cotizan en EE. UU., que no tienen otra fuente, y después la más antigua.
- **Es de una sola bolsa**: la de EE. UU. si cotiza allí, y si no la TSX, la TSXV, la ASX o Londres. La CSE no está en EODHD.
- **Manda siempre el precio más nuevo.** Un cierre viejo no se compara con tu valoración, no puntúa en «Ideas» y no hace saltar
  avisos de precio. Sí cuenta en los filtros y en las búsquedas guardadas.
- **Si el plan no incluye una bolsa**, se comprueba con una compañía de EE. UU. que la clave vale y se deja un mes. La pantalla
  lo dice en «Qué datos hay y cuáles faltan».
- La clave es de uso personal: solo ve estos datos quien instaló la aplicación.

## Popularidad

La aplicación no la mide: ninguna red deja hacerlo gratis con un programa. Cada compañía lleva un enlace, «Ver en X», que abre los
mensajes más recientes con su símbolo. Para un símbolo con cifras busca el nombre. El mismo símbolo puede ser de otro valor.

«Volumen inusual hoy» abre la [lista de Junior Mining Stocks](https://juniorminingstocks.org/unusual-volume/): mineras de la
TSXV y la CSE que se negocian al menos el doble de lo habitual. Esa web es de EarthLabs, dueña de CEO.CA, que vive sobre todo
de la publicidad e invierte en el sector, así que sirve para mirar, no como opinión independiente. Solo se enlaza: sus
[condiciones](https://juniorminingstocks.org/terms/) no autorizan a un programa a leer su canal de noticias.
