# Alertas

Código en `cartera/alerts.py`. Un hilo que arranca con la aplicación (`cartera/asgi.py`) revisa las reglas
cada minuto y guarda los avisos. También mantiene al día los datos que usa: pide la SEC de nuevo si han pasado
6 horas y las cotizaciones de Finnhub cuando toca (`prices.keep_fresh`), si están configuradas. Con el ordenador o la aplicación apagados no hay avisos.

## Qué vigila

| Tipo | Cuándo avisa | De serie |
|---|---|---|
| Precio | Una acción o un indicador de «Mercado» llega a un nivel | No: lo crea el usuario |
| Movimiento brusco | Cambia ese porcentaje o más frente al cierre anterior, de hace menos de 6 días | 10 % en sus compañías, 3 % en el oro |
| Insiders | Compra o venta en mercado declarada a la SEC por ese importe o más | Compras de 10.000, ventas de 250.000 |
| Nota de prensa | Una compañía publica en la SEC. El tipo se deduce solo del titular | Sí |
| Caja | La caja da para menos de esos meses, con cuentas de menos de 200 días | 12 meses |
| Concentración | Una compañía, un metal o un país pesa ese porcentaje o más | 20 % por compañía |
| Búsqueda del screener | Una compañía empieza a cumplir una búsqueda guardada. Un aviso por búsqueda, y cada compañía una vez al día como mucho | Todas las guardadas |

«Sus compañías» son las que tiene en cartera o sigue. Los límites de serie son un criterio de Claude sin
comprobar; se cambian en la pantalla.

## Para que no se repitan

- Cada aviso lleva una marca del hecho (el documento, el día, el cruce) y la base de datos no admite dos iguales.
- Un nivel o un peso vuelve a avisar solo si antes se ha alejado un 2 % del límite.
- Un movimiento avisa otra vez el mismo día solo si pasa de 5, 10, 20, 40 %…
- Las correcciones de formularios de insiders (4/A) y las ventas con plan fijado de antemano no avisan.
- Lo silenciado queda en el historial como leído. Lo que ocurre con una regla apagada no se avisa después.

## Límites

- Un aviso no es más reciente que sus datos. Interactive Brokers da un cierre al día; los metales, salvo el oro,
  son mensuales; la SEC publica su índice una vez al día.
- Canadá, Australia y Reino Unido no tienen fuente de notas ni de insiders: solo salta lo que también se
  presenta en la SEC.
- Un nivel que se cruza y se descruza entre dos precios guardados no se ve.
- Tras un desdoblamiento que conste en las operaciones, la regla de nivel se apaga y lo avisa. En un valor que
  no está en cartera no se detecta.
- Los importes de los insiders se comparan en la divisa del formulario, casi siempre dólares de EE. UU.
