"""Los valores de la persona en la sesión de hoy: los que tiene y los que sigue.

Aquí no se pide ni se descarga ningún precio: solo se dice cuáles son suyos, para que la pantalla
los busque en la respuesta de `live`, que es igual para todos.
"""

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from sqlalchemy.orm import Session

from . import closes, companies, panel, portfolio, prices, tickers, watch
from .models import User

ZERO = Decimal(0)
MARKET = "US"  # la única bolsa con precio en directo


@dataclass
class Value:
    key: str
    name: str
    link: str
    ticker: str
    markets: list[str]
    asked: bool = True  # si está en la lista fija que se pide a la fuente
    held: bool = False
    lists: list[int] = field(default_factory=list)
    weight: Decimal | None = None  # parte de la cartera, con el último valor conocido
    # Lo que cambia la cartera, en su divisa, por cada dólar que se mueve la acción de EE. UU.
    units: Decimal | None = None
    elsewhere: str = ""  # la bolsa en la que la tiene, si no es la del precio
    last: tuple[Decimal, str, date] | None = None  # precio, divisa y día del último cierre conocido


@dataclass
class Floor:
    live: list[Value]
    out: list[Value]  # sin precio en directo
    covered: Decimal  # parte de la cartera con precio en directo
    lists: list[tuple[int, str]]


def _held(
    values: dict[str, Value], session: Session, user: User, today: date
) -> set[int]:
    held = panel.positions(portfolio.build(session, user, today))
    book, edits = panel.Book(session, user), companies.edits(session, user)
    for x in held:
        inst = x.instrument
        if inst.asset_class != "STK":
            continue
        profile = companies.profile(inst, edits)
        company = profile.company
        value = values.get(profile.key)
        if value is None:
            value = values[profile.key] = Value(
                profile.key, x.name, f"/compania/{inst.id}", tickers.own(inst),
                [m for m, _ in company.listings] if company
                else [companies.market(inst) or ""],
                held=True, weight=ZERO, units=ZERO,
            )
        market = companies.market(inst) or ""
        if market != MARKET:
            value.elsewhere = tickers.own(inst)
        # Una acción de otra bolsa vale lo mismo que la de EE. UU. solo si son el mismo título.
        same = company is not None and prices.one_to_one(company, MARKET)
        rate = book.rate("USD", today)
        if value.weight is not None:
            value.weight = None if x.weight is None else value.weight + x.weight
        if value.units is not None:
            value.units = (
                value.units + x.quantity * inst.multiplier * rate
                if rate is not None and (same or market == MARKET) else None
            )
        if known := book.closes[inst.id]:
            day, close = known[-1]
            if value.last is None or day > value.last[2]:
                value.last = (close, inst.currency, day)
    return {x.instrument.id for x in held}


def build(session: Session, user: User, today: date) -> Floor:
    values: dict[str, Value] = {}
    held = _held(values, session, user, today)
    names = tickers.Tickers(session, user)
    for f in watch.build(session, user, held):
        value = values.get(f.profile.key)
        if value is None:
            value = values[f.profile.key] = Value(
                f.profile.key, f.name, f.link, names.all(f.listings), [m for m, _ in f.listings],
            )
        value.lists = [x.id for x in f.watch.lists]
    allowed = prices.allowed(user)
    quoted = prices.recent(session, today) if allowed else {}
    if closes.allowed(session, user):
        for key, close in closes.recent(session, today).items():
            v = values.get(key)
            if v and close.price and close.day and (v.last is None or close.day > v.last[2]):
                v.last = (close.price, close.currency or "", close.day)
    asked = {key for key, _ in prices.symbols(MARKET)}
    for v in values.values():
        v.asked = v.key in asked
    ordered = sorted(values.values(), key=lambda v: v.name.lower())
    live = [v for v in ordered if v.key in quoted]
    return Floor(
        live, [v for v in ordered if v.key not in quoted],
        sum((v.weight for v in live if v.weight and v.units is not None), ZERO),
        [(x.id, x.name) for x in watch.lists(session, user)],
    )


def payload(found: Floor, hidden: bool) -> dict:
    """Lo que necesita la pantalla. Con los importes ocultos no lleva nada que los revele."""
    return {"valores": [
        {
            "clave": v.key, "nombre": v.name, "enlace": v.link, "tuya": v.held,
            "listas": v.lists, "otra": v.elsewhere,
            "peso": None if v.weight is None or not v.held else round(float(v.weight), 6),
            "cuenta": v.units is not None and v.held,
            "titulos": None if hidden or v.units is None else float(v.units),
        }
        for v in found.live
    ]}
