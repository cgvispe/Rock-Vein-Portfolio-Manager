"""Último cierre y resumen de un año, en EODHD. Apagado hasta escribir su clave en Ajustes.

EODHD recibe la clave y un símbolo: el que se va a analizar, o el que toca en la vuelta al catálogo
que da `closes`. Nunca la lista de valores del usuario. La clave es personal: con ella solo se
analiza para quien tiene configurada la conexión con la IA.
"""

import logging
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any
from urllib.parse import quote

import httpx

from . import keys, technical
from .models import Symbol
from .prices import in_session
from .studies import CURRENCIES
from .symbols import EXCHANGES

URL = "https://eodhd.com/api/eod/"
LIVE_URL = "https://eodhd.com/api/real-time/"
# La bolsa canadiense CSE no figura entre las que ofrece.
SUFFIX = {"CV": "V", "CT": "TO", "AT": "AU", "LN": "LSE"} | {
    e.code: "US" for e in EXCHANGES.values() if e.market == "US"
}
RECENT = timedelta(days=21)  # sin cotizar desde antes, el último cierre no vale como precio
YEAR = timedelta(days=364)  # lo que da el plan gratuito; pedir más días no gasta más consultas
QUARTER = 91  # días naturales con los que se mide cuánto se negocia
ENOUGH = timedelta(days=330)  # con menos no se habla de máximo y mínimo de un año
# httpx apunta cada dirección a nivel INFO, y aquí la dirección lleva la clave.
logging.getLogger("httpx").setLevel(logging.WARNING)

_seen: dict[tuple[str, date], "Quote"] = {}  # el plan gratuito da 20 consultas al día


@dataclass(frozen=True)
class Quote:
    close: Decimal | None = None
    day: date | None = None
    currency: str = ""
    problem: str = ""
    history: dict[str, Any] | None = None  # lo que devuelve `summary`
    failed: bool = False  # un error que no explica nada: puede ser una avería


OFFLINE = "No se pudo conectar con EODHD."
STATUS = {
    401: "EODHD no acepta la clave: revisa EODHD_KEY.",
    402: "Se han agotado las consultas de hoy en EODHD.",
    403: "EODHD no acepta la clave, o tu plan no incluye este valor.",
    404: "EODHD no tiene este valor.",
    429: "Se han agotado las consultas de hoy en EODHD.",
}


def configured() -> bool:
    return bool(keys.get("EODHD_KEY"))


def last(symbol: Symbol, today: date, again: bool = False) -> Quote:
    """El último cierre. Nunca lanza un error: sin precio, el usuario lo escribe.

    Con `again` no se conforma con lo que contestó antes en el día.
    """
    if not configured():
        return Quote()
    if symbol.code not in SUFFIX:
        return Quote(problem=f"EODHD no cubre la bolsa {EXCHANGES[symbol.code].name}.")
    name = f"{symbol.symbol.replace('.', '-')}.{SUFFIX[symbol.code]}"
    if again or (name, today) not in _seen:
        found = _ask(name, today, EXCHANGES[symbol.code].market)
        if found.close is None and found.problem != STATUS[404]:
            return found
        _seen[name, today] = found
    return _seen[name, today]


@dataclass(frozen=True)
class Check:
    place: str
    company: str
    quote: Quote


# Grandes y conocidas, siempre las mismas: comprobarlas no dice nada de quien pregunta. La primera
# distingue una clave que no vale de una bolsa que el plan no incluye.
SAMPLES = (
    ("UN", "NEM", "Newmont"), ("CT", "AEM", "Agnico Eagle Mines"), ("CV", "AFM", "Alphamin"),
    ("AT", "NST", "Northern Star"), ("LN", "FRES", "Fresnillo"),
)
_checked: tuple[str, datetime, list[Check]] | None = None  # la clave, para olvidarlo si cambia


def check(today: date) -> None:
    """Pregunta por una compañía de cada bolsa. Gasta hasta cinco consultas del día."""
    global _checked
    found: list[Check] = []
    for code, symbol, name in SAMPLES:
        quote = last(Symbol(code=code, symbol=symbol), today)
        if found and quote.problem == STATUS[403]:  # la primera ya demostró que la clave vale
            quote = Quote(problem="Tu plan no incluye esta bolsa.")
        found.append(Check(EXCHANGES[code].name, name, quote))
        # Sin clave válida, sin consultas o sin conexión, las demás darían lo mismo.
        if quote.problem in (STATUS[401], STATUS[402], STATUS[429], OFFLINE) or (
            len(found) == 1 and quote.problem == STATUS[403]
        ):
            break
    _checked = keys.get("EODHD_KEY"), datetime.now(UTC), found


def checked() -> tuple[datetime, list[Check]] | None:
    """El último resultado, mientras no cambie la clave ni se reinicie la aplicación."""
    if _checked is None or _checked[0] != keys.get("EODHD_KEY"):
        return None
    return _checked[1:]


@dataclass(frozen=True)
class Live:
    place: str
    company: str
    price: Decimal | None = None
    at: datetime | None = None
    minutes: int = 0  # lo que tenía el precio al llegar
    change: Decimal | None = None  # respecto al cierre anterior, en tanto por uno
    volume: int | None = None


@dataclass(frozen=True)
class Trial:
    asked: datetime
    open: bool  # con la bolsa cerrada, los minutos no dicen nada del retraso
    problem: str = ""
    rows: tuple[Live, ...] = ()


_tried: tuple[str, Trial] | None = None


def try_canada(now: datetime) -> None:
    """Pide el precio de la sesión de dos canadienses conocidas. Gasta dos consultas."""
    global _tried
    samples = {f"{symbol}.{SUFFIX[code]}": (EXCHANGES[code].name, name)
               for code, symbol, name in SAMPLES if EXCHANGES[code].market == "CA"}
    first, *others = samples
    problem, rows = "", []
    try:
        response = httpx.get(LIVE_URL + first, timeout=10, params={
            "api_token": keys.get("EODHD_KEY"), "fmt": "json", "s": ",".join(others),
        })
        if response.status_code == 200:
            found = {x["code"]: x for x in response.json()}
            rows = [_live(found.get(code, {}), *who, now) for code, who in samples.items()]
        elif response.status_code == 403:
            problem = "EODHD no acepta la clave, o tu plan no incluye el precio de la sesión."
        else:
            problem = STATUS.get(
                response.status_code, f"EODHD respondió con el error {response.status_code}."
            )
    except httpx.HTTPError:
        problem = OFFLINE
    except (ValueError, KeyError, TypeError, AttributeError):
        problem = "No se entiende la respuesta de EODHD."
    _tried = keys.get("EODHD_KEY"), Trial(now, in_session(now), problem, tuple(rows))


def tried() -> Trial | None:
    """La última prueba, mientras no cambie la clave ni se reinicie la aplicación."""
    return _tried[1] if _tried and _tried[0] == keys.get("EODHD_KEY") else None


def _live(row: dict[str, Any], place: str, company: str, now: datetime) -> Live:
    """EODHD escribe «NA» en lo que no tiene."""
    price, before = _positive(row.get("close")), _positive(row.get("previousClose"))
    stamp, volume = _positive(row.get("timestamp")), _positive(row.get("volume"))
    if price is None or stamp is None:
        return Live(place, company)
    at = datetime.fromtimestamp(int(stamp), UTC)
    return Live(
        place, company, price, at, max(0, round((now - at).total_seconds() / 60)),
        price / before - 1 if before else None, int(volume) if volume else None,
    )


def _positive(value: object) -> Decimal | None:
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        return None
    return number if number.is_finite() and number > 0 else None


def _ask(name: str, today: date, market: str) -> Quote:
    try:
        response = httpx.get(URL + quote(name), timeout=10, params={
            "api_token": keys.get("EODHD_KEY"), "fmt": "json", "order": "d",
            "from": (today - YEAR).isoformat(),
        })
        if response.status_code != 200:
            return Quote(problem=STATUS.get(
                response.status_code, f"EODHD respondió con el error {response.status_code}."
            ), failed=response.status_code not in STATUS)
        rows = response.json()
        if not rows or date.fromisoformat(rows[0]["date"]) < today - RECENT:
            return Quote(problem="Sin cotización en las últimas tres semanas: puede que esté "
                                 "suspendida o haya cambiado de símbolo.")
        close, day = Decimal(str(rows[0]["close"])), date.fromisoformat(rows[0]["date"])
    except httpx.HTTPError:
        return Quote(problem=OFFLINE)
    except (ValueError, KeyError, TypeError, IndexError, AttributeError, InvalidOperation):
        return Quote(problem="No se entiende la respuesta de EODHD.")
    if not close.is_finite() or close <= 0:
        return Quote(problem="EODHD no da un cierre válido.")
    scale = 100 if market == "GB" else 1  # la lista de Londres solo tiene valores en peniques
    return Quote(close / scale, day, CURRENCIES[market], history=summary(rows, scale))


def summary(rows: list[dict[str, Any]], scale: int = 1) -> dict[str, Any] | None:
    """Lo que ha hecho la acción en un año, en su divisa. Se guarda con el análisis.

    Usa el cierre ajustado: sin él, una agrupación de acciones parecería una subida. El volumen de
    EODHD también viene ajustado, así que su producto es el dinero negociado. Una fila que no se
    entiende invalida el resumen, pero no el último cierre.
    """
    try:
        days = sorted(
            (date.fromisoformat(r["date"]), float(r["adjusted_close"]) / scale, float(r["volume"]))
            for r in rows
        )
    except (ValueError, KeyError, TypeError):
        return None
    if any(not (0 < p < float("inf") and 0 <= v < float("inf")) for _, p, v in days):
        return None
    points = [(d, p) for d, p, _ in days]
    (first, start), (end, last) = points[0], points[-1]
    if (end - first).days < QUARTER:
        return None
    reading = technical.read(points)
    since = end - timedelta(days=QUARTER)
    traded = [p * v for d, p, v in days if d > since and v > 0]
    # Los días sin operaciones a veces no vienen: se divide entre los laborables, no entre filas.
    weekdays = sum((since + timedelta(days=n)).weekday() < 5 for n in range(1, QUARTER + 1))
    whole = end - first >= ENOUGH
    return {
        "desde": first.isoformat(), "hasta": end.isoformat(),
        "maximo": max(p for _, p in points) if whole else None,
        "minimo": min(p for _, p in points) if whole else None,
        "cambio": technical.versus(last, start),
        "cambio_3m": reading.changes.get("3M") if reading else None,
        "tendencia": reading.trend if reading else None,
        "negociado_al_dia": sum(traded) / weekdays,
        "dias_negociados": min(len(traded), weekdays), "dias_laborables": weekdays,
    }
