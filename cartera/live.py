"""Lo que enseña «Mercado» en directo. Solo lee lo guardado: descargar es cosa de `prices`,
`stream` y `metals`.

La respuesta es la misma para cualquiera: no dice ni pregunta qué tiene o sigue el usuario.
"""

from datetime import datetime, timedelta
from datetime import time as clock

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import companies, funds, i18n, metals, prices, stream, trail
from .models import CompanyPrice

LATELY = timedelta(minutes=10)
SLOTS = 60  # puntos de una línea pequeña
OPENS, CLOSES = clock(9, 30), clock(16)
SPOT, CATALOG = "Metales al contado", "Catálogo"


def _ms(at: datetime) -> int:
    return int(at.timestamp() * 1000)


def _dots(points: list[trail.Point]) -> list[list[float]]:
    return [[_ms(at), float(price)] for at, price in points]


def bell(now: datetime) -> tuple[datetime, datetime]:
    """Apertura y cierre de la última sesión empezada. No sabe de festivos."""
    local = now.astimezone(prices.NEW_YORK)
    day = local.date()
    while day.weekday() > 4 or datetime.combine(day, OPENS, prices.NEW_YORK) > now:
        day -= timedelta(days=1)
    return (
        datetime.combine(day, OPENS, prices.NEW_YORK),
        datetime.combine(day, CLOSES, prices.NEW_YORK),
    )


def next_bell(now: datetime) -> datetime:
    """La próxima apertura prevista. Tampoco sabe de festivos."""
    day = now.astimezone(prices.NEW_YORK).date()
    while day.weekday() > 4 or datetime.combine(day, OPENS, prices.NEW_YORK) <= now:
        day += timedelta(days=1)
    return datetime.combine(day, OPENS, prices.NEW_YORK)


def _got(row: CompanyPrice) -> datetime | None:
    """Cuándo llegó a la aplicación lo último que se sabe de este valor."""
    return max((t for t in (row.asked_at, row.heard_at) if t), default=None)


def _lag(rows: list[CompanyPrice], now: datetime) -> int | None:
    """Segundos de retraso. Los fondos grandes cambian de manos cada segundo: su dato más
    reciente lo mide."""
    gaps = [
        got - r.at for r in rows if r.at and (got := _got(r)) and now - got < LATELY
    ]
    return max(0, round(min(gaps).total_seconds())) if gaps else None


def _value(
    name: str, symbol: str, group: str, unit: str, row: CompanyPrice | metals.MetalPrice,
    note: str = "",
) -> dict:
    return {
        "nombre": name, "simbolo": symbol, "grupo": i18n.tr(group), "unidad": i18n.tr(unit),
        "nota": i18n.tr(note) if note else "",
        "precio": float(row.price), "previo": float(row.previous) if row.previous else None,
        "hora": _ms(row.at) if row.at else None,
    }


def _quotes(
    session: Session, now: datetime
) -> tuple[dict[str, dict], dict, list[CompanyPrice]]:
    rows = list(session.scalars(select(CompanyPrice).where(
        CompanyPrice.at.is_not(None), CompanyPrice.day >= now.date() - prices.FRESH
    )))
    order = {key: i for i, key in enumerate(funds.FUNDS)}
    catalog, values = companies.catalog(), {}
    for r in rows:
        if fund := funds.FUNDS.get(r.company_key):
            value = _value(i18n.tr(fund.name), fund.symbol, fund.group, r.currency, r, fund.note)
            value["orden"] = len(metals.METALS) + order[fund.key]
        elif company := catalog.get(r.company_key):
            symbol = next((s for m, s in company.listings if m == r.market), "")
            value = _value(company.name, symbol, CATALOG, r.currency, r)
            value["enlace"] = f"/ficha/{company.key}"
        else:
            continue
        value["continuo"] = bool(r.heard_at and now - r.heard_at < prices.HEARD)
        value["alto"] = float(r.high) if r.high else None
        value["bajo"] = float(r.low) if r.low else None
        values[r.company_key] = value
    newest = max((r.at for r in rows if r.at), default=None)
    lively = newest is not None and now - newest < prices.LIVELY
    streaming = sum(1 for r in rows if r.heard_at and now - r.heard_at < prices.HEARD)
    status = prices.status(session)
    return values, {
        "vivo": lively, "seguidos": streaming, "pedidos": len(stream.SYMBOLS[:stream.LIMIT]),
        "rechazados": stream.refused(), "retraso": _lag(rows, now) if lively else None,
        "abre": None if prices.in_session(now) else _ms(next_bell(now)),
        "bajando": status["running"],
        "aviso": i18n.tr(error) if (
            error := (status["last"].error if status["last"] else None)
            or (stream.error() if not streaming else None)
        ) else "",
    }, rows


def feed(session: Session, now: datetime, quotes: bool, since: datetime | None = None) -> dict:
    """Todo lo que se enseña. Con `since`, solo los precios llegados desde entonces.

    Sin `since` lleva también el recorrido resumido de cada valor.
    """
    board = metals.board(session, now)
    values, new = {}, set()
    for i, x in enumerate(board.items):
        key = metals.PREFIX + x.metal.symbol
        values[key] = _value(i18n.tr(x.metal.name), x.metal.symbol, SPOT, x.metal.unit, x.price)
        values[key]["orden"] = i
        if since is None or x.price.asked_at >= since:
            new.add(key)
    out: dict = {"ahora": _ms(now), "metales": {
        "abierto": board.open, "aviso": i18n.tr(board.error) if board.error else "",
    }}
    # Cada precio se dibuja dentro de su última sesión.
    spot = metals.session_span(max((x.price.at for x in board.items), default=now))
    spans = {metals.PREFIX: spot}
    if quotes:
        found, out["bolsa"], rows = _quotes(session, now)
        values |= found
        new |= {r.company_key for r in rows if since is None or (_got(r) or now) >= since}
        spans["bolsa"] = bell(max((r.at for r in rows if r.at), default=now))
    out["sesiones"] = {k: [_ms(a), _ms(b)] for k, (a, b) in spans.items()}
    out["valores"] = {k: v for k, v in values.items() if k in new}
    if since is None:
        out["recorridos"] = {}
        for name, span in spans.items():
            keys = [k for k in values if k.startswith(metals.PREFIX) == (name == metals.PREFIX)]
            for key, points in trail.read(session, keys, *span).items():
                out["recorridos"][key] = _dots(trail.thin(points, *span, SLOTS))
    return out


def path(session: Session, key: str, now: datetime) -> list[list[float]]:
    """El recorrido de un valor, minuto a minuto, en su última sesión."""
    if key.startswith(metals.PREFIX):
        row = session.get(metals.MetalPrice, key.removeprefix(metals.PREFIX))
        span = metals.session_span(row.at if row else now)
    else:
        newest = session.scalar(
            select(CompanyPrice.at).where(CompanyPrice.at.is_not(None))
            .order_by(CompanyPrice.at.desc()).limit(1)
        )
        span = bell(newest or now)
    return _dots(trail.read(session, [key], *span).get(key, []))


