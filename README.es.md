# Rock Vein Portfolio Manager

[English](README.md) · **Español**

Aplicación para llevar y analizar una cartera de compañías mineras, petroleras y de materias primas. Reúne lo que tienes en varios
brókers, estudia cada compañía con agentes de IA que citan sus fuentes y estima los impuestos en España. Funciona en tu ordenador, y
tus datos se quedan en él. No envía órdenes de compra o venta.

![Resumen de un análisis: preguntas básicas, argumentos a favor y en contra, y la fuente de cada dato](docs/img/analisis.es.png)

*Resumen del análisis de ejemplo. La compañía y sus cifras son inventadas.*

- [Qué hace](#qué-hace)
- [Antes de usarla](#antes-de-usarla)
- [Instalación](#instalación)
- [Primeros pasos](#primeros-pasos)
- [Conexiones](#conexiones)
- [Copias de seguridad](#copias-de-seguridad)
- [Actualizar](#actualizar)
- [Configuración](#configuración)
- [Desarrollo](#desarrollo)
- [Arquitectura](#arquitectura)
- [Límites conocidos](#límites-conocidos)
- [Colaborar](#colaborar)
- [Licencia](#licencia)

## Qué hace

| Pantalla | Para qué sirve |
|---|---|
| Cartera | Valor en euros, evolución, rentabilidad y reparto por metal, país, fase y divisa, con un mapa de sus proyectos y una ficha por compañía, que puede traer vídeos de YouTube |
| Análisis | Un equipo de agentes de IA estudia una compañía: geología, finanzas, riesgos y valoración. El programa comprueba las citas y hace las cuentas, y los documentos leídos se pueden consultar |
| Screener | Filtra un catálogo de más de 500 compañías por metal, país, fase, caja y otras señales |
| Ideas | Repasa el catálogo con reglas fijas, sin IA, y propone unas pocas compañías por donde empezar a investigar |
| Mercado | Precios en directo de metales y de la bolsa de EE. UU., tus valores en la sesión, horarios de las bolsas de metales, inventarios y posiciones de los fondos, y la tendencia de metales, dólar, tipos, divisas y bolsas |
| Seguimiento | Vigila compañías que no tienes, con sus noticias y las compras y ventas de sus directivos |
| Fiscalidad | Estima el IRPF: ganancias por FIFO, recompras, compensaciones y simulación de ventas, con un informe en Excel y PDF |
| Alertas | Avisa, dentro de la aplicación, de precios, noticias, caja y concentración |

Está en español y en inglés. Un botón tapa los importes para poder compartir capturas, y la ayuda se abre con el signo de interrogación.

Es un proyecto joven: revisa los datos importantes antes de usarlos.

## Antes de usarla

- **No es asesoramiento.** Nada de lo que muestra es asesoramiento financiero, fiscal ni legal, ni una recomendación de comprar o vender.
  Los análisis de la IA y las cuentas pueden tener errores. Tú decides, y tú respondes de lo que decides.
- **Los precios de Finnhub y EODHD son para tu uso personal.** Cada persona necesita su propia clave gratuita. No compartas la clave ni
  publiques esos precios, tampoco en capturas, gráficos o informes. Para otro uso hay que contratarlo con ellos. Consulta sus condiciones,
  que pueden cambiar: [EODHD](https://eodhd.com/help/personal-use) y [Finnhub](https://finnhub.io/terms-of-service).
- **Las demás fuentes tienen también sus condiciones.** Míralas antes de redistribuir sus datos.
- **La IA cuesta dinero.** Se paga al proveedor que elijas. La aplicación enseña el coste estimado antes de enviar y se para en un máximo por análisis.
- **Protege tu ordenador.** Los datos no van cifrados por la aplicación. Activa el cifrado del disco, como BitLocker en Windows, antes de cargar los tuyos.

El proyecto no está afiliado a ninguna de las empresas y organismos que se nombran aquí.

## Instalación

Hay dos formas. Las dos abren la misma aplicación.

### Con Docker, en Windows, Mac o Linux

Necesitas [Docker Desktop](https://www.docker.com/products/docker-desktop/) abierto y [Git](https://git-scm.com/downloads). En una terminal:

```sh
git clone https://github.com/cgvispe/rock-vein-portfolio-manager.git
cd rock-vein-portfolio-manager
docker compose up -d --build
```

La primera vez tarda unos minutos. Después abre <http://localhost:8000>.

- Para pararla: `docker compose down`. Los datos y las claves se conservan. Con `-v` **se borran**.
- Si Docker Desktop se abre al iniciar sesión, la aplicación arranca con él, salvo que la hayas parado.

### Sin Docker, como aplicación de Windows

Una carpeta que se abre con doble clic, con su propio PostgreSQL y una ventana de Windows. Solo para Windows de 64 bits.

1. Descarga `Rock-Vein-Windows.zip` de la [última versión](https://github.com/cgvispe/Rock-Vein-Portfolio-Manager/releases/latest).
2. Extrae la carpeta entera y sigue `LEEME.txt`.

GitHub la monta con el código de `escritorio/` y la prueba en Windows. Para montar la tuya, haz un *fork*, activa *Actions* y lanza «escritorio».

No está firmada, así que Windows avisa la primera vez. Con la ventana cerrada no hay alertas, copias ni actualización diaria.

## Primeros pasos

1. Pulsa «Entrar» y crea tu cuenta, con una contraseña de 12 caracteres o más. Se queda en tu ordenador. Si solo quieres mirar, entra de
   invitado con una cartera inventada.
2. En «Ajustes», elige el idioma y tu residencia fiscal.
3. Trae tu cartera desde «Importar»:
   - **Interactive Brokers:** con un informe Flex. Los pasos están justo debajo.
   - **DeGiro:** con los archivos CSV que descargas de su web ([docs/degiro.md](docs/degiro.md)).
   - **Otros brókers y bancos:** a mano o con una plantilla CSV. Sirve para acciones, fondos y participaciones privadas.
4. Comprueba en «Cuadre» que los títulos coinciden con los de tu bróker.

Después de importar, borra el informe de la carpeta de descargas.

### Preparar el informe de Interactive Brokers

En Client Portal, crea una *Activity Flex Query* en XML, con fechas `yyyyMMdd`, y estas secciones:

| Sección | Opciones | Campos imprescindibles |
|---|---|---|
| Trades | Executions | Transaction ID, Trade Date, Conid, Symbol, Asset Class, Currency, Quantity, Trade Price, Proceeds, IB Commission, IB Commission Currency, Taxes, Buy/Sell, ISIN, Multiplier |
| Cash Transactions | Detail | Transaction ID, Type, Date/Time, Amount, Currency, Conid, Symbol, Asset Class, Description |
| Corporate Actions | Detail | Transaction ID, Type, Date/Time, Quantity, Proceeds, Currency, Conid, Symbol, Asset Class |
| Transfers | — | Transaction ID, Date, Direction, Quantity, Cash Transfer, Currency, Conid, Symbol, Asset Class |
| Open Positions | Summary | Conid, Symbol, Asset Class, Currency, Quantity, Mark Price, Cost Basis Money, ISIN, Multiplier |
| Cash Report | — | Currency, Ending Cash |

Si falta un campo imprescindible, la importación se detiene y dice cuál. Para tener el historial completo, sube un informe por año o usa
«Traer años anteriores» en «Cuadre», que necesita la conexión con Interactive Brokers.

## Conexiones

Todas son opcionales. Se configuran en «Ajustes», que dice dónde se consigue cada una y qué cuesta.

| Conexión | Para qué | Qué necesitas |
|---|---|---|
| Interactive Brokers | Descargar la cartera cada día y con el botón «Actualizar» | Ser cliente, una clave Flex, de solo lectura, y el número de consulta |
| IA | Análisis, lectura de notas de prensa, ubicación de proyectos y asistente | Una clave de Claude, OpenAI o Gemini, o un modelo compatible o local |
| SEC de EE. UU. | Noticias, directivos y cuentas publicadas | Un correo de contacto; mejor uno que no sea el personal |
| Canales de noticias | Titulares de Newsfile y Mining Weekly | Nada: vienen encendidos y se pueden apagar |
| Finnhub | Precios de EE. UU. en directo | Una cuenta gratuita y su clave |
| YouTube | Vídeos sobre cada compañía, al pulsar «Buscar vídeos» | Una cuenta de Google y una clave gratuita |
| EODHD | Último cierre y dinero negociado de cada acción | Una cuenta gratuita y su clave |

Las divisas, los metales y los demás datos de mercado no necesitan clave.

La IA no recibe tu cartera. Recibe la compañía que pides analizar y sus documentos, y eso puede dar una pista de lo que tienes. La
aplicación te enseña lo que va a enviar y te pide confirmarlo. Si le pides situar proyectos en el mapa, recibe los nombres de tus compañías,
en cartera y en seguimiento, que tienen proyectos sin situar, y los de esos proyectos, sin decir cuáles tienes y sin importes. Qué recibe cada servicio está en [docs/seguridad.md](docs/seguridad.md).

## Copias de seguridad

La aplicación guarda la base de datos una vez al día, y «Ajustes» dice de cuándo es la última copia. Con Docker quedan en la carpeta `copias`.
En la aplicación de Windows, dentro de la carpeta de datos que indica `LEEME.txt`.

- Llevan la cartera **sin cifrar** y no llevan las claves. No las subas ni las envíes.
- Están en el mismo disco que los datos. Lleva una de vez en cuando a un disco externo cifrado.
- Los documentos de los análisis van aparte, una sola vez, en `copias/documentos`. Si llevas las copias a otro sitio, lleva también esa carpeta.
- Se conservan las 14 últimas diarias, la primera de cada uno de los 12 últimos meses y las cinco últimas de antes de actualizar y de
  antes de restaurar.

Para volver a una copia:

- **Docker en Windows:** abre `Restaurar.cmd`.
- **Docker en otro sistema:** `docker compose stop app && docker compose run --rm copias restaurar && docker compose up -d`.
- **Aplicación de Windows:** cierra la ventana y arrastra la copia sobre `Restaurar copia.cmd`. También sirve para traer los datos de Docker.

La copia se monta primero en una base aparte. Si no se puede leer, los datos actuales no se tocan.

## Actualizar

- **Docker en Windows:** haz doble clic en `Actualizar.cmd`. Guarda antes una copia y, si no puede, no actualiza. Conserva los datos y las claves.
- **Docker en otro sistema:** `git pull && docker compose run --rm copias ahora actualizar && docker compose up -d --build`.
- **Aplicación de Windows:** cierra la ventana y cambia la carpeta por la nueva. Los datos están en otra.

## Configuración

Las claves de las conexiones se escriben en «Ajustes» y valen al momento. Las administra la primera cuenta creada, y cada cambio pide
su contraseña. También se pueden poner en un archivo `.env` junto a `compose.yaml`, que Git ignora; entonces hay que ejecutar
`docker compose up -d`. Lo guardado en «Ajustes» manda sobre `.env`.

| Variable | Uso |
|---|---|
| `DATABASE_URL` | PostgreSQL |
| `SESSION_SECRET` | Al menos 32 caracteres aleatorios; opcional en local |
| `SETTINGS_FILE` | Archivo donde «Ajustes» guarda las claves. `compose.yaml` ya lo pone; sin él, «Ajustes» no deja escribirlas |
| `FLEX_TOKEN`, `FLEX_QUERY_ID`, `FLEX_USER_EMAIL` | Interactive Brokers |
| `AI_PROVIDER`, `AI_URL`, `AI_MODEL`, `AI_KEY`, `AI_USER_EMAIL`, `AI_PRICE_INPUT`, `AI_PRICE_OUTPUT`, `AI_MAX_USD`, `AI_SEARCH_MODEL`, `AI_SEARCH_PRICE_INPUT`, `AI_SEARCH_PRICE_OUTPUT` | Análisis con IA; ver [docs/agentes.md](docs/agentes.md) |
| `AI2_…`, `AI3_…` y siguientes, con los mismos nombres salvo los de búsqueda | Otras IA para comparar análisis. Es más cómodo «Añadir una IA» en «Ajustes» |
| `SEC_CONTACT` | Correo de contacto para la SEC; ver [docs/fuentes-noticias.md](docs/fuentes-noticias.md) |
| `NEWS_FEEDS` | `no` deja de leer los canales de noticias |
| `EODHD_KEY` | EODHD; ver [docs/agentes.md](docs/agentes.md#precio-de-la-acción) |
| `FINNHUB_KEY` | Finnhub; ver [docs/ideas.md](docs/ideas.md#cotización) |
| `YOUTUBE_KEY` | YouTube; ver [docs/videos.md](docs/videos.md) |
| `COPIES_DIR` | Carpeta de las copias, para decir en «Ajustes» de cuándo es la última. `compose.yaml` ya lo pone |
| `ALLOWED_HOSTS` | Dominio de la aplicación; obligatorio fuera de local |
| `OWN_COMPUTER=1` | Deja crear la primera cuenta en pantalla y entrar de invitado. Solo para tu ordenador: en un servidor, la primera cuenta sería de quien llegase antes. Sin `INSECURE_HTTP=1` no tiene efecto |
| `INSECURE_HTTP=1` | Permite usarla sin HTTPS, solo en tu ordenador |

Hoy está pensada para usarse en tu ordenador. Antes de alojarla en Internet, lee lo que falta en [docs/seguridad.md](docs/seguridad.md).

## Desarrollo

El código, sus comentarios y la carpeta `docs` están en español. Necesitas Python 3.12 o posterior y PostgreSQL 16.

```sh
pip install --require-hashes -r requirements-dev.txt
export PYTHONPATH=.
export DATABASE_URL=postgresql://usuario:clave@localhost:5432/rock
export INSECURE_HTTP=1
alembic upgrade head
python -m cartera.jobs create-user correo@example.com   # pide una contraseña
uvicorn cartera.asgi:app                                # actualiza los datos al arrancar y cada día
```

Para comprobar un cambio, con una base de datos vacía cuyo nombre termine en `_test`, porque las pruebas la borran:

```sh
export TEST_DATABASE_URL=postgresql://usuario:clave@localhost:5432/rock_test
ruff check . && mypy cartera && pytest -q && pip-audit
```

### Reglas del código

- No uses datos reales: ni informes, ni claves, ni capturas. Las pruebas usan `tests/fixtures`, que es ficticio.
- Un dato que falta se muestra como ausente y genera un aviso. No se estima en silencio.
- Los importes usan `Decimal`, nunca coma flotante.
- Los apuntes no se editan ni se borran: se anulan.
- Toda consulta filtra por usuario.
- Los textos se escriben en español y se traducen ([docs/idioma.md](docs/idioma.md)).
- Este README tiene su versión en inglés, `README.md`. Si cambias uno, cambia el otro.
- Una conexión nueva se añade en `cartera/connections.py` y debe cumplir los requisitos de [docs/seguridad.md](docs/seguridad.md).

### Dependencias

Van fijadas con huella. Edita `pyproject.toml` y ejecuta con [uv](https://docs.astral.sh/uv/) (añade `--upgrade` para subir versiones):

```sh
uv pip compile --universal --python-version 3.12 --generate-hashes pyproject.toml -o requirements.txt
uv pip compile --universal --python-version 3.12 --generate-hashes --extra dev -c requirements.txt pyproject.toml -o requirements-dev.txt
uv pip compile --python-platform windows --python-version 3.14 --generate-hashes -c requirements.txt pyproject.toml requirements-escritorio.in -o requirements-escritorio.txt
```

### Catálogo de compañías

`cartera/data/catalogo.json` relaciona cada compañía con sus proyectos: metales (el principal primero), país, fase, participación, fuente y
fecha de consulta. Cada valor se reconoce por ISIN, por símbolo y mercado o por el nombre completo. Lo que corrige una persona se guarda en su
base de datos, y una versión nueva del catálogo no lo toca. `cartera/data/webs.json` guarda la web oficial de compañías que aún no tienen
proyectos comprobados; al pasar una al catálogo, quítala de ahí.

Para añadir o revisar compañías:

- Toma los datos de la web o las notas de prensa de la propia compañía y enlaza esa página. No uses SEDAR+, ASX ni TSX: sus condiciones no
  permiten descargar o redistribuir los datos.
- Si la fuente no dice la participación, omite `stake`. Si no dice la fase, usa «Sin dato».
- Si la fase sale de un registro público con licencia abierta, como MINEDEX, su dirección va en `stage_source`, no en `source`:
  los análisis leen `source` como web de la compañía.
- Conserva las claves (`key`): las correcciones de los usuarios dependen de ellas.
- No añadas una compañía porque esté en la cartera de alguien: el historial de git lo revelaría.

### Recursos y sondeos de Australia

`cartera/data/australia.json` sale de las tablas de la [revisión de la exploración de 2025](https://www.ga.gov.au/amer2025) de Geoscience
Australia, © Commonwealth of Australia (Geoscience Australia) 2026, con licencia CC BY 4.0. Viene con la aplicación, que no se conecta a esa web.

### Mapa de proyectos

`cartera/data/coordenadas.json` sitúa dos de cada cinco proyectos del catálogo: `compañía/proyecto`, latitud, longitud y registro. Las posiciones salen
de USGS (dominio público), Wikidata (CC0), MINEDEX del Gobierno de Australia Occidental (CC BY 4.0), Recursos Naturales de Canadá
([Licencia de Gobierno Abierto](https://open.canada.ca/en/open-government-licence-canada)) y el
[ICMM Global Mining Dataset](https://www.icmm.com/global-datasets/mining-metals-facilities), versión 2 (noviembre de 2026), © ICMM, con licencia
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), del que se toma una selección con las coordenadas redondeadas. Un proyecto entra si coinciden el nombre, el país
y el dueño; si el registro no nombra al dueño, se comprueba uno a uno. Algunos que no están en ningún registro salen del informe técnico de la
compañía o de una publicación oficial, y llevan su dirección en lugar del registro. Lo que no consta sale como «Sin ubicación conocida», nunca en un sitio
aproximado. El fondo, `cartera/static/mapa_detalle.json`, es de [Natural Earth](https://www.naturalearthdata.com), de dominio público.

Cada persona puede añadir o corregir ubicaciones en `/ubicaciones` (`project_places`), escritas (`coordinates` lee decimales, grados y UTM) o, si lo
pide, buscadas con Claude en la web oficial de cada compañía y en la SEC (`locate`). El programa guarda lo que encuentra la IA solo si las coordenadas
aparecen escritas en un documento abierto en esa misma respuesta y caen en el país del proyecto. La misma petición completa el tipo de depósito, la
geología, los recursos y las reservas que falten (`findings`, `project_facts`): cada cifra tiene que estar en la fila citada, y las toneladas, la ley
y el contenido tienen que cuadrar. SEDAR+ y ASX no se leen: no admiten programas.

`cartera/data/geologia.json` guarda lo que el mapa enseña de cada proyecto, si se conoce. El tipo de depósito, la edad y las rocas salen de tablas
del USGS (Open-File Reports 2005-1294, 2008-1155, 2009-1034 y 2009-1252, de dominio público); el sistema geológico, de las unidades tectónicas de
Australia Occidental (DMIRS-084, CC BY 4.0) o de la compañía; los recursos medidos, indicados e inferidos, de la página de cada compañía, con
enlace y fecha. Nada se estima: lo que no está publicado no sale. Todo viene con la aplicación, que no se conecta a esas webs.

### Más documentación

| Tema | Documento |
|---|---|
| Análisis con IA y asistente | [agentes.md](docs/agentes.md), [asistente.md](docs/asistente.md) |
| Datos de mercado y sus fuentes | [mercado.md](docs/mercado.md), [fuentes-precios.md](docs/fuentes-precios.md), [fuentes-noticias.md](docs/fuentes-noticias.md) |
| Screener, ideas y alertas | [screener.md](docs/screener.md), [ideas.md](docs/ideas.md), [alertas.md](docs/alertas.md) |
| Fiscalidad | [fiscalidad.md](docs/fiscalidad.md) |
| Importar de DeGiro | [degiro.md](docs/degiro.md) |
| Seguridad y privacidad | [seguridad.md](docs/seguridad.md) |
| Ayuda, idiomas y marcas | [ayuda.md](docs/ayuda.md), [idioma.md](docs/idioma.md), [marcas.md](docs/marcas.md) |

## Arquitectura

Es una aplicación web en Python que se ejecuta entera en el ordenador de cada persona, con Docker o como aplicación de Windows. Guarda la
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
    youtube["<b>YouTube</b><br>Solo al pulsar «Buscar vídeos»;<br>apagado de inicio"]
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
| Conexiones | httpx, websockets, defusedxml, pypdf | Descargas, lectura segura de XML, del boletín del cobre y de los PDF que abre la IA |
| Interfaz | HTML, CSS y JavaScript sin bibliotecas | Gráficos, mapa, buscador y precios en directo |
| Datos incluidos | JSON y Markdown en `cartera/data` | Catálogo de compañías, traducción y ayuda |

### Módulos

Una flecha significa «usa». Son las dependencias principales. Los grupos solo sirven para explicarlo: en el código, todos los
módulos están juntos en `cartera/`.

```mermaid
flowchart TD
  entrada["<b>Entrada, acceso y ajustes</b><br>web, asgi, jobs, auth,<br>local, tabs, i18n, links,<br>connections, keys,<br>config, copies, handbook"]
  fiscal["<b>Fiscalidad</b><br>tax, tax_es, tax_zones,<br>tax_report, xlsx"]
  ideas["<b>Ideas y alertas</b><br>ideas, screener, watch,<br>alerts, mine"]
  informe["<b>Informe del análisis</b><br>report, report_company,<br>chapters, remarks"]
  cartera["<b>Cartera e importación</b><br>flex, importing, degiro,<br>manual, companies,<br>tickers, portfolio,<br>panel, places,<br>coordinates, refresh,<br>australia"]
  mercado["<b>Mercado y datos</b><br>fx, market,<br>market_sources, metals,<br>prices, stream, trail,<br>live, closes,<br>quotes, symbols, sec,<br>wires, accounts, funds,<br>technical, videos, venues,<br>bourses, cochilco, cftc"]
  ia["<b>Análisis con IA</b><br>ai, gather, locate,<br>findings, agents,<br>brief, notes, assistant,<br>studies, sources, usage, criteria,<br>guidance, versus"]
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
    hijas["analysis_sources<br>source_copies<br>ai_calls<br>study_notes"]
    reglas["alert_rules"]
    avisos["alerts"]
    otras["watches, watchlists<br>watchlist_items, screens<br>idea_searches<br>project_edits, project_places,<br>project_facts<br>import_runs<br>videos, video_searches,<br>video_images"]
    notas["note_reviews"]
  end
  subgraph publicas["Públicas, iguales para todos"]
    sec["<b>sec_filings</b><br>sec_companies<br>sec_accounts<br>insider_trades<br>sec_days, sec_runs"]
    canales["wire_notes<br>wire_feeds"]
    mercado["fx_rates, market_points<br>metal_prices"]
    cotiza["company_prices<br>price_points<br>company_closes<br>price_runs"]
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
- `source_copies` guarda entero cada documento leído para un análisis. Los análisis que salen de otro comparten la copia (`sources`).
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
| Cierres de metales en Londres, litio e inventarios de cobre | Cochilco (Comisión Chilena del Cobre), un PDF diario | No | Al arrancar, cada día desde las 8:00 y con «Actualizar» |
| Posiciones de los fondos en futuros de metales | CFTC | No | Al arrancar, cada día desde las 8:00 y con «Actualizar» |
| Metales en directo | gold-api.com | No | Cada 30 segundos con «Mercado» abierta, cada minuto sin ella y cada hora con el mercado cerrado |
| Cotizaciones de EE. UU. | Finnhub | Sí: cuenta y clave gratuitas | Con la bolsa abierta, 50 valores en continuo y el resto por vueltas; una más tras el cierre |
| Cierre del catálogo | EODHD | Sí: cuenta y clave gratuitas | 15 compañías al día |
| Noticias, insiders y cuentas | SEC | No: basta un correo de contacto | Al arrancar y cada 6 horas |
| Titulares de noticias | Newsfile y Mining Weekly | No | Newsfile cada 20 minutos; Mining Weekly cada 3 horas |
| Vídeos | YouTube | Sí: cuenta de Google y clave gratuita | Solo al pulsar «Buscar vídeos» |
| Lista de valores | OpenFIGI | No | Al arrancar y cada día, si tiene más de 30 días |

Cada tarea reserva un bloqueo de PostgreSQL, así que la misma descarga no se hace dos veces a la vez. Ningún servicio recibe la
cartera. Pedir a la IA que analice un valor propio o que sitúe tus proyectos da una pista de ella, y la pantalla lo avisa antes de enviar.

### Analizar una compañía con IA

La IA propone, y el programa comprueba y hace las cuentas.

```mermaid
%%{init: {"flowchart": {"wrappingWidth": 420}}}%%
flowchart TD
  a1["<b>1. Documentación</b><br>lee la web oficial y la SEC, solo con Claude<br><i>Programa: filtra direcciones y pasa a los agentes solo lo citado</i>"]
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

- **Acceso:** contraseñas con scrypt, límite de intentos y sesión de 7 días. La aplicación solo se abre desde el propio ordenador, y ahí la primera cuenta se crea en pantalla. El invitado solo ve una cartera inventada y no puede cambiar nada.
- **Claves:** en un archivo aparte de la base. Una vez guardadas no vuelven a la pantalla.
- **Contenedores:** `app`, `copias` y `actualizar` funcionan sin permisos especiales. `db` y `copias` no tienen salida a Internet. La aplicación de Windows no tiene ese aislamiento: usa los permisos de tu usuario.
- **Navegador:** la política de contenido solo permite archivos de la propia aplicación.
- **Errores:** los registros llevan tipos y códigos, no importes, correos ni claves.
- **Dominios nuevos:** `tests/test_privacy.py` falla si el código menciona uno sin aprobar.

El detalle, con los riesgos aceptados, está en [docs/seguridad.md](docs/seguridad.md).

## Límites conocidos

- La fiscalidad solo cubre España. Para otros países no calcula nada.
- Los movimientos de directivos salen solo de la SEC. Las noticias, de la SEC, una agencia y una web de prensa: faltan muchos anuncios hechos solo en Canadá, Australia o el Reino Unido.
- Los precios en directo son solo de metales y de la bolsa de EE. UU. Los demás son cierres.
- El catálogo no cubre todas las mineras y petroleras cotizadas ni todos sus proyectos menores.
- La cartera de Interactive Brokers muestra las posiciones que declara el bróker. «Cuadre» avisa si las operaciones importadas no las explican.
- La evolución de la cartera sale de los informes importados: con uno solo no hay línea que dibujar.
- La concentración no reparte el valor de una compañía entre sus proyectos: no hay un dato fiable.
- El efectivo de las cuentas manuales no se lleva.
- Las conexiones con claves son de una sola persona por instalación.
- No se puede recuperar la contraseña si se olvida.

## Colaborar

Se agradecen ideas, correcciones y compañías nuevas para el catálogo. Lee antes [CONTRIBUTING.md](CONTRIBUTING.md), y no subas nunca datos
reales de tu cartera.

## Licencia

[GNU AGPL 3.0](LICENSE). Puedes usar, cambiar y compartir la aplicación. Si distribuyes una versión modificada, o dejas que otros la usen a
través de una red, tienes que ofrecerles su código con la misma licencia. Se ofrece sin garantía.
