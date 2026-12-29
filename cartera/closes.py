"""Último cierre y dinero negociado de todo el catálogo, con las consultas gratuitas de EODHD.

El plan gratuito da 20 consultas al día, una por compañía. Se usan 15 en dar la vuelta al catálogo,
así que cada dato puede tener varias semanas: se enseña siempre con su fecha y no sirve para saber
qué pasa hoy. El orden depende solo del catálogo y de lo ya preguntado, nunca de la cartera, el
seguimiento ni las búsquedas: EODHD ve lo mismo de cualquiera.
"""

import logging
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import companies, connections, keys, prices, quotes, refresh, symbols
from .db import engine
from .models import CompanyClose, Symbol, User

LOCK = 7_625_008
DAILY = 15  # deja cinco para los análisis y el botón «Comprobar»
SHOWN = timedelta(days=45)  # más de lo que tarda una vuelta; después, el cierre no se enseña
RETRY = timedelta(days=30)  # para volver a probar una bolsa que el plan no incluye
PAUSE = timedelta(hours=1)  # sin conexión o con EODHD averiado
OK, NONE, PLAN = "ok", "nada", "plan"  # qué contestó EODHD la última vez
CODE = {"US": "UN", "AU": "AT", "GB": "LN"}
CANADA = ("CT", "CV")  # la CSE no está en EODHD

log = logging.getLogger(__name__)
_waiting: tuple[str, datetime] | None = None  # con qué clave falló y hasta cuándo no insistir


def _now() -> datetime:
    return datetime.now(UTC)


def allowed(session: Session, user: User) -> bool:
    """La clave es de uso personal: solo ve estos datos quien instaló la aplicación."""
    return quotes.configured() and (
        prices.is_owner(user) or connections.manages(session, user)
    )


def _symbols(session: Session) -> dict[str, Symbol]:
    """Por qué símbolo se pregunta de cada compañía. Falta lo que solo cotiza en la CSE."""
    catalog = companies.catalog().values()
    listed = {c.key: dict(reversed(c.listings)) for c in catalog}  # el primero de cada mercado
    canada = symbols.exchanges(session, "CA", {m["CA"] for m in listed.values() if "CA" in m})
    out = {}
    for key, markets in listed.items():
        for market in ("US", "CA", "AU", "GB"):
            if (symbol := markets.get(market)) is None:
                continue
            code = CODE.get(market) or next(
                (x for x in CANADA if x in canada.get(symbol, [])), None
            )
            if code:
                out[key] = Symbol(code=code, symbol=symbol)
                break
    return out


def _left_out(rows: list[CompanyClose], today: date) -> set[str]:
    """Bolsas que el plan no incluye: lo dijo hace poco y no ha contestado bien de ninguna otra."""
    recent = [r for r in rows if r.asked_on > today - RETRY]
    return {r.code for r in recent if r.outcome == PLAN} - {
        r.code for r in recent if r.outcome == OK
    }


def _next(session: Session, today: date) -> tuple[str, Symbol] | None:
    """La siguiente: primero las que faltan, y de ellas las que no tienen otra fuente de precio."""
    rows = list(session.scalars(select(CompanyClose)))
    asked = {r.company_key: r.asked_on for r in rows}
    if sum(day == today for day in asked.values()) >= DAILY:
        return None
    out = _left_out(rows, today)
    ready = [
        (asked.get(key, date.min), s.code == CODE["US"], key, s)
        for key, s in _symbols(session).items()
        if s.code not in out and asked.get(key) != today
    ]
    if not ready:
        return None
    _, _, key, symbol = min(ready, key=lambda x: x[:3])
    return key, symbol


def _key_works(today: date) -> bool:
    """Pregunta otra vez por una compañía de EE. UU., que incluyen todos los planes."""
    code, symbol, _ = quotes.SAMPLES[0]
    return quotes.last(Symbol(code=code, symbol=symbol), today, again=True).close is not None


def _wait(until: datetime) -> None:
    global _waiting
    _waiting = keys.get("EODHD_KEY"), until


def step(session: Session) -> bool:
    """Pregunta por una compañía, si hoy quedan consultas. Dice si ha guardado una respuesta."""
    now = _now()
    today = now.date()  # EODHD también cuenta los días en hora universal
    if not quotes.configured():
        return False
    if _waiting and _waiting[0] == keys.get("EODHD_KEY") and now < _waiting[1]:
        return False
    if (found := _next(session, today)) is None:
        return False
    key, symbol = found
    quote = quotes.last(symbol, today)
    outcome = OK if quote.close is not None else NONE
    tomorrow = datetime.combine(today + timedelta(days=1), time(), UTC)
    if quote.problem == quotes.OFFLINE:
        _wait(now + PAUSE)
        return False
    if quote.problem in (quotes.STATUS[401], quotes.STATUS[429]):
        _wait(tomorrow)
        return False
    if quote.problem in (quotes.STATUS[402], quotes.STATUS[403]):
        # Puede ser la clave, el límite del día o que el plan no incluya esa bolsa.
        if not _key_works(today):
            _wait(tomorrow)
            return False
        outcome = PLAN
    elif quote.failed and not _key_works(today):  # una avería, no cosa de esta compañía
        _wait(now + PAUSE)
        return False
    row = session.get(CompanyClose, key) or CompanyClose(company_key=key)
    row.code, row.asked_on, row.outcome = symbol.code, today, outcome
    if quote.close is not None:
        summary = quote.history or {}
        traded = summary.get("negociado_al_dia")
        row.price, row.day, row.currency = quote.close, quote.day, quote.currency
        row.traded = None if traded is None else Decimal(str(round(traded, 2)))
        row.days, row.weekdays = summary.get("dias_negociados"), summary.get("dias_laborables")
    session.add(row)
    session.commit()
    return True


def keep_fresh() -> bool:
    """Un paso, si no hay otro en marcha. Lo llama cada minuto la revisión de alertas."""
    if not quotes.configured() or (lock := refresh.acquire(LOCK)) is None:
        return False
    try:
        with Session(engine()) as session:
            return step(session)
    finally:
        refresh.release(lock, LOCK)


def recent(session: Session, today: date) -> dict[str, CompanyClose]:
    """El último cierre conocido de cada compañía, si no es demasiado viejo."""
    return {c.company_key: c for c in session.scalars(
        select(CompanyClose).where(CompanyClose.day >= today - SHOWN)
    )}


@dataclass(frozen=True)
class Progress:
    asked: int  # compañías por las que ya se ha preguntado
    total: int  # las que cotizan en una bolsa que EODHD puede tener
    left_out: list[str]  # bolsas que el plan no incluye
    canada: bool  # si ya se sabe en qué bolsa cotiza cada canadiense


def progress(session: Session) -> Progress:
    wanted = _symbols(session)
    rows = [r for r in session.scalars(select(CompanyClose)) if r.company_key in wanted]
    out = _left_out(rows, _now().date())
    left = Counter(s.code for s in wanted.values() if s.code in out)
    return Progress(
        sum(r.code not in out for r in rows), len(wanted) - left.total(),
        sorted(symbols.EXCHANGES[code].name for code in left),
        bool(session.scalar(
            select(func.count()).select_from(Symbol).where(Symbol.code.in_(CANADA))
        )),
    )
