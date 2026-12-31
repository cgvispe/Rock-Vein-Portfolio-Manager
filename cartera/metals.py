"""Metales en directo, de gold-api.com. Sin clave ni cuenta.

Se piden siempre los mismos cinco, así que la fuente no sabe nada del usuario. Como no dice qué
empresa la lleva, cada precio se compara con el último dato oficial: si no se le parece, no se
enseña. Se guardan el último precio, el último de la sesión anterior, para saber cuánto cambia, y
el recorrido de unos días (`trail`).
"""

import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from . import market, refresh, trail
from .db import describe, engine
from .models import MetalPrice

LOCK = 7_625_007
URL = "https://api.gold-api.com/price/{}"
SOURCE = "gold-api.com"
EVERY = timedelta(seconds=30)  # lo que tarda la fuente en renovarlo, y lo mínimo que pide esperar
CLOSED = timedelta(hours=1)  # en fin de semana no cambia
CAREFUL = timedelta(minutes=5)  # tras un fallo
PAUSE = 0.5  # segundos entre metales: admite 6 consultas por segundo
OLD = timedelta(minutes=15)
FAR = Decimal("0.05")  # el oro oficial es de ayer: más diferencia que esta se avisa
ABSURD = Decimal(2)  # el doble o la mitad del dato oficial es un error o un cambio de unidad
PREFIX = "metal:"  # su clave en el recorrido
NEW_YORK = ZoneInfo("America/New_York")
# A las 17:00 de Nueva York termina una sesión y empieza la siguiente.
SHIFT = timedelta(hours=7)

log = logging.getLogger(__name__)
_pause: Callable[[float], None] = time.sleep
_failed: tuple[datetime, str] | None = None  # último fallo, hasta que una vuelta sale bien


@dataclass(frozen=True)
class Metal:
    symbol: str
    name: str
    unit: str
    official: str  # su serie en `market.spots`, si la hay


METALS = {m.symbol: m for m in (
    Metal("XAU", "Oro", "USD por onza", "oro"),
    Metal("XAG", "Plata", "USD por onza", "plata"),
    Metal("XPT", "Platino", "USD por onza", "platino"),
    Metal("XPD", "Paladio", "USD por onza", ""),
    Metal("HG", "Cobre", "USD por libra", "cobre"),
)}


class MetalError(Exception):
    """Mensaje propio, apto para enseñarlo."""


def session_day(at: datetime) -> date:
    """Día de mercado. El fin de semana pertenece todavía al viernes."""
    day = (at.astimezone(NEW_YORK).replace(tzinfo=None) + SHIFT).date()
    return day - timedelta(days=max(0, day.weekday() - 4))


def session_span(at: datetime) -> tuple[datetime, datetime]:
    """Cuándo empieza y termina la sesión de ese momento."""
    end = datetime.combine(session_day(at), datetime.min.time(), NEW_YORK) + timedelta(hours=17)
    return end - timedelta(days=1), end


def is_open(now: datetime) -> bool:
    return (now.astimezone(NEW_YORK).replace(tzinfo=None) + SHIFT).weekday() < 5


def _ask(client: httpx.Client, symbol: str) -> tuple[Decimal, datetime]:
    response = client.get(URL.format(symbol))
    if response.status_code == 429:
        raise MetalError("La fuente de los metales pide esperar.")
    if response.status_code != 200:
        raise MetalError(f"La fuente de los metales respondió con el error {response.status_code}.")
    try:
        data = response.json()
        price, at = Decimal(str(data["price"])), datetime.fromisoformat(data["updatedAt"])
        if (
            data["symbol"] != symbol or data.get("currency", "USD") != "USD"
            or not price.is_finite() or price <= 0 or at.tzinfo is None
        ):
            raise ValueError
        return price, at
    except (ValueError, KeyError, TypeError, AttributeError, InvalidOperation) as exc:
        raise MetalError("No se entiende la respuesta de la fuente de los metales.") from exc


def _save(session: Session, symbol: str, price: Decimal, at: datetime) -> None:
    row = session.get(MetalPrice, symbol)
    if row is None:
        row = MetalPrice(symbol=symbol)
        session.add(row)
    elif session_day(at) > session_day(row.at):
        row.previous, row.previous_at = row.price, row.at
    row.price, row.at, row.asked_at = price, at, datetime.now(UTC)
    trail.note(session, PREFIX + symbol, price, at)
    session.commit()


def _message(exc: Exception) -> str:
    if isinstance(exc, MetalError):
        return str(exc)
    if isinstance(exc, SQLAlchemyError):
        return f"Error de base de datos ({describe(exc)})."
    if isinstance(exc, httpx.HTTPError):
        return f"No se pudo conectar ({type(exc).__name__})."
    return f"Error inesperado ({type(exc).__name__})."


def run(session: Session) -> str | None:
    """Pide los cinco metales. Al primer fallo lo deja para más tarde y devuelve el motivo."""
    global _failed
    try:
        with httpx.Client(timeout=20) as client:
            for i, symbol in enumerate(METALS):
                if i:
                    _pause(PAUSE)
                _save(session, symbol, *_ask(client, symbol))
        trail.tidy(session)
        session.commit()
        _failed = None
        return None
    except Exception as exc:
        session.rollback()
        message = _message(exc)
        _failed = (datetime.now(UTC), message)
        log.warning("Metales en directo: %s", message)
        return message


def start() -> threading.Thread | None:
    lock = refresh.acquire(LOCK)
    if lock is None:
        return None

    def work() -> None:
        try:
            with Session(engine()) as session:
                run(session)
        finally:
            refresh.release(lock, LOCK)

    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    return thread


def due(session: Session, now: datetime) -> bool:
    if _failed and now - _failed[0] < CAREFUL:
        return False
    last = session.scalar(select(func.min(MetalPrice.asked_at)))
    return last is None or now - last >= (EVERY if is_open(now) else CLOSED)


def keep_fresh(session: Session, now: datetime | None = None) -> bool:
    """Pide los precios en segundo plano si toca. La llaman las pantallas y las alertas."""
    return due(session, now or datetime.now(UTC)) and start() is not None


@dataclass
class Live:
    metal: Metal
    price: MetalPrice
    old: bool


@dataclass
class Board:
    items: list[Live]
    odd: list[Metal]  # no se parecen al dato oficial y no se enseñan
    official: market.Spot | None  # el oro del banco central
    gap: Decimal | None  # cuánto se separa de él
    open: bool
    error: str | None

    @property
    def far(self) -> bool:
        return self.gap is not None and abs(self.gap) > FAR


def board(session: Session, now: datetime) -> Board:
    spots = market.spots(session, now.date())
    items, odd = [], []
    rows = {r.symbol: r for r in session.scalars(select(MetalPrice))}
    for symbol, metal in METALS.items():
        if symbol not in rows:
            continue
        row, spot = rows[symbol], spots.get(metal.official)
        if spot and not 1 / ABSURD < row.price / spot.price < ABSURD:
            odd.append(metal)
        else:
            items.append(Live(metal, row, is_open(now) and now - row.at > OLD))
    gold = spots.get("oro")
    shown = next((x.price.price for x in items if x.metal.symbol == "XAU"), None)
    return Board(
        items, odd, gold, shown / gold.price - 1 if gold and shown else None, is_open(now),
        _failed[1] if _failed else None,
    )
