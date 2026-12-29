# DeGiro

Revisado el 28 de diciembre de 2026.

DeGiro [no ofrece una API](https://www.degiro.com/uk/helpdesk/trading-platform/does-degiro-offer-api) ni deja
conectar la cuenta con otra aplicación, y
[no admite programas de terceros](https://www.degiro.com/uk/helpdesk/trading-platform/can-i-automate-trades-or-use-trading-bots-degiro)
que se conecten a ella. Las bibliotecas y los agregadores que dicen hacerlo piden el usuario y la contraseña:
no se usan. Se importan los CSV que cada persona descarga, y se leen en local.

| Archivo | Qué se guarda |
|---|---|
| Transacciones | Compras, ventas y desdoblamientos, con sus costes |
| Estado de cuenta | Dividendos, retenciones, intereses, conectividad con mercados y otras comisiones. En español o inglés |
| Cartera | El precio de cierre de cada valor, con la fecha que se elige en pantalla porque el archivo no la dice. Sus títulos se comparan con los apuntes |

## Reglas

- La cuenta «DeGiro» se crea sola, es manual y no lleva saldo: ingresos, retiradas y cambios de divisa se ignoran.
- Repetir un archivo no duplica nada. Cada apunte se identifica por fecha, hora, ISIN, títulos, precio y
  divisa, que no dependen del idioma. Si el importe cambia, se marca para revisar y no se sobrescribe.
- Los peniques (GBX) se guardan en libras.
- Los costes van en euros. Si el valor cotiza en otra divisa son un apunte aparte, que «Fiscalidad» suma a la
  operación como hace con Interactive Brokers. Incluyen la comisión AutoFX.
- Dos filas sin orden, bolsa ni costes, a la misma hora y del mismo valor, son un desdoblamiento: no es una venta.
  Las demás filas así se guardan como compra o venta y se marcan para revisar.
- Si títulos por precio no da el valor local, la fila es de un bono, una opción u otro derivado y no se importa.
- Lo que no se reconoce se cuenta con su número de línea.
- El símbolo se toma del catálogo si el nombre coincide. Si no, es el ISIN.
- La bolsa solo se guarda si consta en `EXCHANGES` de `cartera/degiro.py`. Sin ella, «Fiscalidad» aplica el plazo
  de recompra de un año.

## Límites

- El precio es el del último archivo de Cartera: hay que subirlo otra vez para actualizarlo.
- La evolución de «Cartera» solo dibuja los días en que se puede valorar todo. Con un valor de DeGiro sin precio de
  entonces, o con uno de hace más de 10 días, ese día no sale en la línea, como con cualquier cuenta manual.

## Sin comprobar

El formato sale de cabeceras y ejemplos publicados por otros proyectos, no de una descarga propia. Los archivos
de `tests/fixtures/degiro` son inventados. No subas uno real al repositorio ni a una conversación.
