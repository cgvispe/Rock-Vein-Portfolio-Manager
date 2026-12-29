# The Rock Portfolio Manager

Aplicación web para llevar y analizar una cartera de mineras y commodities.

Cómo está hecha: [Arquitectura](#arquitectura) · [Architecture (English)](#architecture)

Código abierto con licencia [AGPL 3.0](LICENSE) · [Colaborar / Contributing](CONTRIBUTING.md)

Esta es la fase 1: importa Interactive Brokers y los CSV de
DeGiro ([docs/degiro.md](docs/degiro.md)), admite apuntes manuales y por CSV (acciones,
fondos y participaciones privadas), valora en euros y muestra un panel con la
concentración por metal, país, fase y divisa, la evolución, el mapa de proyectos y una ficha por
compañía. La evolución sale de los informes ya importados: con una sola fecha no hay línea que
dibujar. El gráfico también muestra la rentabilidad sin contar aportaciones ni retiradas: ponderada
por tiempo si hay informes seguidos y, si no, la TIR del periodo. El botón del ojo tapa importes y
títulos en todas las pantallas para poder compartir capturas. «Fiscalidad» estima el IRPF de España según la zona fiscal elegida en «Ajustes»: ganancias por FIFO en
euros, recompras, compensación y simulación de ventas, con un informe por ejercicio para el gestor en
Excel y PDF. Sus reglas y dudas están en
[docs/fiscalidad.md](docs/fiscalidad.md). «Análisis» estudia una compañía con un equipo de agentes de IA
que se conecta al proveedor que elijas y está apagado de inicio: [docs/agentes.md](docs/agentes.md). No
envía órdenes. El botón «Preguntar» abre un asistente que explica la aplicación y los análisis, sin ver la cartera:
[docs/asistente.md](docs/asistente.md). El signo de interrogación abre la ayuda, en el idioma elegido:
[docs/ayuda.md](docs/ayuda.md). «Mercado» resume metales, dólar, tipos, divisas y bolsas con sus medias y su impulso, y
la tendencia de cada valor: [docs/mercado.md](docs/mercado.md).

## Preparar el informe de Interactive Brokers

En Client Portal, crea una *Activity Flex Query* en XML, con fechas `yyyyMMdd`, y estas secciones:

| Sección | Opciones | Campos imprescindibles |
|---|---|---|
| Trades | Executions | Transaction ID, Trade Date, Conid, Symbol, Asset Class, Currency, Quantity, Trade Price, Proceeds, IB Commission, IB Commission Currency, Taxes, Buy/Sell, ISIN, Multiplier |
| Cash Transactions | Detail | Transaction ID, Type, Date/Time, Amount, Currency, Conid, Symbol, Asset Class, Description |
| Corporate Actions | Detail | Transaction ID, Type, Date/Time, Quantity, Proceeds, Currency, Conid, Symbol, Asset Class |
| Transfers | — | Transaction ID, Date, Direction, Quantity, Cash Transfer, Currency, Conid, Symbol, Asset Class |
| Open Positions | Summary | Conid, Symbol, Asset Class, Currency, Quantity, Mark Price, Cost Basis Money, ISIN, Multiplier |
| Cash Report | — | Currency, Ending Cash |

Si falta un campo imprescindible, la importación se detiene y dice cuál. Para tener el historial
completo, usa «Traer años anteriores» en «Cuadre», que necesita la descarga automática, o descarga
un informe por año y súbelos todos.

## Probarla en tu ordenador

Necesitas [Docker Desktop](https://www.docker.com/products/docker-desktop/) abierto. Desde una
terminal en esta carpeta:

```sh
docker compose up -d --build
```

Después abre <http://localhost:8000> y pulsa «Entrar» en la presentación. La primera vez se crea ahí la cuenta, con una
contraseña de 12 caracteres o más; también se puede mirar de invitado, con una cartera inventada. Luego importa el informe
Flex en XML desde «Importar». Otra cuenta en la misma instalación se crea desde la terminal, que pide la contraseña:
`docker compose exec app python -m cartera.jobs create-user correo@example.com`.

- Parar: `docker compose down`. Los datos y las claves se conservan. Con `-v` se borran.
- Descarga automática de Interactive Brokers (opcional): en «Ajustes», abre «Interactive Brokers» y escribe
  la clave Flex y el número de consulta. Después usa el botón «Actualizar» de «Cartera». Sin navegador: `docker compose run --rm actualizar`, que también sirve para actualizar solo divisas.

- La cartera, las divisas y los datos públicos se actualizan al arrancar y cada día a partir de las 8:00, hora de
  Madrid, mientras la aplicación está encendida (`jobs.keep_daily`).
- Si Docker Desktop se abre al iniciar sesión, la aplicación arranca con él, salvo que la hayas parado.

### Sin Docker, como aplicación de Windows

`escritorio/` monta una carpeta que se abre con doble clic, con su propio PostgreSQL y una ventana de Windows (WebView2).
El código es el mismo que en Docker.

- Para obtenerla: en GitHub, *Actions → escritorio → Run workflow*. Al acabar, descarga `The-Rock-Windows`. Las
  instrucciones van dentro, en `LEEME.txt`.
- Para traer los datos de Docker, arrastra la última copia de la carpeta `copias` sobre `Restaurar copia.cmd`.
- Con la ventana cerrada no hay alertas, copias ni actualización diaria.
- Se actualiza cambiando la carpeta por la nueva. No está firmada, así que Windows avisa la primera vez.
- Solo Windows de 64 bits. Lleva Python 3.14, porque de 3.13 ya no se publica versión para Windows; las pruebas pasan en
  los dos.

### Copias de seguridad

El servicio `copias` guarda la base de datos una vez al día en la carpeta `copias`, y `Actualizar.cmd` hace otra antes
de cambiar de versión: si no puede, no actualiza. Quedan las 14 últimas diarias, la primera de cada uno de los 12
últimos meses y las cinco últimas de antes de actualizar y de antes de restaurar. «Ajustes» dice de cuándo es la última.

- Llevan la cartera sin cifrar y no llevan las claves. Git las ignora: no las subas ni las envíes.
- Están en el mismo disco que los datos. Cópialas de vez en cuando a un disco externo cifrado.
- Para volver a una, `Restaurar.cmd`. En otro sistema:
  `docker compose stop app && docker compose run --rm copias restaurar && docker compose up -d`.
- La copia se monta primero en una base aparte. Si no se puede leer, los datos actuales no se tocan.

### Actualizar en Windows

Con [Git para Windows](https://git-scm.com/downloads/win), basta con hacer doble clic en
`Actualizar.cmd`. Conserva `.env` y los datos. La primera vez, desde PowerShell:

```sh
winget install --id Git.Git -e --source winget
```

Cierra PowerShell, ábrelo de nuevo y ejecuta:

```sh
cd ~
git clone https://github.com/cgvispe/the-rock-portfolio.git the-rock
```

Git abre el navegador para entrar en GitHub y Windows guarda el acceso cifrado. Copia tu `.env` a la
carpeta `the-rock` y abre `Actualizar.cmd`. Los datos están en Docker, no en la carpeta, así que la
carpeta anterior se puede borrar después: contiene una copia de tu clave.

Antes de cargar datos reales, comprueba que el disco está cifrado (BitLocker o «Cifrado de
dispositivo» en Windows). Después de importar, borra el informe de la carpeta de descargas. Qué
guarda la aplicación y con quién se comunica está en [docs/seguridad.md](docs/seguridad.md).

## Configuración

Las claves de las conexiones se escriben en «Ajustes» y valen al momento, sin reiniciar. Las administra la
primera cuenta creada, y cada cambio pide su contraseña. También se pueden poner en un archivo `.env` junto a
`compose.yaml`, que Git ignora; entonces hay que ejecutar `docker compose up -d`. Lo guardado en «Ajustes» manda sobre
`.env`. La primera vez que se guarda una conexión se copia también lo que tuviera en `.env`, y esas líneas se
pueden borrar.

Los conectores salen por grupos, con su precio y dónde se consiguen. Todo eso está en `cartera/connections.py`: uno
nuevo solo necesita su grupo y esos textos. Donde falta un conector, la pantalla lo explica y lleva a él con la macro
`unlock` de `_partes.html`. Las pestañas que no sirven sin el suyo van al final, con un candado (`cartera/tabs.py`).

| Variable | Uso |
|---|---|
| `DATABASE_URL` | PostgreSQL |
| `SESSION_SECRET` | Al menos 32 caracteres aleatorios; opcional en local |
| `SETTINGS_FILE` | Archivo donde «Ajustes» guarda las claves. `compose.yaml` ya lo pone; sin él, «Ajustes» no deja escribirlas |
| `FLEX_TOKEN`, `FLEX_QUERY_ID`, `FLEX_USER_EMAIL` | Botón «Actualizar» e importación diaria |
| `AI_PROVIDER`, `AI_URL`, `AI_MODEL`, `AI_KEY`, `AI_USER_EMAIL`, `AI_PRICE_INPUT`, `AI_PRICE_OUTPUT`, `AI_MAX_USD`, `AI_SEARCH_MODEL`, `AI_SEARCH_PRICE_INPUT`, `AI_SEARCH_PRICE_OUTPUT` | Análisis con agentes; opcional, ver [docs/agentes.md](docs/agentes.md) |
| `AI2_…`, `AI3_…` y siguientes, con los mismos nombres salvo los de búsqueda | Otras IA para comparar análisis; opcional. Es más cómodo «Añadir una IA» en «Ajustes» |
| `SEC_CONTACT` | Noticias e insiders de la SEC; opcional, ver [docs/fuentes-noticias.md](docs/fuentes-noticias.md) |
| `EODHD_KEY` | Último cierre y resumen de un año de la acción al pedir un análisis, y precio y dinero negociado en el screener; opcional, ver [docs/agentes.md](docs/agentes.md#precio-de-la-acción) |
| `FINNHUB_KEY` | Cotización en EE. UU. para «Ideas»; opcional, ver [docs/ideas.md](docs/ideas.md#cotización) |
| `COPIES_DIR` | Carpeta de las copias de seguridad, para decir en «Ajustes» de cuándo es la última. `compose.yaml` ya lo pone |
| `ALLOWED_HOSTS` | Dominio de la aplicación; obligatorio fuera de local |
| `OWN_COMPUTER=1` | En tu ordenador: crear la primera cuenta en pantalla e invitado. La ponen `compose.yaml` y el lanzador de Windows; apagado si falta, y sin `INSECURE_HTTP=1` no tiene efecto |
| `INSECURE_HTTP=1` | Solo para desarrollo sin HTTPS |

En un alojamiento, las claves van en su gestor de secretos, nunca en el repositorio.

```sh
pip install --require-hashes -r requirements-dev.txt
export PYTHONPATH=.
alembic upgrade head
python -m cartera.jobs create-user correo@example.com
uvicorn cartera.asgi:app       # actualiza los datos al arrancar y cada día
python -m cartera.jobs daily   # lo mismo, a mano
```

Pruebas: `TEST_DATABASE_URL=postgresql://…/rock_test pytest`. Borran esa base; su nombre debe
terminar en `_test`.

Para cambiar o actualizar dependencias, edita `pyproject.toml` y ejecuta con
[uv](https://docs.astral.sh/uv/) (añade `--upgrade` para subir versiones):

```sh
uv pip compile --universal --python-version 3.12 --generate-hashes pyproject.toml -o requirements.txt
uv pip compile --universal --python-version 3.12 --generate-hashes --extra dev -c requirements.txt pyproject.toml -o requirements-dev.txt
uv pip compile --python-platform windows --python-version 3.14 --generate-hashes -c requirements.txt pyproject.toml requirements-escritorio.in -o requirements-escritorio.txt
```

## Catálogo de compañías

`cartera/data/catalogo.json` relaciona cada compañía con sus proyectos: metales (el principal primero),
país, fase, participación, fuente y fecha de consulta. La aplicación reconoce cada valor por ISIN o por
símbolo y mercado, siempre que el nombre también encaje; si no, por el nombre completo, y lo dice. Las correcciones del usuario se guardan en la
base de datos y una versión nueva del catálogo no las toca.

Lo que no está en el catálogo se clasifica, por este orden, con:

1. Los proyectos del último análisis terminado de esa compañía.
2. El nombre, solo en los fondos que dicen su metal («Physical Gold Trust»).
3. El tipo de valor que declara el bróker: fondos, bonos, opciones…

El nombre de una compañía y el país de su ISIN no bastan: el primero solo se sugiere y hay que confirmarlo, y el
segundo es su domicilio, no el de sus minas. «Valores» enseña de dónde sale cada dato. Lo que escribe el usuario manda
siempre; si solo coincide con parte de lo que se sabe ahora, se usa lo más completo.

`cartera/data/webs.json` guarda la web oficial de compañías que todavía no tienen proyectos comprobados, para que
«Análisis» no la pida. Al pasar una al catálogo, quítala de ahí.

«Fertilizantes» reúne el fosfato y la potasa. «Grafeno» es un material que se fabrica: sus compañías no entran en
«Ideas», y «Análisis» avisa antes de estudiarlas como mineras (`companies.MADE`).

Para añadir o revisar compañías:

- Toma los datos de la web o las notas de prensa de la propia compañía y enlaza esa página. No uses
  SEDAR+, ASX ni TSX: sus condiciones no permiten descargar o redistribuir los datos.
- Si la fuente no dice la participación, omite `stake`. Si no dice la fase, usa «Sin dato».
- Conserva las claves (`key`): las correcciones de los usuarios dependen de ellas.
- No añadas una compañía porque esté en la cartera de alguien: el historial de git lo revelaría.

## Seguimiento

En «Seguimiento» se vigilan compañías que no están en cartera. Se buscan en el catálogo por nombre, símbolo,
metal o país, o se añaden a mano. La lista se guarda en tu base de datos y no se envía a ningún sitio.
Las compañías de la cartera se siguen desde su ficha.

Se pueden tener varias carteras de seguimiento, con el nombre que quieras. Una compañía puede estar en varias y
su nota es la misma en todas. Las alertas, el screener y «Mercado» miran todas a la vez.

## Alertas

La campana avisa de precios, movimientos bruscos, insiders, notas de prensa, caja y concentración, solo dentro
de la aplicación y mientras está encendida: [docs/alertas.md](docs/alertas.md).

## Ideas

«Ideas» repasa el catálogo con reglas fijas, sin IA ni conexiones, y propone unas pocas compañías con sus
motivos, lo que las invalidaría y lo que falta por comprobar: [docs/ideas.md](docs/ideas.md).

## Idiomas

Español e inglés, a elegir en «Ajustes»: [docs/idioma.md](docs/idioma.md).

## Arquitectura

[Read this section in English](#architecture)

The Rock es una aplicación web en Python que se ejecuta entera en el ordenador de cada persona, con Docker. Guarda la
cartera en una base PostgreSQL local y solo se conecta a los servicios que aparecen en esta sección. No envía órdenes de compra o venta.

### Componentes

```mermaid
flowchart LR
  nav["<b>Navegador</b><br>HTML y JavaScript propio<br>localhost:8000"]
  subgraph docker["Docker Compose, en tu ordenador"]
    app["<b>app</b><br>FastAPI y Uvicorn<br>Pantallas, análisis,<br>alertas y tarea diaria"]
    claves[("<b>Volumen ajustes</b><br>Claves de las conexiones")]
    db[("<b>db</b><br>PostgreSQL 16<br>Sin salida a Internet")]
    copias["<b>copias</b><br>Copia diaria de la base<br>Sin claves ni Internet"]
    carpeta[/"<b>Carpeta copias</b><br>en tu disco"/]
  end
  subgraph internet["Internet"]
    direction LR
    ia["<b>Proveedor de IA</b><br>El que elijas; apagado de inicio"]
    precios["<b>Cotizaciones</b><br>Finnhub y EODHD"]
    publicos["<b>Datos públicos</b><br>BCE, SEC, bancos centrales<br>y otras fuentes"]
    ibkr["<b>Interactive Brokers</b><br>Informe Flex, de solo lectura"]
  end
  nav <--> app
  app <--> claves
  app <--> db
  copias <--> db
  copias <--> carpeta
  app --> internet
```

La aplicación para Windows (`escritorio/`) cambia Docker por un lanzador que arranca la misma `app` y un PostgreSQL
incluido, hace las copias y abre la ventana.

Las páginas se generan en el servidor con Jinja2, y unos pocos archivos JavaScript sin bibliotecas las actualizan. Hay
otro contenedor, `actualizar`, que solo se lanza a mano para repetir la tarea diaria.

| Pieza | Tecnología | Función |
|---|---|---|
| Servidor web | FastAPI, Uvicorn, Jinja2 | Rutas, sesión, plantillas y permisos |
| Datos | PostgreSQL 16, SQLAlchemy 2, Alembic | Tablas, consultas y migraciones |
| Conexiones | httpx, defusedxml | Descargas y lectura segura de XML |
| Interfaz | HTML, CSS y JavaScript sin bibliotecas | Gráficos, mapa, buscador y precios en directo |
| Datos incluidos | JSON y Markdown en `cartera/data` | Catálogo de compañías, traducción y ayuda |

### Módulos

Una flecha significa «usa». Son las dependencias principales. Los grupos solo sirven para explicarlo: en el código, todos los
módulos están juntos en `cartera/`.

```mermaid
flowchart TD
  entrada["<b>Entrada, acceso y ajustes</b><br>web, asgi, jobs, auth,<br>local, tabs, i18n, links,<br>connections, keys,<br>config, copies, handbook"]
  fiscal["<b>Fiscalidad</b><br>tax, tax_es, tax_zones,<br>tax_report, xlsx"]
  ideas["<b>Ideas y alertas</b><br>ideas, screener, watch,<br>alerts"]
  informe["<b>Informe del análisis</b><br>report, report_company,<br>chapters, remarks"]
  cartera["<b>Cartera e importación</b><br>flex, importing, degiro,<br>manual, companies,<br>tickers, portfolio,<br>panel, refresh"]
  mercado["<b>Mercado y datos</b><br>fx, market,<br>market_sources, metals,<br>prices, live, closes,<br>quotes, symbols, sec,<br>accounts, funds,<br>technical"]
  ia["<b>Análisis con IA</b><br>ai, gather, agents,<br>brief, notes, assistant,<br>studies, usage, criteria,<br>guidance, versus"]
  base[("<b>Base de datos</b><br>models, db")]
  cuentas["<b>Cuentas, sin IA</b><br>valuation, contrast,<br>venture, sensitivity,<br>supposition, geology,<br>assays, prospects,<br>outlook"]
  entrada --> fiscal & ideas & informe
  fiscal --> cartera
  ideas --> cartera & mercado & ia
  informe --> ia
  cartera <--> mercado
  ia --> mercado & cuentas
  cartera & mercado --> base
```

`web` tiene todas las rutas y llama también a los demás grupos. `ai` es la única puerta al proveedor de IA, y `keys`, el único módulo que lee
las claves de las conexiones.

### Modelo de datos

Lo de cada persona está separado de los datos públicos.

```mermaid
flowchart LR
  subgraph persona["De cada persona"]
    users["<b>users</b><br>acceso, idioma y zona fiscal"]
    accounts["<b>accounts</b><br>una por bróker o banco"]
    instruments["<b>instruments</b><br>valores de la persona"]
    entries["<b>entries</b><br>apuntes"]
    foto["broker_positions<br>broker_cash<br>broker_reports"]
    prices["prices"]
    analyses["<b>analyses</b><br>cada paso, en JSON"]
    hijas["analysis_sources<br>ai_calls<br>study_notes"]
    reglas["alert_rules"]
    avisos["alerts"]
    otras["watches, watchlists<br>watchlist_items, screens<br>idea_searches<br>project_edits<br>import_runs"]
    notas["note_reviews"]
  end
  subgraph publicas["Públicas, iguales para todos"]
    sec["<b>sec_filings</b><br>sec_companies<br>sec_accounts<br>insider_trades<br>sec_days, sec_runs"]
    mercado["fx_rates, market_points<br>metal_prices"]
    cotiza["company_prices<br>company_closes<br>price_runs"]
    listas["symbols, symbol_lists"]
  end
  users --> accounts & instruments & analyses & reglas & otras & notas
  accounts --> entries & foto
  instruments --> entries & foto & prices
  analyses --> hijas
  reglas --> avisos
  notas --> sec
```

- Los apuntes no se editan ni se borran: se anulan con `voided_at`.
- `broker_positions` guarda lo que declara Interactive Brokers en cada fecha, y «Cuadre» lo compara con los apuntes.
- El catálogo de compañías no es una tabla. Es un archivo JSON, y las tablas lo citan con `company_key`.
- Las migraciones están en `migrations/versions` y se aplican solas al arrancar `app`.

### De una petición a una pantalla

1. Se rechaza todo dominio que no sea el de la aplicación, y se lee la sesión de una cookie firmada.
2. Las peticiones que cambian algo deben venir de la propia página.
3. Cada ruta identifica a la persona y sus consultas filtran por ella. Un identificador ajeno da error 404.
4. El módulo que toca calcula el resultado y Jinja2 genera la página en español o en inglés.
5. Si los importes están ocultos, se tapan en el servidor y no llegan al navegador.

### Importar y calcular la cartera

```mermaid
flowchart LR
  ib["<b>Interactive Brokers</b><br>descarga Flex o XML"] --> flex["<b>flex, importing</b><br>dice qué falta"]
  dg["<b>DeGiro</b><br>tres archivos CSV"] --> degiro["<b>degiro</b><br>cuenta las líneas<br>que no reconoce"]
  otros["<b>Otros brókers</b><br>formulario o CSV"] --> manual["<b>manual</b><br>valida números y fechas"]
  flex & degiro & manual --> pg[("<b>PostgreSQL</b><br>apuntes, posiciones,<br>precios y divisas")]
  pg --> c["<b>Cartera</b><br>en euros"]
  pg --> q["<b>Cuadre</b><br>apuntes frente a<br>foto del bróker"]
  pg --> f["<b>Fiscalidad</b><br>FIFO, IRPF, Excel y PDF"]
```

Repetir un archivo no duplica apuntes. Si uno ya guardado llega con otros importes, no se sobrescribe: se marca para revisar.

### Datos externos

| Dato | Origen | ¿Registro previo? | Cuándo se pide |
|---|---|---|---|
| Cartera | Interactive Brokers | Sí: ser cliente y crear una clave Flex | Al arrancar, cada día desde las 8:00 y con «Actualizar» |
| Divisas | BCE | No | Al arrancar, cada día desde las 8:00 y con «Actualizar» |
| Tipos, dólar, metales y bolsas | Banco de Polonia, Tesoro y Fed de EE. UU., Banco Mundial y OCDE | No | Al arrancar, cada día desde las 8:00 y con «Actualizar» |
| Metales en directo | gold-api.com | No | Cada minuto; cada hora con el mercado cerrado |
| Cotizaciones de EE. UU. | Finnhub | Sí: cuenta y clave gratuitas | Seguido con la bolsa abierta y una vez tras el cierre |
| Cierre del catálogo | EODHD | Sí: cuenta y clave gratuitas | 15 compañías al día |
| Noticias, insiders y cuentas | SEC | No: basta un correo de contacto | Al arrancar y cada 6 horas |
| Lista de valores | OpenFIGI | No | Al arrancar y cada día, si tiene más de 30 días |

Cada tarea reserva un bloqueo de PostgreSQL, así que la misma descarga no se hace dos veces a la vez. Ningún servicio recibe la
cartera. Pedir a la IA un análisis de un valor propio da una pista de ella, y la pantalla lo avisa antes de enviar.

### Analizar una compañía con IA

La IA propone, y el programa comprueba y hace las cuentas.

```mermaid
%%{init: {"flowchart": {"wrappingWidth": 420}}}%%
flowchart TD
  a1["<b>1. Documentación</b><br>lee la web oficial y la SEC, solo con Claude<br><i>Programa: filtra direcciones y guarda solo lo citado</i>"]
  a2["<b>2. Datos</b><br>saca las cifras, con fecha y cita literal<br><i>Programa: descarta la cifra si no encuentra la cita</i>"]
  a3["<b>3. Sondeos o Prospecciones</b><br>copia las tablas publicadas<br><i>Programa: comprueba filas, calcula y dibuja</i>"]
  a4["<b>4. Geología, Finanzas y Riesgos</b><br>tres informes; ninguno ve los otros dos<br><i>Programa: marca los hechos sin respaldo</i>"]
  a5["<b>5. Compañía</b><br>fase, plazos, accionistas y dirección<br><i>Programa: busca citas falsas y contradicciones</i>"]
  a6["<b>6. Valoración o Caja</b><br>propone los supuestos, no el resultado<br><i>Programa: hace las cuentas o devuelve los supuestos</i>"]
  a7["<b>7. Contrario y Auditor</b><br>uno intenta tumbar el análisis; el otro lo revisa"]
  a8["<b>8. Portada</b><br>lo resume<br><i>Programa: señala cifras sin origen</i>"]
  a1 --> a2 --> a3 --> a4 --> a5 --> a6 --> a7 --> a8
```

El orden lo fija el programa, no un modelo. Solo el paso que busca documentos puede abrir páginas, y ningún agente ve la cartera. Cada paso se guarda al terminar, así
que un análisis interrumpido sigue donde se quedó. Antes de cada petición se calcula el coste máximo y se para si pasaría
del límite. Las notas propias de la persona no se envían a la IA. El detalle está en [docs/agentes.md](docs/agentes.md).

### Protecciones

- **Acceso:** contraseñas con scrypt, límite de intentos y sesión de 7 días. La aplicación solo se abre desde el propio ordenador.
- **Claves:** en un archivo aparte de la base. Una vez guardadas no vuelven a la pantalla.
- **Contenedores:** `app`, `copias` y `actualizar` funcionan sin permisos especiales. `db` y `copias` no tienen salida a Internet.
- **Navegador:** la política de contenido solo permite archivos de la propia aplicación.
- **Errores:** los registros llevan tipos y códigos, no importes, correos ni claves.
- **Dominios nuevos:** `tests/test_privacy.py` falla si el código menciona uno sin aprobar.

El detalle, con los riesgos aceptados, está en [docs/seguridad.md](docs/seguridad.md).

## Architecture

[Leer esta sección en español](#arquitectura)

The Rock is a Python web application that runs entirely on each person's own computer, with Docker. It keeps the portfolio in a
local PostgreSQL database and only connects to the services listed in this section. It does not send buy or sell orders. The code, its
comments and the rest of the documentation are in Spanish.

### Components

```mermaid
flowchart LR
  nav["<b>Browser</b><br>HTML and our own JavaScript<br>localhost:8000"]
  subgraph docker["Docker Compose, on your computer"]
    app["<b>app</b><br>FastAPI and Uvicorn<br>Screens, analyses,<br>alerts and daily task"]
    claves[("<b>ajustes volume</b><br>Connection keys")]
    db[("<b>db</b><br>PostgreSQL 16<br>No Internet access")]
    copias["<b>copias</b><br>Daily database backup<br>No keys, no Internet"]
    carpeta[/"<b>copias folder</b><br>on your disk"/]
  end
  subgraph internet["Internet"]
    direction LR
    ia["<b>AI provider</b><br>Your choice; off by default"]
    precios["<b>Quotes</b><br>Finnhub and EODHD"]
    publicos["<b>Public data</b><br>ECB, SEC, central banks<br>and other sources"]
    ibkr["<b>Interactive Brokers</b><br>Flex report, read-only"]
  end
  nav <--> app
  app <--> claves
  app <--> db
  copias <--> db
  copias <--> carpeta
  app --> internet
```

The Windows app (`escritorio/`) replaces Docker with a launcher that starts the same `app` and a bundled PostgreSQL,
makes the backups and opens the window.

Pages are rendered on the server with Jinja2, and a few library-free JavaScript files keep them up to date. There is one more
container, `actualizar`, which is only started by hand to repeat the daily task.

| Part | Technology | Role |
|---|---|---|
| Web server | FastAPI, Uvicorn, Jinja2 | Routes, session, templates and permissions |
| Data | PostgreSQL 16, SQLAlchemy 2, Alembic | Tables, queries and migrations |
| Connections | httpx, defusedxml | Downloads and safe XML parsing |
| Interface | HTML, CSS and library-free JavaScript | Charts, map, search and live prices |
| Bundled data | JSON and Markdown in `cartera/data` | Company catalogue, translation and help |

### Modules

An arrow means "uses". These are the main dependencies. The groups are only for explanation: in the code, all modules sit
together in `cartera/`.

```mermaid
flowchart TD
  entrada["<b>Entry, access and settings</b><br>web, asgi, jobs, auth,<br>local, tabs, i18n, links,<br>connections, keys,<br>config, copies, handbook"]
  fiscal["<b>Tax</b><br>tax, tax_es, tax_zones,<br>tax_report, xlsx"]
  ideas["<b>Ideas and alerts</b><br>ideas, screener, watch,<br>alerts"]
  informe["<b>Analysis report</b><br>report, report_company,<br>chapters, remarks"]
  cartera["<b>Portfolio and import</b><br>flex, importing, degiro,<br>manual, companies,<br>tickers, portfolio,<br>panel, refresh"]
  mercado["<b>Market and data</b><br>fx, market,<br>market_sources, metals,<br>prices, live, closes,<br>quotes, symbols, sec,<br>accounts, funds,<br>technical"]
  ia["<b>AI analysis</b><br>ai, gather, agents,<br>brief, notes, assistant,<br>studies, usage, criteria,<br>guidance, versus"]
  base[("<b>Database</b><br>models, db")]
  cuentas["<b>Calculations, no AI</b><br>valuation, contrast,<br>venture, sensitivity,<br>supposition, geology,<br>assays, prospects,<br>outlook"]
  entrada --> fiscal & ideas & informe
  fiscal --> cartera
  ideas --> cartera & mercado & ia
  informe --> ia
  cartera <--> mercado
  ia --> mercado & cuentas
  cartera & mercado --> base
```

`web` holds every route and also calls the other groups. `ai` is the only way out to the AI provider, and `keys` is the only module that
reads the connection keys.

### Data model

What belongs to each person is kept apart from public data.

```mermaid
flowchart LR
  subgraph persona["Per person"]
    users["<b>users</b><br>access, language and tax zone"]
    accounts["<b>accounts</b><br>one per broker or bank"]
    instruments["<b>instruments</b><br>the person's securities"]
    entries["<b>entries</b><br>ledger entries"]
    foto["broker_positions<br>broker_cash<br>broker_reports"]
    prices["prices"]
    analyses["<b>analyses</b><br>every step, as JSON"]
    hijas["analysis_sources<br>ai_calls<br>study_notes"]
    reglas["alert_rules"]
    avisos["alerts"]
    otras["watches, watchlists<br>watchlist_items, screens<br>idea_searches<br>project_edits<br>import_runs"]
    notas["note_reviews"]
  end
  subgraph publicas["Public, the same for everyone"]
    sec["<b>sec_filings</b><br>sec_companies<br>sec_accounts<br>insider_trades<br>sec_days, sec_runs"]
    mercado["fx_rates, market_points<br>metal_prices"]
    cotiza["company_prices<br>company_closes<br>price_runs"]
    listas["symbols, symbol_lists"]
  end
  users --> accounts & instruments & analyses & reglas & otras & notas
  accounts --> entries & foto
  instruments --> entries & foto & prices
  analyses --> hijas
  reglas --> avisos
  notas --> sec
```

- Ledger entries are never edited or deleted: they are voided with `voided_at`.
- `broker_positions` stores what Interactive Brokers reports on each date, and the "Cuadre" (reconciliation) screen compares it with the entries.
- The company catalogue is not a table. It is a JSON file, and tables refer to it through `company_key`.
- Migrations live in `migrations/versions` and are applied automatically when `app` starts.

### From a request to a screen

1. Any host name other than the application's own is rejected, and the session is read from a signed cookie.
2. Requests that change something must come from the application's own pages.
3. Each route identifies the person and its queries filter by them. Someone else's identifier returns a 404 error.
4. The relevant module works out the result and Jinja2 renders the page in Spanish or English.
5. If amounts are hidden, they are masked on the server and never reach the browser.

### Importing and calculating the portfolio

```mermaid
flowchart LR
  ib["<b>Interactive Brokers</b><br>Flex download or XML"] --> flex["<b>flex, importing</b><br>says what is missing"]
  dg["<b>DeGiro</b><br>three CSV files"] --> degiro["<b>degiro</b><br>counts the lines it<br>does not recognise"]
  otros["<b>Other brokers</b><br>form or CSV"] --> manual["<b>manual</b><br>checks numbers and dates"]
  flex & degiro & manual --> pg[("<b>PostgreSQL</b><br>entries, positions,<br>prices and currencies")]
  pg --> c["<b>Portfolio</b><br>in euros"]
  pg --> q["<b>Reconciliation</b><br>entries against the<br>broker's snapshot"]
  pg --> f["<b>Tax</b><br>FIFO, Spanish income tax,<br>Excel and PDF"]
```

Importing the same file twice does not duplicate entries. If a stored entry arrives with different amounts, it is not overwritten: it is
flagged for review.

### External data

| Data | Source | Sign-up needed? | When it is requested |
|---|---|---|---|
| Portfolio | Interactive Brokers | Yes: be a client and create a Flex token | On start, daily from 8:00 Madrid time and with the update button |
| Currencies | ECB | No | On start, daily from 8:00 Madrid time and with the update button |
| Rates, dollar, metals and stock markets | National Bank of Poland, US Treasury and Fed, World Bank and OECD | No | On start, daily from 8:00 Madrid time and with the update button |
| Live metals | gold-api.com | No | Every minute; hourly while the market is closed |
| US quotes | Finnhub | Yes: free account and key | Continuously while the market is open and once after the close |
| Catalogue closing prices | EODHD | Yes: free account and key | 15 companies a day |
| News, insiders and accounts | SEC | No: a contact email is enough | On start and every 6 hours |
| List of securities | OpenFIGI | No | On start and daily, if older than 30 days |

Each task takes a PostgreSQL lock, so the same download never runs twice at once. No service receives the portfolio. Asking the AI to
analyse a security you own does give a hint about it, and the screen says so before sending.

### Analysing a company with AI

The AI proposes; the program checks and does the calculations.

```mermaid
%%{init: {"flowchart": {"wrappingWidth": 420}}}%%
flowchart TD
  a1["<b>1. Documentation</b><br>reads the official website and the SEC, Claude only<br><i>Program: filters addresses and keeps only what is quoted</i>"]
  a2["<b>2. Data</b><br>extracts figures with their date and exact quote<br><i>Program: drops the figure if the quote is not found</i>"]
  a3["<b>3. Drill holes or Exploration</b><br>copies the published tables<br><i>Program: checks rows, calculates and draws</i>"]
  a4["<b>4. Geology, Finance and Risks</b><br>three reports; none sees the other two<br><i>Program: flags unsupported facts</i>"]
  a5["<b>5. Company</b><br>stage, timeline, shareholders and management<br><i>Program: looks for false quotes and contradictions</i>"]
  a6["<b>6. Valuation or Cash</b><br>proposes the assumptions, not the result<br><i>Program: does the calculations or returns the assumptions</i>"]
  a7["<b>7. Contrarian and Auditor</b><br>one tries to break the analysis; the other reviews it"]
  a8["<b>8. Cover</b><br>sums it up<br><i>Program: points out figures with no source</i>"]
  a1 --> a2 --> a3 --> a4 --> a5 --> a6 --> a7 --> a8
```

The program sets the order, not a model. Only the step that looks for documents can open pages, and no agent ever sees the portfolio. Each step is saved when it finishes, so
an interrupted analysis resumes where it stopped. Before each request the maximum cost is worked out, and the analysis stops if it
would exceed the limit. The person's own notes are never sent to the AI. More detail, in Spanish, in [docs/agentes.md](docs/agentes.md).

### Safeguards

- **Access:** scrypt passwords, a limit on attempts and 7-day sessions. The application can only be opened from the computer it runs on.
- **Keys:** kept in a file apart from the database. Once saved, they are never shown again.
- **Containers:** `app`, `copias` and `actualizar` run without special privileges. `db` and `copias` have no Internet access.
- **Browser:** the content policy only allows the application's own files.
- **Errors:** logs carry types and codes, not amounts, emails or keys.
- **New domains:** `tests/test_privacy.py` fails if the code mentions one that has not been approved.

More detail, including accepted risks, in Spanish, in [docs/seguridad.md](docs/seguridad.md).

## Reglas del código

- Los apuntes no se editan ni se borran: se anulan.
- Un dato que falta se muestra como ausente y genera un aviso. No se estima en silencio.
- Los importes usan `Decimal`, nunca coma flotante.
- Toda consulta filtra por usuario.

## Límites conocidos

- La cartera de Interactive Brokers muestra las posiciones que declara el bróker. El cuadre
  avisa si las operaciones importadas no las explican.
- El catálogo no cubre todas las mineras y petroleras cotizadas ni todos sus proyectos menores. «Valores» pregunta
  solo por las que están en cartera y no se han podido clasificar.
- La concentración no reparte el valor de una compañía entre sus proyectos: no hay un dato fiable.
- El efectivo de las cuentas manuales no se lleva.
- El límite de intentos de acceso se guarda en memoria: sirve para un solo proceso.

## Licencia

[GNU AGPL 3.0](LICENSE). Puedes usar, cambiar y compartir la aplicación. Si distribuyes una versión modificada, o la ofreces
por Internet, tienes que ofrecer también su código con esta licencia. Las letras de `cartera/static/fonts` tienen la suya, la
SIL Open Font License.

La aplicación ordena y calcula información. No es asesoramiento financiero ni fiscal, y se ofrece sin garantía.

## Licence

[GNU AGPL 3.0](LICENSE). You may use, change and share the application. If you distribute a modified version, or offer it over
the Internet, you must also offer its source code under this licence. The fonts in `cartera/static/fonts` have their own, the
SIL Open Font License.

The application organises and calculates information. It is not financial or tax advice, and it comes with no warranty.
