"""Boletín diario de la Comisión Chilena del Cobre: cierres de Londres, litio e inventarios.

Aprobado por el responsable el 31/12/2026. Es un PDF público, igual para todos: la petición no lleva
nada del usuario. Como el texto de un PDF puede leerse mal, cada cifra se contrasta con otra del
propio boletín antes de guardarla, y si no cuadra se prefiere quedarse sin dato.
"""

import io
import re
import time
from collections.abc import Callable
from datetime import date

import pypdf
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .market_sources import Rows, SourceError, _content, store
from .models import MarketPoint

SOURCE = "Comisión Chilena del Cobre (Cochilco)"
INDEX = "https://www.cochilco.cl/web/la-rueda-diaria/"
FILES = "https://www.cochilco.cl/web/download/"
BULLETIN = re.compile(
    r'href="(' + re.escape(FILES) + r'[\w/-]+/rueda-(\d\d)-(\d\d)-(\d{4})(?:-\d+)?\.pdf)"'
)
FIRST = 20  # boletines de la primera vez, un mes de bolsa
LARGEST = 5_000_000  # bytes; los normales rondan los 200.000
MONTHS = ("ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic")
POUNDS = 22.046226  # de centavos por libra a dólares por tonelada
METALS = {
    "Aluminio": "lme_aluminio", "Plomo": "lme_plomo", "Níquel": "lme_niquel",
    "Zinc": "lme_zinc", "Estaño": "lme_estano",
}
COPPER, LITHIUM = "lme_cobre", "litio"
STOCKS = (("(LME Apertura)", "stock_lme"), ("Mercantile Exchange (COMEX Cierre)", "stock_comex"),
          ("Bolsa Shanghai Future Exchange (SHFE", "stock_shfe"))
NUMBER = r"(-?\d{1,3}(?:\.\d{3})*(?:,\d+)?|-?\d+(?:,\d+)?)"
DAY = r"(\d{1,2})[-.]([A-Za-z]{3,4})[-.](\d{4})"

_pause: Callable[[float], None] = time.sleep


def _number(text: str) -> float:
    return float(text.replace(".", "").replace(",", "."))


def _day(match: re.Match, at: int = 1) -> date:
    day, month, year = match.group(at, at + 1, at + 2)
    return date(int(year), MONTHS.index(month[:3].lower()) + 1, int(day))


def _bad(what: str) -> SourceError:
    return SourceError(f"El boletín de Cochilco ha cambiado de formato: {what}.")


def _agree(tonne: float, cents: float) -> bool:
    return tonne > 0 and abs(cents * POUNDS / tonne - 1) < 0.002


def _stocks(lines: list[str], title: str, key: str) -> Rows:
    """Dos fechas y, debajo, la variación entre ellas, que confirma que se han leído bien."""
    at = next((i for i, x in enumerate(lines) if title in x and "Cotizaciones" not in x), None)
    if at is None:
        raise _bad("inventarios")
    rows: Rows = []
    for line in lines[at + 1:at + 8]:
        if row := re.search(rf"(?:^|\s){DAY} {NUMBER}(?=\s|$)", line):
            rows.append((key, _day(row), _number(row[4])))
        elif change := re.search(rf"% Variación {NUMBER}", line):
            if len(rows) == 2 and rows[0][2] > 0 and abs(
                (rows[1][2] / rows[0][2] - 1) * 100 - _number(change[1])
            ) < 0.02:
                return rows
            break
    raise _bad("inventarios")


def parse(text: str, day: date) -> Rows:
    lines = [" ".join(x.split()) for x in text.splitlines()]
    if not any(f"{MONTHS[day.month - 1]}" in x.lower() and f"{day.day}, {day.year}" in x
               for x in lines):
        raise _bad("fecha")
    out: Rows = []
    if not any("Contado Feriado" in x for x in lines):  # Londres cerrado: solo hay inventarios
        out += _prices(lines, day)
    for title, key in STOCKS:
        out += _stocks(lines, title, key)
    at = next((i for i, x in enumerate(lines) if x.startswith("Carbonato de Litio")), None)
    row = None if at is None else re.search(rf"{DAY} {NUMBER}$", " ".join(lines[at:at + 2]))
    if row is None or not 1 < _number(row[4]) < 500 or "US$/Kg" not in lines[at or 0]:
        raise _bad("litio")
    out.append((LITHIUM, _day(row), _number(row[4])))
    return out


def _prices(lines: list[str], day: date) -> Rows:
    spot = [_number(m[1]) for x in lines if (m := re.search(rf"\bContado {NUMBER} ", x + " "))]
    if len(spot) != 2 or not _agree(spot[1], spot[0]):
        raise _bad("cobre")
    out: Rows = [(COPPER, day, spot[1])]
    for name, key in METALS.items():
        row = next((m for x in lines if (m := re.match(rf"{name} {NUMBER} {NUMBER}\b", x))), None)
        if row is None or not _agree(_number(row[1]), _number(row[2])):
            raise _bad(name.lower())
        out.append((key, day, _number(row[1])))
    return out


def read(content: bytes) -> str:
    if not content.startswith(b"%PDF") or len(content) > LARGEST:
        raise _bad("archivo")
    try:
        pages = pypdf.PdfReader(io.BytesIO(content)).pages
        if len(pages) > 5:
            raise _bad("archivo")
        return "\n".join(x.extract_text(extraction_mode="layout") for x in pages)
    except SourceError:
        raise
    except Exception as exc:  # pypdf falla de muchas formas con un archivo roto
        raise _bad("archivo") from exc


def links(page: str) -> dict[date, str]:
    out: dict[date, str] = {}
    for url, day, month, year in BULLETIN.findall(page):
        try:
            out.setdefault(date(int(year), int(month), int(day)), url)  # el primero es el corregido
        except ValueError:
            continue
    return out


def update(session: Session, today: date) -> None:
    """Baja los boletines que faltan, del más antiguo al más nuevo. Uno malo no impide los demás."""
    found = links(_content(INDEX).decode("utf-8", "replace"))
    if not found:
        raise SourceError("Cochilco ha cambiado la página de sus boletines.")
    latest = session.scalar(
        select(func.max(MarketPoint.day)).where(MarketPoint.series == COPPER)
    )
    pending = sorted(d for d in found if d <= today and (latest is None or d > latest))[-FIRST:]
    failed: SourceError | None = None
    for i, day in enumerate(pending):
        if i:
            _pause(0.5)
        try:
            store(session, parse(read(_content(found[day])), day))
            session.commit()
        except SourceError as exc:
            failed = exc
    if failed:
        raise failed
