# Seguridad y privacidad

Revisado el 27 de diciembre de 2026 sobre la fase 1. Actualízalo cuando cambie algo de lo que dice.

## Qué guarda la aplicación

Correo, contraseña (solo su huella, con scrypt), país y zona de residencia fiscal, número de cuenta de Interactive Brokers,
operaciones, posiciones, efectivo, notas, la lista de compañías en seguimiento, las búsquedas de ideas, las guardadas del screener, las búsquedas de vídeos con sus favoritos, las ubicaciones, geología, recursos y reservas de proyectos que escribe o encuentra la IA, y las reglas de alerta con su historial. Todo está en la base de datos PostgreSQL de quien la
instala. Si se usan los análisis, también guarda los documentos pegados y su resultado, hasta que se
borran. De cada documento que lee la IA se guarda también la copia entera que viene en su respuesta (`source_copies`): este
equipo no visita la web de la compañía. Solo la ve quien tiene el análisis, y se borra con el último que la usa. Un análisis actualizado lleva una copia del anterior: borrar el primero no borra esa copia. Desde el 28/12/2026 guarda también el nombre, el cargo y la trayectoria de los directivos y accionistas que la propia compañía publica, y se borran con el análisis. Las lecturas de notas de prensa hechas con IA también se guardan, y revelan qué compañías interesaron.
El consumo de la IA se anota por pasos, sin el nombre de la compañía, y se conserva al borrar un análisis.
Las claves no están en la base de datos: ver «Claves». Los documentos de la SEC son públicos y comunes a todos los usuarios. No hay analítica, publicidad ni fuentes externas.

Las instrucciones que cada persona escribe para sus análisis se guardan en su usuario y en cada análisis, y se envían
al proveedor de IA que haya elegido. La pantalla pide no escribir en ellas datos personales ni de la cartera.

La conclusión y las notas que cada persona escribe en un análisis (`study_notes`) son suyas y van aparte de lo que
escribe la IA. No se envían a ninguna IA ni al asistente, solo las lee su autor y no salen en el PDF si no se marca la
casilla. Se borran con el análisis; un análisis actualizado lleva su propia copia.

## Con quién habla

| Servicio | Qué recibe | Estado |
|---|---|---|
| Banco Central Europeo | Nada del usuario: descarga una lista pública de tipos de cambio | Aprobado |
| Banco Nacional de Polonia, Tesoro de EE. UU., Reserva Federal, Banco Mundial y OCDE | Nada del usuario: descarga listas públicas de precios y tipos, iguales para todos. Detalle en [mercado.md](mercado.md) | Aprobados el 27/12/2026 |
| Cochilco (`www.cochilco.cl`) y CFTC (`publicreporting.cftc.gov`) | Nada del usuario: la dirección de Internet y siempre los mismos boletines y los mismos seis metales, sin clave ni cuenta. Detalle en [mercado.md](mercado.md) | Aprobados por el responsable el 31/12/2026 |
| Interactive Brokers (Flex) | La clave Flex, de solo lectura, y el número de consulta. Solo si se configura | Aprobado |
| SEC de EE. UU. (`www.sec.gov` y `data.sec.gov`) | La dirección de Internet y el correo de contacto de `SEC_CONTACT`. Se le piden siempre los documentos y las cuentas de todo el catálogo, así que no ve qué valores se tienen o se siguen | Aprobado por el responsable el 27/12/2026. Apagado hasta configurarlo en «Ajustes» (`SEC_CONTACT`) |
| OpenFIGI (`api.openfigi.com`) | Nada del usuario: se descargan enteras las listas de valores de las mismas bolsas, y se busca en local. No ve qué se busca | Aprobado por el responsable el 27/12/2026 |
| EODHD (`eodhd.com`) | La clave y un símbolo por consulta: el de la compañía que se va a analizar, si no hay un precio guardado, y los de la vuelta al catálogo, 15 al día en un orden que no depende de la cartera, el seguimiento ni las búsquedas. Al pulsar «Comprobar» en Ajustes, cinco símbolos fijos; con «Probar Canadá», dos de ellos. Nunca la lista de valores ni cantidades | Aprobado por el responsable el 27/12/2026. Apagado hasta configurarlo en «Ajustes» (`EODHD_KEY`) |
| Finnhub (`finnhub.io` y, para el canal continuo, `ws.finnhub.io`) | La clave y, siempre, la misma lista: los símbolos de todas las compañías del catálogo que cotizan en EE. UU. y 19 fondos de referencia (`cartera/funds.py`), así que no ve cuáles interesan. Sí ve a qué horas está en uso la aplicación, porque los precios se renuevan mientras está encendida, aunque no haya ninguna pantalla abierta. Por el canal se escuchan 50 de esos símbolos, escritos en `cartera/stream.py` e iguales para todos | Aprobado por el responsable el 27/12/2026, y el canal, el 31/12/2026. Apagado hasta configurarlo en «Ajustes» (`FINNHUB_KEY`) |
| gold-api.com (`api.gold-api.com`) | La dirección de Internet y siempre los mismos cinco metales, sin clave ni cuenta. No dice qué empresa la lleva. Ve a qué horas está encendida la aplicación, porque los precios se renuevan mientras lo está | Aprobado por el responsable el 28/12/2026 |
| Newsfile (`feeds.newsfilecorp.com`) y Mining Weekly (`www.miningweekly.com`) | La dirección de Internet y siempre los mismos canales públicos enteros, sin clave ni cuenta. Las compañías se buscan en local, así que no ven cuáles interesan. Ven a qué horas está encendida la aplicación y, si se pulsa una noticia, cuál se abre | Aprobados por el responsable el 30/12/2026. Encendidos; se apagan en «Ajustes» (`NEWS_FEEDS`) |
| YouTube (`youtube.googleapis.com` y, para las miniaturas, `i.ytimg.com`, de Google) | Solo al pulsar «Buscar vídeos»: el texto que se ve en la casilla, casi siempre el nombre de la compañía, los favoritos guardados de ella, la clave y la dirección de Internet. **Puede deducir qué compañías interesan**, asociadas a la cuenta de la clave, pero no importes, posiciones ni si se tienen. Detalle en [videos.md](videos.md) | Aprobado por el responsable el 31/12/2026. Apagado hasta configurarlo en «Ajustes» (`YOUTUBE_KEY`) |
| Proveedor de IA que elija el usuario | El nombre de la compañía, las direcciones oficiales que debe leer (también los archivos que esas webs guardan en su alojamiento), los documentos públicos que el usuario pega o la nota de prensa que elige y el trabajo de los agentes. Nunca la cartera, aunque pedir análisis de valores propios da una pista de ella, y se avisa antes de enviar. Solo al confirmar cada envío. Al pulsar «Buscar lo que falta» en «Completar proyectos», los nombres de las compañías en cartera y en seguimiento con proyectos sin situar o sin geología, recursos o reservas, sin decir cuáles se tienen, cada una en su petición y con sus proyectos; la pantalla lo avisa. Con el [asistente](asistente.md), además, lo que la persona escribe y el análisis abierto si deja marcada la casilla | Apagado hasta configurarlo en «Ajustes». El responsable eligió empezar por Claude y aprobó que lea la web oficial de cada compañía y la SEC (27/12/2026); los demás, pendientes de su aprobación |

Las compañías se buscan en `cartera/data/catalogo.json`, que viene con la aplicación e incluye mineras y
petroleras elegidas sin mirar la cartera de nadie. No sale ninguna consulta del equipo. Los enlaces «Ver fuente» sí
abren la web de la compañía, pero solo si el usuario los pulsa, y esa web ve entonces su visita.

Los recursos y sondeos de Australia (`cartera/data/australia.json`) también vienen con la aplicación y se buscan en
local. Los enlaces a Geoscience Australia, a su licencia y al registro MINEDEX solo se abren si el usuario los pulsa.

Las posiciones de los proyectos, su geología y recursos, y el fondo del mapa (`coordenadas.json`, `geologia.json` y `mapa_detalle.json`) vienen igual con la aplicación: mover o
acercar el mapa no pide nada a otro servidor, así que nadie ve qué zona se mira. Los enlaces a los recursos y al documento de una ubicación solo se abren si el usuario los pulsa. Lo que se escribe en «Completar proyectos» se lee y se comprueba en local.

Lo mismo ocurre con los enlaces a SEDAR+, SEDI, ASX y RNS de cada ficha, y con los de Yahoo Finance, CEO.CA, X y Junior Mining Stocks: la
aplicación no los consulta. El de Google Maps, en «Completar proyectos», lleva el nombre del proyecto y su país, sin la compañía. Al pulsar uno, esa web ve qué compañía abres.

Los enlaces a cada vídeo, a las condiciones de YouTube y a la privacidad de Google tampoco se consultan: se abren al pulsarlos.

Las [alertas](alertas.md) se calculan en local con lo ya descargado y no se envían a ningún sitio. Mientras la
aplicación está encendida, la SEC se vuelve a consultar cada 6 horas, siempre para todo el catálogo.

La lista de seguimiento tampoco sale, ni las búsquedas de [ideas](ideas.md) o del [screener](screener.md), que usan solo lo ya guardado. Finnhub recibe la lista
entera del catálogo, no la de una búsqueda. Las fuentes estudiadas para noticias e insiders, y cuáles están conectadas, están en
[fuentes-noticias.md](fuentes-noticias.md).

La presentación (`/bienvenida`) y la entrada son las únicas pantallas que se ven sin contraseña. No leen la base de
datos, salvo la entrada en el propio ordenador, que mira si ya hay una cuenta, y las compañías y cifras que enseñan son inventadas.

El panel se dibuja en el navegador con `static/panel.js`, sin bibliotecas. Los datos van dentro de la
propia página y las letras y el mapa se sirven desde `static/`: no se pide nada a otro servidor.

El boletín de Cochilco es un PDF y se lee en local con `pypdf`, que está escrito en Python y no se conecta a nada. De allí solo se abre
ese archivo, con un límite de 5 MB y 5 páginas.
Con `pypdf` se lee también el texto de los PDF que abre la IA al completar proyectos, para comprobar cada cifra: ya venían en su
respuesta y no se descargan. Uno roto se descarta, y se leen 500 páginas o 45 segundos como mucho.

FastAPI instala `opentelemetry-api`, que por sí sola no envía nada: haría falta añadir y configurar un
exportador.

`tests/test_privacy.py` falla si el código menciona otro dominio. La dirección del proveedor de IA no está en
el código sino en «Ajustes» o en `.env`, así que esa prueba no la ve: configurarla es aprobarlo. Las pruebas de
`tests/test_agents.py` comprueban que está apagado de inicio y que la cartera no viaja. Qué se envía y qué
hace cada proveedor con ello está en [agentes.md](agentes.md).

La conversación con el asistente de ayuda no se guarda en la base de datos: vive en la pestaña del navegador
(`sessionStorage`) y se borra al salir. Del consumo solo se anota el coste.

DeGiro no tiene API ni permite conexiones de terceros. Solo se importan los CSV que descarga cada persona, se
leen en local y no se conservan. Nunca se pide su usuario ni su contraseña: [degiro.md](degiro.md).

## Claves

«Ajustes» las guarda en un archivo propio (`cartera/keys.py`), en un volumen de Docker distinto del de la base
de datos: una copia de la base no lleva claves.

- Una clave guardada no vuelve a la pantalla, tampoco en parte ni tras un error. Solo se puede cambiar o borrar.
- Solo las administra la primera cuenta creada. Las demás no ven ni que existen.
- Cada cambio pide la contraseña, con el mismo límite de intentos que la entrada.
- Cambiar la dirección del proveedor de IA obliga a escribir la clave otra vez. Si no, quien robara la sesión
  podría mandar la guardada a su propia web.
- El archivo solo lo lee el usuario de la aplicación. La actualización a mano (`actualizar`) lo monta sin permiso de escritura.
- La aplicación no tiene acceso a Docker para reiniciarse, ni le hace falta: lee las claves en cada uso.
  Darle ese acceso sería darle el control del ordenador.
- El archivo no va cifrado: la llave tendría que estar a su lado. Lo protege el cifrado del disco.

## Copias de seguridad

`copias.sh` guarda la base entera en la carpeta `copias` del ordenador. No salen de él.

- No van cifradas: las protege el cifrado del disco. Quien lleve la carpeta a otro sitio debe cifrar ese sitio.
- El servicio que las hace solo llega a la base de datos: no tiene Internet ni ve las claves.
- La aplicación ve la carpeta sin permiso de escritura, y solo mira los nombres para decir de cuándo es la última.
- Los documentos de los análisis van sueltos en `copias/documentos`, una sola vez, y no en cada copia. Son públicos, pero
  dicen qué compañías interesaron. Los que se borran de la aplicación duran ahí un año.
- Borrar un análisis u otro dato no lo borra de las copias anteriores, que duran hasta un año.

## Primera cuenta e invitado

`OWN_COMPUTER=1` deja crear la primera cuenta en pantalla y entrar de invitado. Lo ponen `compose.yaml` y el lanzador de
Windows, que solo escuchan en `127.0.0.1`. Está apagado si falta, y sin `INSECURE_HTTP=1` no tiene efecto: en un servidor
las dos rutas dan 404, porque la primera cuenta sería de quien llegase antes.

- Con una cuenta ya creada no se puede crear otra en pantalla.
- El invitado solo ve una cartera inventada. No puede enviar nada ni abrir «Ajustes», no cuenta como primera cuenta y su
  contraseña es al azar en cada entrada.

## Aplicación de escritorio

Es la misma aplicación sin Docker, con un PostgreSQL propio (`escritorio/`). Todo queda en `%LOCALAPPDATA%\Rock Vein`, que
Windows reserva al usuario.

- PostgreSQL y la aplicación solo escuchan en `127.0.0.1`, en puertos libres que cambian cada vez. La contraseña de la
  base se crea al azar en cada equipo. Docker aísla además la base de Internet y limita los permisos del programa; aquí
  corre con los del usuario, así que otro programa suyo podría leer sus archivos.
- PostgreSQL no anota los errores de las consultas, porque citan los valores.
- Lleva `pywebview`, aprobada por el responsable el 29/12/2026, y seis paquetes que necesita: `bottle`, `cffi`,
  `clr-loader`, `proxy-tools`, `pycparser` y `pythonnet`. Docker no los instala. La ventana la dibuja WebView2, de Windows.
- `proxy-tools` solo se publica como código fuente: es la única que ejecuta su instalador, y lo hace en GitHub al montar.
- Python viene firmado por la Python Software Foundation y PostgreSQL se descarga de EDB. Los dos van fijados con huella.
- El paquete no está firmado. Se descarga solo desde GitHub.

## Requisitos para un recurso nuevo

1. Es necesario: no se puede hacer en local ni con lo que ya hay.
2. Se sabe qué dato recibe, y es el mínimo. Nunca la cartera completa para obtener un precio.
3. Su permiso es de solo lectura siempre que exista esa opción.
4. Si trata datos de usuarios, los aloja en la UE o con garantías válidas del RGPD, ofrece contrato
   de encargado del tratamiento y no entrena modelos con ellos.
5. Si es una dependencia, está mantenida, tiene código abierto y se fija con huella.
6. El responsable lo aprueba y queda anotado en la tabla.

## Riesgos aceptados mientras se usa solo en local

- La base de datos no va cifrada por la aplicación. La protege el cifrado del disco del ordenador.
- La conexión es HTTP, pero no sale del propio equipo.
- Una sesión robada seguiría siendo válida hasta 7 días o hasta reiniciar la aplicación.
- Las claves están sin cifrar, en el volumen `ajustes` o en `.env`. Son opcionales.
- La aplicación web recibe esa clave para el botón «Actualizar». Solo puede usarla el usuario de
  `FLEX_USER_EMAIL`, que «Ajustes» pone a nombre de quien la guarda, y nunca aparece en pantalla, en la base de datos ni en los registros.
- La clave de IA, si se configura, está igual que la Flex. La recibe también la actualización
  a mano, que no la usa. Conviene ponerle un límite de gasto en la web del proveedor.

## Condiciones antes de alojarla en Internet

- [ ] HTTPS, `SESSION_SECRET` y `ALLOWED_HOSTS` con el dominio real.
- [ ] Segundo factor de acceso.
- [ ] Sesiones guardadas en el servidor, que se puedan cerrar; cambio de contraseña.
- [ ] Límite de intentos por dirección además de por correo, guardado en la base de datos: hoy un
      tercero podría bloquear el acceso a otra persona.
- [ ] Límite de tamaño de las peticiones antes de leerlas.
- [ ] Base de datos y copias cifradas, en la UE, sin acceso público; restauración probada.
- [ ] Clave Flex en el gestor de secretos del alojamiento.
- [ ] Revisión de seguridad independiente de la versión que se publica.

## Condiciones antes de admitir a otros usuarios

- [ ] Descargar todos los datos propios y borrar la cuenta por completo. Hoy los apuntes solo se
      anulan: el borrado de cuenta debe ser la excepción.
- [ ] Clave Flex por usuario, cifrada. Hoy solo hay una para toda la instalación.
- [ ] Clave de IA por usuario, cifrada, y contrato de tratamiento de datos con cada proveedor que se ofrezca.
- [ ] Número de cuenta cifrado o reducido a lo imprescindible.
- [ ] Barrera entre usuarios también en PostgreSQL (seguridad por filas), no solo en el código.
- [ ] Política de privacidad, registro de tratamientos, plazos de conservación, contratos con
      proveedores y procedimiento de aviso de brechas (72 horas según el RGPD). Que lo revise un
      profesional.
- [ ] Prueba de intrusión externa.

## Protecciones del repositorio

En cada subida, GitHub ejecuta las pruebas, busca vulnerabilidades conocidas en las dependencias y
busca claves en todo el historial. Las dependencias, las imágenes de Docker y las acciones van
fijadas con huella, y se espera 7 días antes de aceptar una versión nueva de un paquete.

`.claude/settings.json` impide a Claude Code leer claves e informes y borrar datos cuando trabaja en
un ordenador. **No se aplica en los hilos en la nube.** La rama `main` tampoco está protegida: en
repositorios privados, GitHub lo exige con un plan de pago.

## Colores

La elección de colores se guarda en una cookie sin datos personales (`tema`), que solo admite cuatro valores.

## Ocultar importes

El botón del ojo guarda una cookie sin datos personales (`importes`). Los filtros `money`,
`signed_money` y `units` tapan con asteriscos los importes y los títulos en el servidor, así que tampoco están en el
código de la página. Toda pantalla que muestre un importe o un número de títulos de la cartera debe
usarlos en lugar de `num`, `signed` y `qty`, y entrar en `test_hidden_amounts_never_reach_the_browser`.
Se siguen viendo los porcentajes, los precios por título, las compañías y las fechas. El informe para
el gestor no se tapa: su enlace desaparece mientras los importes están ocultos.
