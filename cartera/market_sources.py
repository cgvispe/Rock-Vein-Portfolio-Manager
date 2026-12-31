"""Descarga los datos públicos de mercado. Solo se llama durante la actualización.

Cada petición es igual para todos los usuarios: ninguna lleva valores, importes ni cuentas. Las
fuentes las aprobó el responsable el 27/12/2026; condiciones y límites, en docs/mercado.md.
"""

import csv
import io
import re
import time
from collections.abc import Callable
from datetime import date, datetime, timedelta

import httpx
from defusedxml.ElementTree import fromstring
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from . import fx, xlsx
from .market import CURRENCIES, HISTORY, SERIES
from .models import MarketPoint

GOLD = "https://api.nbp.pl/api/cenyzlota/{}/{}/?format=json"
TREASURY = (
    "https://home.treasury.gov/resource-center/data-chart-center/interest-rates/pages/xml"
    "?data={}&field_tdr_date_value={}"
)
# «Daily Indexes» del informe H.10; el identificador es del paquete ya preparado por la Fed.
DOLLAR = (
    "https://www.federalreserve.gov/datadownload/Output.aspx?rel=H10"
    "&series=122e3bcb627e8e53f1bf72a1a09cfb81&lastobs=&from={}&to={}"
    "&filetype=csv&label=include&layout=seriescolumn"
)
DOLLAR_COLUMN = "JRXWTFB_N.B"
METALS_PAGE = "https://www.worldbank.org/en/research/commodity-markets"
METALS_FILE = re.compile(
    re.escape("https://thedocs.worldbank.org/") + r"[\w/.-]+/CMO-Historical-Data-Monthly\.xlsx"
)
STOCKS = (
    "https://sdmx.oecd.org/public/rest/data/OECD.SDD.STES,DSD_STES@DF_FINMARK,4.0/"
    "CAN+USA+AUS+GBR.M.SHARE.IX.....?startPeriod={:%Y-%m}&format=csvfile"
)
RATES = {
    "real10": ("daily_treasury_real_yield_curve", "TC_10YEAR"),
    "tipo10": ("daily_treasury_yield_curve", "BC_10YEAR"),
}
# Nombre y unidad que debe tener cada columna: si cambian, mejor sin dato que con uno equivocado.
COLUMNS = {
    "plata": ("Silver", "($/troy oz)"), "platino": ("Platinum", "($/troy oz)"),
    "cobre": ("Copper", "($/mt)"), "niquel": ("Nickel", "($/mt)"), "estano": ("Tin", "($/mt)"),
    # También sirven para valorar petroleras.
    "brent": ("Crude oil, Brent", "($/bbl)"), "gas_ue": ("Natural gas, Europe", "($/mmbtu)"),
    "gas_us": ("Natural gas, US", "($/mmbtu)"),
    "aluminio": ("Aluminum", "($/mt)"), "zinc": ("Zinc", "($/mt)"), "plomo": ("Lead", "($/mt)"),
    "hierro": ("Iron ore, cfr spot", "($/dmtu)"), "carbon": ("Coal, Australian", "($/mt)"),
}
COUNTRIES = {"CAN": "bolsa_ca", "USA": "bolsa_us", "AUS": "bolsa_au", "GBR": "bolsa_gb"}
MAX_GOLD_DAYS = 92  # el banco polaco no admite periodos más largos

_pause: Callable[[float], None] = time.sleep

Rows = list[tuple[str, date, float]]


class SourceError(Exception):
    """La fuente ha respondido algo que no se reconoce. El texto se puede enseñar."""


def _get(url: str) -> httpx.Response:
    return httpx.get(url, timeout=60)


def _content(url: str) -> bytes:
    response = _get(url)
    response.raise_for_status()
    return response.content


def gold(since: date, today: date) -> Rows:
    """Eslotis por gramo. Se pasa a dólares por onza al leerlo."""
    out: Rows = []
    while since <= today:
        until = min(since + timedelta(days=MAX_GOLD_DAYS), today)
        response = _get(GOLD.format(since, until))
        if response.status_code != 404:  # 404: ningún día hábil en el periodo
            response.raise_for_status()
            out += [
                ("oro", date.fromisoformat(x["data"]), float(x["cena"])) for x in response.json()
            ]
        since = until + timedelta(days=1)
    return out


def parse_rates(xml: bytes, key: str, column: str) -> Rows:
    out: Rows = []
    for item in fromstring(xml).iter():
        if not item.tag.endswith("}properties"):
            continue
        cells = {c.tag.rpartition("}")[2]: c.text for c in item}
        day, value = cells.get("NEW_DATE"), cells.get(column)
        if day and value:
            out.append((key, datetime.fromisoformat(day).date(), float(value)))
    return out


def rates(since: date, today: date) -> Rows:
    out: Rows = []
    for key, (name, column) in RATES.items():
        found: Rows = []
        for year in range(since.year, today.year + 1):
            response = _get(TREASURY.format(name, year))
            # Los primeros días de enero el año nuevo todavía no existe.
            if response.status_code == 404 and found:
                continue
            response.raise_for_status()
            found += parse_rates(response.content, key, column)
        if not found:
            raise SourceError("El Tesoro de EE. UU. ha cambiado el formato de los tipos.")
        out += found
    return out


def parse_dollar(content: bytes) -> Rows:
    lines = list(csv.reader(io.StringIO(content.decode("utf-8-sig"))))
    head = next((i for i, x in enumerate(lines) if x and x[0] == "Time Period"), None)
    if head is None or DOLLAR_COLUMN not in lines[head]:
        raise SourceError("La Reserva Federal ha cambiado el formato del índice del dólar.")
    column = lines[head].index(DOLLAR_COLUMN)
    # Los festivos vienen con «ND», sin dato.
    return [
        ("dolar", date.fromisoformat(x[0]), float(x[column]))
        for x in lines[head + 1:] if len(x) > column and re.fullmatch(r"[\d.]+", x[column])
    ]


def dollar(since: date, today: date) -> Rows:
    url = DOLLAR.format(f"{since:%m/%d/%Y}", f"{today:%m/%d/%Y}")
    for _ in range(8):
        # La Fed prepara el archivo al pedirlo y, mientras tanto, contesta con uno vacío.
        if content := _content(url):
            return parse_dollar(content)
        _pause(2)
    raise SourceError("La Reserva Federal no ha preparado el archivo a tiempo.")


def parse_metals(book: bytes, since: date) -> Rows:
    rows = xlsx.rows(book, "Monthly Prices")
    head = next((i for i, x in enumerate(rows) if "Copper" in x.values()), None)
    if head is None:
        raise SourceError("El Banco Mundial ha cambiado el formato de los metales.")
    columns = {}
    for key, (name, unit) in COLUMNS.items():
        columns[key] = next(
            (c for c, text in rows[head].items()
             if text.strip() == name and rows[head + 1].get(c, "").strip() == unit), "",
        )
        if not columns[key]:
            raise SourceError(
                f"El Banco Mundial ha cambiado la columna de {SERIES[key].name}."
            )
    out: Rows = []
    for row in rows[head + 2:]:
        month = re.fullmatch(r"(\d{4})M(\d\d)", row.get("A", ""))
        if not month or (day := date(int(month[1]), int(month[2]), 1)) < since:
            continue
        for key, column in columns.items():
            if re.fullmatch(r"[\d.]*\d[\d.]*(E[+-]?\d+)?", row.get(column, "")):
                out.append((key, day, float(row[column])))
    return out


def metals(since: date, today: date) -> Rows:
    link = METALS_FILE.search(_content(METALS_PAGE).decode("utf-8", "replace"))
    if link is None:
        raise SourceError("El Banco Mundial ha movido el archivo de los metales.")
    return parse_metals(_content(link[0]), since)


def parse_stocks(content: bytes) -> Rows:
    out: Rows = []
    for x in csv.DictReader(io.StringIO(content.decode("utf-8-sig"))):
        key = COUNTRIES.get(x.get("REF_AREA", ""))
        if key and x.get("OBS_VALUE") and x["MEASURE"] == "SHARE" and x["BASE_PER"] == "2015":
            out.append((key, date.fromisoformat(f"{x['TIME_PERIOD']}-01"), float(x["OBS_VALUE"])))
    return out


def stocks(since: date, today: date) -> Rows:
    return parse_stocks(_content(STOCKS.format(since)))


# Cada fuente, con las series que trae.
SOURCES: dict[str, tuple[Callable[[date, date], Rows], tuple[str, ...]]] = {
    "Oro (Banco Nacional de Polonia)": (gold, ("oro",)),
    "Tipos (Tesoro de EE. UU.)": (rates, tuple(RATES)),
    "Dólar (Reserva Federal)": (dollar, ("dolar",)),
    "Metales (Banco Mundial)": (metals, tuple(COLUMNS)),
    "Bolsas (OCDE)": (stocks, tuple(COUNTRIES.values())),
}


def currencies(session: Session, today: date) -> None:
    """El BCE ya se usa para la cartera; aquí hacen falta más años y más monedas."""
    codes = {k.upper() for k, s in SERIES.items() if s.group == CURRENCIES}
    fx.fill(session, {"USD", "PLN", *codes}, today - HISTORY)


def _since(session: Session, keys: tuple[str, ...], today: date) -> date | None:
    """Desde cuándo pedir, o None si ya está el último mes publicado."""
    latest = {key: day for key, day in session.execute(
        select(MarketPoint.series, func.max(MarketPoint.day))
        .where(MarketPoint.series.in_(keys)).group_by(MarketPoint.series)
    )}
    start = today - HISTORY
    monthly = SERIES[keys[0]].freq.unit == "meses"
    if len(latest) < len(keys):
        return start.replace(day=1) if monthly else start
    oldest = min(latest.values())
    if monthly:
        before = today.replace(day=1) - timedelta(days=1)
        # Los organismos corrigen meses pasados: cuando hay que pedir, se pide todo.
        return None if oldest >= before.replace(day=1) else start.replace(day=1)
    return max(start, oldest - timedelta(days=7))


def store(session: Session, rows: Rows) -> None:
    unique = {(key, day): value for key, day, value in rows}
    values = [{"series": k, "day": d, "value": v} for (k, d), v in unique.items()]
    for i in range(0, len(values), 5000):
        query = insert(MarketPoint).values(values[i : i + 5000])
        session.execute(query.on_conflict_do_update(
            index_elements=["series", "day"], set_={"value": query.excluded.value}
        ))


def attempt(
    session: Session, errors: dict[str, str], name: str, work: Callable[[], None],
    describe: Callable[[Exception], str],
) -> None:
    """Una fuente. Si falla, se anota y se deshace lo suyo."""
    try:
        work()
        session.commit()
    except Exception as exc:
        session.rollback()
        errors[name] = str(exc) if isinstance(exc, SourceError) else describe(exc)


def update(session: Session, today: date, describe: Callable[[Exception], str]) -> dict[str, str]:
    """Actualiza cada fuente por separado y devuelve los fallos: uno no impide las demás."""
    errors: dict[str, str] = {}

    def download(fetch: Callable[[date, date], Rows], keys: tuple[str, ...]) -> None:
        since = _since(session, keys, today)
        if since is None:
            return
        rows = fetch(since, today)
        if since <= today - HISTORY and {r[0] for r in rows} != set(keys):
            raise SourceError("Faltan series en la respuesta.")
        store(session, rows)

    attempt(session, errors, "Divisas (Banco Central Europeo)",
            lambda: currencies(session, today), describe)
    for name, (fetch, keys) in SOURCES.items():
        attempt(session, errors, name,
                lambda fetch=fetch, keys=keys: download(fetch, keys),  # type: ignore[misc]
                describe)
    return errors
