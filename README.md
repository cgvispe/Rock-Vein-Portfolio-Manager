# Rock Vein Portfolio Manager

**English** · [Español](README.es.md)

An application to track and analyse a portfolio of mining, oil and commodity companies. It brings together what you hold at several brokers,
studies each company with AI agents that cite their sources, and estimates Spanish income tax. It runs on your computer, and your data stays
there. It does not send buy or sell orders.

![Overview of an analysis: basic questions, arguments for and against, and the source of each figure](docs/img/analisis.en.png)

*Overview of the example analysis. The company and its figures are made up.*

- [What it does](#what-it-does)
- [Before you use it](#before-you-use-it)
- [Installation](#installation)
- [First steps](#first-steps)
- [Connections](#connections)
- [Backups](#backups)
- [Updating](#updating)
- [Configuration](#configuration)
- [Development](#development)
- [Architecture](#architecture)
- [Known limits](#known-limits)
- [Contributing](#contributing)
- [Licence](#licence)

## What it does

| Screen | What it is for |
|---|---|
| Portfolio | Value in euros, history, return and breakdown by metal, country, stage and currency, with a map of its projects and a page for each company, which can bring YouTube videos |
| Analysis | A team of AI agents studies a company: geology, finances, risks and valuation. The program checks the quotes and does the calculations, and you can consult the documents it read |
| Screener | Filters a catalogue of more than 500 companies by metal, country, stage, cash and other signals |
| Ideas | Goes through the catalogue with fixed rules, without AI, and suggests a few companies to start researching |
| Market | Live prices of metals and US stocks, your own shares during the session, metal exchange hours, stocks and fund positions, and the trend of metals, the dollar, interest rates, currencies and stock markets |
| Watchlist | Follows companies you do not own, with their news and insider transactions |
| Tax | Estimates Spanish income tax: FIFO gains, repurchases, loss offsetting and simulated sales, with a report in Excel and PDF |
| Alerts | Warns you, inside the application, about prices, news, cash and concentration |

It is available in English and Spanish. A button masks the amounts so you can share screenshots, and the question mark opens the help.

This is a young project: check important figures before relying on them.

## Before you use it

- **This is not advice.** Nothing it shows is financial, tax or legal advice, or a recommendation to buy or sell. The AI analyses and the
  calculations may contain errors. You make your own decisions and are responsible for them.
- **Finnhub and EODHD prices are for your personal use.** Each person needs their own free key. Do not share the key or publish those prices,
  including in screenshots, charts or reports. Any other use has to be arranged with them. Check their terms, which may change:
  [EODHD](https://eodhd.com/help/personal-use) and [Finnhub](https://finnhub.io/terms-of-service).
- **The other sources have their own terms too.** Read them before redistributing their data.
- **AI costs money.** You pay the provider you choose. The application shows the estimated cost before sending and stops at a maximum per analysis.
- **Protect your computer.** The application does not encrypt your data. Turn on disk encryption, such as BitLocker on Windows, before loading yours.

The project is not affiliated with any of the companies or bodies named here.

## Installation

There are two ways. Both open the same application.

### With Docker, on Windows, Mac or Linux

You need [Docker Desktop](https://www.docker.com/products/docker-desktop/) running and [Git](https://git-scm.com/downloads). In a terminal:

```sh
git clone https://github.com/cgvispe/rock-vein-portfolio-manager.git
cd rock-vein-portfolio-manager
docker compose up -d --build
```

The first time takes a few minutes. Then open <http://localhost:8000>.

- To stop it: `docker compose down`. Your data and keys are kept. With `-v` they are **deleted**.
- If Docker Desktop opens when you log in, the application starts with it, unless you stopped it.

### Without Docker, as a Windows application

A folder that opens with a double click, with its own PostgreSQL and a Windows window. 64-bit Windows only.

1. Download `Rock-Vein-Windows.zip` from the [latest release](https://github.com/cgvispe/Rock-Vein-Portfolio-Manager/releases/latest).
2. Extract the whole folder and follow `LEEME.txt`, which includes instructions in English.

GitHub builds it from the code in `escritorio/` and tests it on Windows. To build your own, fork the repository, enable *Actions* and run “escritorio”.

It is not signed, so Windows shows a warning the first time. While the window is closed there are no alerts, backups or daily updates.

## First steps

1. Press "Sign in" and create your account, with a password of 12 characters or more. It stays on your computer. If you only want to look
   around, enter as a guest with a made-up portfolio.
2. In "Settings", choose the language and your tax residence.
3. Bring in your portfolio from "Import":
   - **Interactive Brokers:** with a Flex report. The steps are just below.
   - **DeGiro:** with the CSV files you download from its website ([docs/degiro.md](docs/degiro.md), in Spanish).
   - **Other brokers and banks:** by hand or with a CSV template. It works for shares, funds and private holdings.
4. Check in "Reconciliation" that the shares match those at your broker.

After importing, delete the report from your downloads folder.

### Preparing the Interactive Brokers report

In Client Portal, create an *Activity Flex Query* in XML, with `yyyyMMdd` dates and these sections:

| Section | Options | Essential fields |
|---|---|---|
| Trades | Executions | Transaction ID, Trade Date, Conid, Symbol, Asset Class, Currency, Quantity, Trade Price, Proceeds, IB Commission, IB Commission Currency, Taxes, Buy/Sell, ISIN, Multiplier |
| Cash Transactions | Detail | Transaction ID, Type, Date/Time, Amount, Currency, Conid, Symbol, Asset Class, Description |
| Corporate Actions | Detail | Transaction ID, Type, Date/Time, Quantity, Proceeds, Currency, Conid, Symbol, Asset Class |
| Transfers | — | Transaction ID, Date, Direction, Quantity, Cash Transfer, Currency, Conid, Symbol, Asset Class |
| Open Positions | Summary | Conid, Symbol, Asset Class, Currency, Quantity, Mark Price, Cost Basis Money, ISIN, Multiplier |
| Cash Report | — | Currency, Ending Cash |

If an essential field is missing, the import stops and says which one. For the full history, upload one report per year or use "Fetch earlier
years" in "Reconciliation", which needs the Interactive Brokers connection.

## Connections

They are all optional. You set them up in "Settings", which says where to get each one and what it costs.

| Connection | What for | What you need |
|---|---|---|
| Interactive Brokers | Downloading the portfolio every day and with the "Update" button | To be a client, a read-only Flex token and the query number |
| AI | Analyses, reading press releases, locating projects and the assistant | A Claude, OpenAI or Gemini key, or a compatible or local model |
| US SEC | News, insiders and published accounts | A contact email, preferably not your personal one |
| News feeds | Headlines from Newsfile and Mining Weekly | Nothing: they come switched on and can be switched off |
| Finnhub | Live US prices | A free account and its key |
| YouTube | Videos about each company, when you press "Search videos" | A Google account and a free key |
| EODHD | Last close and money traded for each share | A free account and its key |

Currencies, metals and the other market data need no key.

The AI does not receive your portfolio. It receives the company you ask it to analyse and its documents, which may hint at what you own. The
application shows you what it is about to send and asks you to confirm. If you ask it to locate projects on the map, it receives the names of
the companies you hold or follow that have projects not yet located, and the names of those projects, without saying which you own and
without amounts. What each service receives is in
[docs/seguridad.md](docs/seguridad.md), in Spanish.

## Backups

The application saves the database once a day, and "Settings" shows the date of the latest backup. With Docker they go to the `copias`
folder. In the Windows application, they are inside the data folder named in `LEEME.txt`.

- They contain your portfolio **unencrypted** and do not contain your keys. Do not upload or send them.
- They are on the same disk as the data. Take one to an encrypted external disk from time to time.
- The documents of the analyses are kept separately, only once, in `copias/documentos`. If you move the backups, take that folder too.
- It keeps the last 14 daily backups, the first one of each of the last 12 months, and the last five taken before updating and before
  restoring.

To go back to a backup:

- **Docker on Windows:** open `Restaurar.cmd`. It asks for the file and then for `SI` to confirm.
- **Docker on another system:** `docker compose stop app && docker compose run --rm copias restaurar && docker compose up -d`.
- **Windows application:** close the window and drag the backup onto `Restaurar copia.cmd`. This also brings your data over from Docker.

The backup is first loaded into a separate database. If it cannot be read, your current data is left untouched.

## Updating

- **Docker on Windows:** double-click `Actualizar.cmd`. It makes a backup first and, if it cannot, it does not update. Your data and keys are kept.
- **Docker on another system:** `git pull && docker compose run --rm copias ahora actualizar && docker compose up -d --build`.
- **Windows application:** close the window and replace the folder with the new one. Your data is in a different folder.

## Configuration

Connection keys are entered in "Settings" and take effect immediately. The first account created manages them, and each change asks for its
password. They can also go in an `.env` file next to `compose.yaml`, which Git ignores; you then need to run `docker compose up -d`. What is
saved in "Settings" takes precedence over `.env`.

| Variable | Use |
|---|---|
| `DATABASE_URL` | PostgreSQL |
| `SESSION_SECRET` | At least 32 random characters; optional locally |
| `SETTINGS_FILE` | File where "Settings" stores the keys. `compose.yaml` already sets it; without it, "Settings" does not let you enter them |
| `FLEX_TOKEN`, `FLEX_QUERY_ID`, `FLEX_USER_EMAIL` | Interactive Brokers |
| `AI_PROVIDER`, `AI_URL`, `AI_MODEL`, `AI_KEY`, `AI_USER_EMAIL`, `AI_PRICE_INPUT`, `AI_PRICE_OUTPUT`, `AI_MAX_USD`, `AI_SEARCH_MODEL`, `AI_SEARCH_PRICE_INPUT`, `AI_SEARCH_PRICE_OUTPUT` | AI analysis; see [docs/agentes.md](docs/agentes.md) |
| `AI2_…`, `AI3_…` and so on, with the same names except the search ones | Other AIs to compare analyses. "Add an AI" in "Settings" is easier |
| `SEC_CONTACT` | Contact email for the SEC; see [docs/fuentes-noticias.md](docs/fuentes-noticias.md) |
| `NEWS_FEEDS` | `no` stops reading the news feeds |
| `EODHD_KEY` | EODHD; see [docs/agentes.md](docs/agentes.md#precio-de-la-acción) |
| `FINNHUB_KEY` | Finnhub; see [docs/ideas.md](docs/ideas.md#cotización) |
| `YOUTUBE_KEY` | YouTube; see [docs/videos.md](docs/videos.md) |
| `COPIES_DIR` | Backup folder, used to show in "Settings" the date of the latest one. `compose.yaml` already sets it |
| `ALLOWED_HOSTS` | The application's domain; required outside your own computer |
| `OWN_COMPUTER=1` | Allows creating the first account on screen and entering as a guest. Only for your own computer: on a server, the first account would go to whoever arrived first. It has no effect without `INSECURE_HTTP=1` |
| `INSECURE_HTTP=1` | Allows use without HTTPS, only on your own computer |

For now it is meant to be used on your own computer. Before hosting it on the Internet, read what is missing in
[docs/seguridad.md](docs/seguridad.md), in Spanish.

## Development

The code, its comments and the `docs` folder are in Spanish. You need Python 3.12 or later and PostgreSQL 16.

```sh
pip install --require-hashes -r requirements-dev.txt
export PYTHONPATH=.
export DATABASE_URL=postgresql://user:password@localhost:5432/rock
export INSECURE_HTTP=1
alembic upgrade head
python -m cartera.jobs create-user email@example.com   # asks for a password
uvicorn cartera.asgi:app                               # updates the data on start and every day
```

To check a change, use an empty database whose name ends in `_test`, because the tests wipe it:

```sh
export TEST_DATABASE_URL=postgresql://user:password@localhost:5432/rock_test
ruff check . && mypy cartera && pytest -q && pip-audit
```

### Code rules

- Do not use real data: no reports, keys or screenshots. The tests use `tests/fixtures`, which is fictional.
- Missing data is shown as missing and raises a warning. It is never silently estimated.
- Amounts use `Decimal`, never floating point.
- Ledger entries are not edited or deleted: they are voided.
- Every query filters by user.
- Texts are written in Spanish and then translated ([docs/idioma.md](docs/idioma.md)).
- This README has a Spanish version, `README.es.md`. If you change one, change the other.
- A new connection is added in `cartera/connections.py` and must meet the requirements in [docs/seguridad.md](docs/seguridad.md).

### Dependencies

They are pinned with hashes. Edit `pyproject.toml` and run with [uv](https://docs.astral.sh/uv/) (add `--upgrade` to raise versions):

```sh
uv pip compile --universal --python-version 3.12 --generate-hashes pyproject.toml -o requirements.txt
uv pip compile --universal --python-version 3.12 --generate-hashes --extra dev -c requirements.txt pyproject.toml -o requirements-dev.txt
uv pip compile --python-platform windows --python-version 3.14 --generate-hashes -c requirements.txt pyproject.toml requirements-escritorio.in -o requirements-escritorio.txt
```

### Company catalogue

`cartera/data/catalogo.json` links each company to its projects: metals (main one first), country, stage, ownership, source and date checked.
Each security is recognised by ISIN, by symbol and market, or by its full name. What a person corrects is stored in their database, and a new version
of the catalogue leaves it alone. `cartera/data/webs.json` holds the official website of companies whose projects have not been checked yet; when
you move one to the catalogue, remove it from there.

To add or review companies:

- Take the data from the company's own website or press releases and link to that page. Do not use SEDAR+, ASX or TSX: their terms do not allow
  downloading or redistributing the data.
- If the source does not give the ownership, leave out `stake`. If it does not give the stage, use `Sin dato`.
- If the stage comes from a public register with an open licence, such as MINEDEX, its address goes in `stage_source`, not in
  `source`: the analyses read `source` as the company's website.
- Keep the `key` values: users' corrections depend on them.
- Do not add a company because it is in someone's portfolio: the git history would reveal it.

### Resources and drilling in Australia

`cartera/data/australia.json` comes from the tables in Geoscience Australia's [2025 exploration review](https://www.ga.gov.au/amer2025),
© Commonwealth of Australia (Geoscience Australia) 2026, under the CC BY 4.0 licence. It ships with the application, which does not connect to that site.

### Map of projects

`cartera/data/coordenadas.json` locates two in five projects of the catalogue: `company/project`, latitude, longitude and register. Positions come
from the USGS (public domain), Wikidata (CC0), the Government of Western Australia's MINEDEX (CC BY 4.0), Natural Resources Canada
([Open Government Licence](https://open.canada.ca/en/open-government-licence-canada)) and the
[ICMM Global Mining Dataset](https://www.icmm.com/global-datasets/mining-metals-facilities) Version 2 (November 2026), © ICMM, licensed under
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), from which a selection is taken and coordinates are rounded. A project is included if its name, country and
owner match; if the register does not name the owner, it is checked one by one. Some that no register lists come from the company's technical
report or a government portfolio, and carry its address instead of a register. Anything not found is shown as “No known location”, never at an
approximate place. The background, `cartera/static/mapa_detalle.json`, is from [Natural Earth](https://www.naturalearthdata.com), in the public
domain.

Each person can add or correct locations in `/ubicaciones` (`project_places`), typed (`coordinates` reads decimals, degrees and UTM) or, on request,
searched for with Claude on each company's official website and the SEC (`locate`). The program saves what the AI finds only if the coordinates
are written in a document opened in that same reply and fall in the project's country. The same request fills in missing deposit type, geology,
resources and reserves (`findings`, `project_facts`): every figure must be in the quoted row, and tonnes, grade and content must agree. SEDAR+ and ASX are not read: they do not allow programs.

`cartera/data/geologia.json` holds what the map shows about each project, where known. Deposit type, age and rocks come from USGS tables (Open-File
Reports 2005-1294, 2008-1155, 2009-1034 and 2009-1252, public domain); the geological setting, from Western Australia's tectonic units (DMIRS-084,
CC BY 4.0) or the company; measured, indicated and inferred resources, from each company's own page, linked and dated. Nothing is estimated: what
is not published is left out. It all ships with the application, which does not connect to those sites.

### More documentation

These documents are in Spanish.

| Topic | Document |
|---|---|
| AI analysis and assistant | [agentes.md](docs/agentes.md), [asistente.md](docs/asistente.md) |
| Market data and its sources | [mercado.md](docs/mercado.md), [fuentes-precios.md](docs/fuentes-precios.md), [fuentes-noticias.md](docs/fuentes-noticias.md) |
| Screener, ideas and alerts | [screener.md](docs/screener.md), [ideas.md](docs/ideas.md), [alertas.md](docs/alertas.md) |
| Tax | [fiscalidad.md](docs/fiscalidad.md) |
| Importing from DeGiro | [degiro.md](docs/degiro.md) |
| Security and privacy | [seguridad.md](docs/seguridad.md) |
| Help, languages and trademarks | [ayuda.md](docs/ayuda.md), [idioma.md](docs/idioma.md), [marcas.md](docs/marcas.md) |

## Architecture

It is a Python web application that runs entirely on each person's own computer, with Docker or as a Windows application. It keeps the portfolio in a
local PostgreSQL database and only connects to the services listed in this section. It does not send buy or sell orders.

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
    youtube["<b>YouTube</b><br>Only when you press &quot;Search videos&quot;;<br>off by default"]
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
| Connections | httpx, websockets, defusedxml, pypdf | Downloads, safe XML parsing and reading the copper bulletin and the PDFs the AI opens |
| Interface | HTML, CSS and library-free JavaScript | Charts, map, search and live prices |
| Bundled data | JSON and Markdown in `cartera/data` | Company catalogue, translation and help |

### Modules

An arrow means "uses". These are the main dependencies. The groups are only for explanation: in the code, all modules sit
together in `cartera/`.

```mermaid
flowchart TD
  entrada["<b>Entry, access and settings</b><br>web, asgi, jobs, auth,<br>local, tabs, i18n, links,<br>connections, keys,<br>config, copies, handbook"]
  fiscal["<b>Tax</b><br>tax, tax_es, tax_zones,<br>tax_report, xlsx"]
  ideas["<b>Ideas and alerts</b><br>ideas, screener, watch,<br>alerts, mine"]
  informe["<b>Analysis report</b><br>report, report_company,<br>chapters, remarks"]
  cartera["<b>Portfolio and import</b><br>flex, importing, degiro,<br>manual, companies,<br>tickers, portfolio,<br>panel, places,<br>coordinates, refresh,<br>australia"]
  mercado["<b>Market and data</b><br>fx, market,<br>market_sources, metals,<br>prices, stream, trail,<br>live, closes,<br>quotes, symbols, sec,<br>wires, accounts, funds,<br>technical, videos, venues,<br>bourses, cochilco, cftc"]
  ia["<b>AI analysis</b><br>ai, gather, locate,<br>findings, agents,<br>brief, notes, assistant,<br>studies, sources, usage, criteria,<br>guidance, versus"]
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
    hijas["analysis_sources<br>source_copies<br>ai_calls<br>study_notes"]
    reglas["alert_rules"]
    avisos["alerts"]
    otras["watches, watchlists<br>watchlist_items, screens<br>idea_searches<br>project_edits, project_places,<br>project_facts<br>import_runs<br>videos, video_searches,<br>video_images"]
    notas["note_reviews"]
  end
  subgraph publicas["Public, the same for everyone"]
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

- Ledger entries are never edited or deleted: they are voided with `voided_at`.
- `broker_positions` stores what Interactive Brokers reports on each date, and the "Cuadre" (reconciliation) screen compares it with the entries.
- `source_copies` holds in full each document read for an analysis. Analyses that come from another one share the copy (`sources`).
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
| London metal closes, lithium and copper stocks | Cochilco (Chilean Copper Commission), a daily PDF | No | On start, daily from 8:00 Madrid time and with the update button |
| Fund positions in metals futures | CFTC | No | On start, daily from 8:00 Madrid time and with the update button |
| Live metals | gold-api.com | No | Every 30 seconds with “Market” open, every minute without it, and hourly while the market is closed |
| US quotes | Finnhub | Yes: free account and key | While the market is open, 50 securities streaming and the rest in rounds; once more after the close |
| Catalogue closing prices | EODHD | Yes: free account and key | 15 companies a day |
| News, insiders and accounts | SEC | No: a contact email is enough | On start and every 6 hours |
| News headlines | Newsfile and Mining Weekly | No | Newsfile every 20 minutes; Mining Weekly every 3 hours |
| Videos | YouTube | Yes: Google account and free key | Only when you press "Search videos" |
| List of securities | OpenFIGI | No | On start and daily, if older than 30 days |

Each task takes a PostgreSQL lock, so the same download never runs twice at once. No service receives the portfolio. Asking the AI to
analyse a security you own, or to locate your projects, does give a hint about it, and the screen says so before sending.

### Analysing a company with AI

The AI proposes; the program checks and does the calculations.

```mermaid
%%{init: {"flowchart": {"wrappingWidth": 420}}}%%
flowchart TD
  a1["<b>1. Documentation</b><br>reads the official website and the SEC, Claude only<br><i>Program: filters addresses and gives the agents only what is quoted</i>"]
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

- **Access:** scrypt passwords, a limit on attempts and 7-day sessions. The application can only be opened from the computer it runs on, where the first account is created on screen. A guest only sees a made-up portfolio and cannot change anything.
- **Keys:** kept in a file apart from the database. Once saved, they are never shown again.
- **Containers:** `app`, `copias` and `actualizar` run without special privileges. `db` and `copias` have no Internet access. The Windows application lacks that isolation: it runs with your user's permissions.
- **Browser:** the content policy only allows the application's own files.
- **Errors:** logs carry types and codes, not amounts, emails or keys.
- **New domains:** `tests/test_privacy.py` fails if the code mentions one that has not been approved.

More detail, including accepted risks, in Spanish, in [docs/seguridad.md](docs/seguridad.md).

## Known limits

- Tax only covers Spain. For other countries it calculates nothing.
- Insider transactions come only from the SEC. News comes from the SEC, one newswire and one press website: many announcements made only in Canada, Australia or the United Kingdom are missing.
- Live prices cover only metals and the US stock market. The rest are closing prices.
- The catalogue does not cover every listed mining and oil company, or all their minor projects.
- The Interactive Brokers portfolio shows the positions the broker reports. "Reconciliation" warns if the imported transactions do not explain them.
- The portfolio history comes from the imported reports: with only one there is no line to draw.
- Concentration does not split a company's value among its projects: there is no reliable figure.
- Cash in manual accounts is not tracked.
- Connections that use keys belong to a single person per installation.
- A forgotten password cannot be recovered.

## Contributing

Ideas, fixes and new companies for the catalogue are welcome. Read [CONTRIBUTING.md](CONTRIBUTING.md#contributing) first, and never upload
real data from your portfolio.

## Licence

[GNU AGPL 3.0](LICENSE). You can use, change and share the application. If you distribute a modified version, or let others use it over a
network, you must offer them its source code under the same licence. It comes with no warranty.
