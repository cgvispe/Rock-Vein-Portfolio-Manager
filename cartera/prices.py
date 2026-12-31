"""Cotización de las compañías del catálogo y de los fondos de referencia.

Se pide siempre el precio de todas las que cotizan en el mercado de cada fuente, menos el de las que
ya están llegando por el canal continuo (`stream`). Este módulo no consulta la cartera ni la lista
de seguimiento: las peticiones son las mismas para cualquiera. Se guardan el último precio y su
recorrido de unos días (`trail`). Para cubrir otro mercado se añade una fuente a `SOURCES`.

`keep_fresh` da vueltas a la lista mientras la bolsa está abierta; la llaman las pantallas
abiertas y, cada minuto, la revisión de alertas.
"""

import logging
import threading
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from datetime import time as clock
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy import delete, func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from . import companies, funds, keys, refresh, trail
from .db import describe, engine
from .models import CompanyPrice, PriceRun, User

LOCK = 7_625_005
FRESH = timedelta(days=10)  # un precio más viejo no dice cómo está hoy
MAX_FAILURES = 3  # seguidos; un fallo suelto no detiene la descarga
NEW_YORK = ZoneInfo("America/New_York")
OPENS, CLOSES = clock(9, 30), clock(16, 5)  # con un margen para recoger el cierre
EVERY = timedelta(seconds=30)  # entre el final de una vuelta y la siguiente
CAREFUL = timedelta(minutes=2)  # si algo ha fallado; el límite de Finnhub es por minuto
SLOW = timedelta(minutes=15)  # si no llega nada nuevo: festivo, clave rechazada o avería
LIVELY = timedelta(minutes=20)
HEARD = timedelta(minutes=2)  # lo recibido por el canal hace menos no se vuelve a pedir
KEEP = timedelta(days=7)  # el registro de vueltas crece deprisa
FINNHUB = "https://finnhub.io/api/v1/quote"

log = logging.getLogger(__name__)
_pause: Callable[[float], None] = time.sleep


class PriceError(Exception):
    """Mensaje propio, apto para enseñarlo. Detiene la descarga."""


class SymbolFailed(PriceError):
    """Falla un valor. Los demás pueden ir bien."""


@dataclass(frozen=True)
class Quote:
    price: Decimal
    at: datetime
    previous: Decimal | None = None
    high: Decimal | None = None
    low: Decimal | None = None


@dataclass(frozen=True)
class Source:
    name: str
    market: str
    currency: str
    variable: str  # nombre de su clave en `keys.py`
    pause: float  # segundos entre peticiones
    # Cotización de un símbolo, o None si la fuente no lo tiene.
    ask: Callable[[httpx.Client, str, str], Quote | None]

    @property
    def key(self) -> str:
        return keys.get(self.variable)


def _positive(value: object) -> Decimal | None:
    """Finnhub contesta con ceros o vacíos lo que no sabe."""
    if value is None:
        return None
    number = Decimal(str(value))
    return number if number.is_finite() and number > 0 else None


def _finnhub(client: httpx.Client, key: str, symbol: str) -> Quote | None:
    # La clave va en una cabecera, no en la dirección, para que no acabe en ningún registro.
    response = client.get(FINNHUB, params={"symbol": symbol}, headers={"X-Finnhub-Token": key})
    if response.status_code == 401:
        raise PriceError("Finnhub no acepta la clave: revisa FINNHUB_KEY.")
    if response.status_code == 429:
        raise PriceError("Finnhub pide esperar: se ha llegado a su límite de consultas.")
    if response.status_code == 403:
        return None  # el plan no incluye ese valor
    if response.status_code != 200:
        raise SymbolFailed(f"Finnhub respondió con el error {response.status_code}.")
    try:
        data = response.json()
        price, stamp = _positive(data["c"]), int(data["t"])
        if price is None or stamp <= 0:
            return None
        return Quote(
            price, datetime.fromtimestamp(stamp, UTC),
            *(_positive(data.get(name)) for name in ("pc", "h", "l")),
        )
    except (
        ValueError, KeyError, TypeError, AttributeError, OverflowError, OSError, InvalidOperation,
    ) as exc:
        raise SymbolFailed("No se entiende la respuesta de Finnhub.") from exc


# El plan gratuito de Finnhub admite 60 consultas por minuto.
SOURCES = (Source("Finnhub", "US", "USD", "FINNHUB_KEY", 1.1, _finnhub),)


def configured() -> bool:
    return any(s.key for s in SOURCES)


def off(user: User) -> str | None:
    """Qué falta para que este usuario vea precios: `clave`, `correo` o nada.

    Las claves son para uso personal: solo ve los precios quien instaló la aplicación.
    """
    if not configured():
        return "clave"
    return None if is_owner(user) else "correo"


def is_owner(user: User) -> bool:
    """Si su correo es el de alguna de las claves de la instalación."""
    return user.email in {
        keys.get(name).lower()
        for name in ("AI_USER_EMAIL", "FLEX_USER_EMAIL", "FINNHUB_USER_EMAIL")
    }


def allowed(user: User) -> bool:
    return off(user) is None


def symbols(market: str) -> list[tuple[str, str]]:
    """Clave y símbolo de todo lo que se pide a ese mercado. Nunca depende del usuario."""
    out = []
    for company in companies.catalog().values():
        symbol = next((s for m, s in company.listings if m == market), None)
        if symbol:
            out.append((company.key, symbol))
    return out + ([(f.key, f.symbol) for f in funds.FUNDS.values()] if market == "US" else [])


def _heard(session: Session, market: str, now: datetime) -> set[str]:
    """Las que llegan por el canal y ya tienen el cierre anterior, que el canal no da."""
    opened = datetime.combine(now.astimezone(NEW_YORK).date(), OPENS, NEW_YORK)
    return set(session.scalars(select(CompanyPrice.company_key).where(
        CompanyPrice.market == market, CompanyPrice.heard_at > now - HEARD,
        CompanyPrice.asked_at >= opened, CompanyPrice.previous.is_not(None),
    )))


def _save(session: Session, source: Source, key: str, found: Quote) -> None:
    fresh = {
        "price": found.price, "day": found.at.astimezone(NEW_YORK).date(), "at": found.at,
        "high": found.high, "low": found.low,
    }
    row = session.get(CompanyPrice, (key, source.market), populate_existing=True)
    if row and row.at and row.at > found.at:
        fresh = {}  # el canal ha traído una operación posterior mientras tanto
    session.merge(CompanyPrice(
        company_key=key, market=source.market, currency=source.currency, source=source.name,
        previous=found.previous, asked_at=datetime.now(UTC), **fresh,
    ))
    trail.note(session, key, found.price, found.at)
    session.commit()


def _update(
    session: Session, client: httpx.Client, source: Source, count: Counter[str]
) -> None:
    """Guarda los precios y anota en `count` los guardados, los que no hay y los que fallan."""
    row = 0
    heard = _heard(session, source.market, datetime.now(UTC))
    for key, symbol in symbols(source.market):
        if key in heard:
            continue
        if count.total():
            _pause(source.pause)
        try:
            found = source.ask(client, source.key, symbol)
        except (SymbolFailed, httpx.HTTPError):
            count["failed"] += 1
            row += 1
            if row == MAX_FAILURES:
                raise
            continue
        row = 0
        if found is None:
            count["missing"] += 1
            continue
        _save(session, source, key, found)
        count["saved"] += 1


def _message(exc: Exception) -> str:
    if isinstance(exc, PriceError):
        return str(exc)
    if isinstance(exc, SQLAlchemyError):
        return f"Error de base de datos ({describe(exc)})."
    if isinstance(exc, httpx.HTTPError):
        return f"No se pudo conectar ({type(exc).__name__})."
    return f"Error inesperado ({type(exc).__name__})."


def run(session: Session) -> str | None:
    """Actualiza las fuentes con clave. Si una falla, las demás siguen. Devuelve los errores."""
    errors = []
    for source in SOURCES:
        if not source.key:
            continue
        count: Counter[str] = Counter()
        error = None
        try:
            with httpx.Client(timeout=20) as client:
                _update(session, client, source, count)
            if count["failed"]:
                error = (
                    f"{source.name} no ha contestado bien en {count['failed']} de las consultas."
                )
            elif count["missing"] and not count["saved"]:
                error = f"{source.name} no ha dado ningún precio con esta clave."
        except Exception as exc:
            session.rollback()
            error = _message(exc)
        session.add(PriceRun(
            source=source.name, saved=count["saved"], missing=count["missing"], error=error,
        ))
        trail.tidy(session)
        session.execute(delete(PriceRun).where(PriceRun.created_at < datetime.now(UTC) - KEEP))
        session.commit()
        errors += [error] if error else []
    return " ".join(errors) or None


def start() -> threading.Thread | None:
    """Actualiza en segundo plano: tarda unos dos minutos."""
    lock = refresh.acquire(LOCK)
    if lock is None:
        return None

    def work() -> None:
        try:
            with Session(engine()) as session:
                run(session)
        except Exception as exc:
            log.error("Actualización de cotizaciones interrumpida: %s", _message(exc))
        finally:
            refresh.release(lock, LOCK)

    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    return thread


def _last_close(now: datetime) -> datetime:
    """El último cierre previsto. No sabe de festivos: solo haría una vuelta de más."""
    local = now.astimezone(NEW_YORK)
    close = datetime.combine(local.date(), CLOSES, NEW_YORK)
    while close > now or close.weekday() > 4:
        close = datetime.combine(close.date() - timedelta(days=1), CLOSES, NEW_YORK)
    return close


def in_session(now: datetime) -> bool:
    local = now.astimezone(NEW_YORK)
    return local.weekday() < 5 and OPENS <= local.time() < CLOSES


def due(session: Session, now: datetime) -> bool:
    """Si toca otra vuelta: seguidas con la bolsa abierta, y una más tras el cierre."""
    last = session.scalar(select(PriceRun).order_by(PriceRun.id.desc()).limit(1))
    if last is None:
        return True
    since = now - last.created_at
    if last.error and not last.saved:
        return since >= SLOW
    if not in_session(now):
        return last.created_at < _last_close(now)
    if last.error:
        return since >= CAREFUL
    newest = session.scalar(select(func.max(CompanyPrice.at)))
    return since >= (EVERY if newest and now - newest < LIVELY else SLOW)


def keep_fresh(session: Session, now: datetime | None = None) -> bool:
    """Lanza una vuelta en segundo plano si toca. No espera a que termine."""
    return configured() and due(session, now or datetime.now(UTC)) and start() is not None


def status(session: Session) -> dict:
    return {
        "running": refresh.running(session, LOCK),
        "last": session.scalar(select(PriceRun).order_by(PriceRun.id.desc()).limit(1)),
    }


def recent(session: Session, today: date) -> dict[str, CompanyPrice]:
    """El último precio de cada compañía, si es de estos días."""
    return {p.company_key: p for p in session.scalars(
        select(CompanyPrice).where(
            CompanyPrice.day >= today - FRESH, CompanyPrice.company_key.not_like(funds.PREFIX + "%")
        ).order_by(CompanyPrice.day)
    )}


def one_to_one(company: companies.Company, market: str) -> bool:
    """Si un título es una acción. El de una australiana o británica en EE. UU. puede ser varias."""
    markets = {m for m, _ in company.listings}
    return market != "US" or "CA" in markets or not markets & {"AU", "GB"}
