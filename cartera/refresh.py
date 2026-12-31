"""Actualización de divisas y cartera, desde el botón de la aplicación o la tarea diaria."""

import logging
import threading
import time
from collections.abc import Callable
from datetime import date, timedelta

import httpx
from sqlalchemy import Connection, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from . import cftc, cochilco, flex, fx, importing, keys, market_sources, portfolio
from .db import describe, engine
from .models import Account, BrokerReport, Entry, ImportRun, User

# Bloqueo de PostgreSQL: vale también entre el botón y la tarea diaria, y se suelta si el
# proceso se cae. Solo hay una clave Flex por instalación, así que basta con uno.
LOCK = 7_625_001
ECB, BUTTON, DAILY, HISTORY = "bce", "boton", "diaria", "historico"
MAX_BLOCKS = 20
NOT_AVAILABLE = "1003"

log = logging.getLogger(__name__)


_pause: Callable[[float], None] = time.sleep  # respeta el límite de 10 peticiones por minuto


def configured_for(user: User) -> bool:
    """La clave es de una sola persona: nadie más puede usarla ni saber que existe."""
    email = keys.get("FLEX_USER_EMAIL").lower()
    return bool(keys.get("FLEX_TOKEN") and keys.get("FLEX_QUERY_ID") and email == user.email)


def acquire(key: int = LOCK) -> Connection | None:
    """Reserva la tarea, o devuelve None si ya hay otra igual en marcha."""
    conn = engine().connect().execution_options(isolation_level="AUTOCOMMIT")
    if conn.scalar(text("select pg_try_advisory_lock(:k)"), {"k": key}):
        return conn
    conn.close()
    return None


def release(conn: Connection, key: int = LOCK) -> None:
    try:
        conn.execute(text("select pg_advisory_unlock(:k)"), {"k": key})
    except SQLAlchemyError:
        conn.invalidate()  # al cerrar la conexión, PostgreSQL suelta el bloqueo
    finally:
        conn.close()


def running(session: Session, key: int = LOCK) -> bool:
    query = text(
        "select exists (select from pg_locks where locktype = 'advisory' and objid = :k"
        " and database = (select oid from pg_database where datname = current_database()))"
    )
    return bool(session.scalar(query, {"k": key}))


def _message(exc: Exception) -> str:
    """Solo textos propios: los de otras bibliotecas pueden citar la clave o importes."""
    if isinstance(exc, flex.FlexError):
        return str(exc)
    if isinstance(exc, SQLAlchemyError):
        return f"Error de base de datos ({describe(exc)})."
    if isinstance(exc, httpx.HTTPError):
        return f"No se pudo conectar ({type(exc).__name__})."
    return f"Error inesperado ({type(exc).__name__})."


def _fail(session: Session, user_id: int, source: str, message: str) -> None:
    session.add(ImportRun(user_id=user_id, source=source, ok=False, summary={"error": message}))
    session.commit()


def update_fx(session: Session, user_id: int | None) -> str | None:
    """Actualiza las divisas. Devuelve el error, si lo hay."""
    try:
        rates = fx.update(session)
        if user_id is not None:
            session.add(ImportRun(user_id=user_id, source=ECB, ok=True, summary={"rates": rates}))
        session.commit()
        return None
    except Exception as exc:
        session.rollback()
        message = _message(exc)
        if user_id is not None:
            _fail(session, user_id, ECB, message)
        return message


def update_market(session: Session) -> dict[str, str]:
    """Actualiza los datos públicos de mercado. Devuelve los fallos por fuente.

    No se guardan: la pantalla «Mercado» ya dice qué falta o qué se ha quedado antiguo.
    """
    today = date.today()
    errors = market_sources.update(session, today, _message)
    for source in (cochilco, cftc):
        market_sources.attempt(
            session, errors, source.SOURCE,
            lambda source=source: source.update(session, today), _message,  # type: ignore[misc]
        )
    for name, error in errors.items():
        log.warning("Mercado. %s: %s", name, error)
    return errors


def update_ibkr(session: Session, user_id: int, source: str) -> str | None:
    """Descarga e importa el informe. Devuelve el error, si lo hay."""
    try:
        xml = flex.download(keys.get("FLEX_TOKEN"), keys.get("FLEX_QUERY_ID"))
        importing.import_statements(session, user_id, flex.parse(xml), source)
        session.commit()
        return None
    except Exception as exc:
        session.rollback()
        message = _message(exc)
        _fail(session, user_id, source, message)
        return message


def _workday(day: date) -> date:
    """El propio día o el lunes siguiente: un periodo no puede empezar en fin de semana."""
    return day + timedelta(days=7 - day.weekday() if day.weekday() > 4 else 0)


class _History:
    """Recorre el histórico hacia atrás. `end` es el último día que falta por pedir.

    Cada tramo se guarda al llegar: si algo falla, el siguiente intento sigue desde ahí.
    """

    def __init__(self, session: Session, user_id: int, end: date) -> None:
        self.session, self.user_id, self.end = session, user_id, end
        self.new = 0
        self.empty_blocks = 0

    def take(self, begin: date) -> bool:
        """Importa de `begin` a `end`. Falso si Interactive Brokers no tiene ese informe."""
        _pause(10)
        try:
            xml = flex.download(
                keys.get("FLEX_TOKEN"), keys.get("FLEX_QUERY_ID"), period=(begin, self.end)
            )
            statements = flex.parse(xml)
        except flex.FlexNoAccounts:
            return False
        except flex.FlexRejected as exc:
            if exc.code == NOT_AVAILABLE:
                return False
            raise
        if any(st.to_date > self.end or st.from_date < begin for st in statements):
            raise flex.FlexError("Interactive Brokers no respetó las fechas pedidas.")
        self.new += importing.import_statements(
            self.session, self.user_id, statements, "tramo"
        )["new"]
        self.session.commit()
        empty = all(st.empty for st in statements)
        self.empty_blocks = self.empty_blocks + 1 if empty else 0
        self.end = begin - timedelta(days=1)
        return True

    def narrow(self, refused: date) -> None:
        """Busca el primer día disponible después de `refused`.

        Un periodo que empieza antes de abrirse la cuenta se rechaza entero, aunque el resto
        tenga operaciones. También se rechaza si empieza en festivo, de ahí el segundo intento.
        """
        while (self.end - refused).days > 7:
            middle = _workday(refused + (self.end - refused) // 2)
            later = _workday(middle + timedelta(days=4))
            if not (self.take(middle) or (later <= self.end and self.take(later))):
                refused = middle
        day = _workday(refused + timedelta(days=1))
        while day <= self.end and not self.take(day):
            day = _workday(day + timedelta(days=1))

    def run(self) -> None:
        for _ in range(MAX_BLOCKS):
            begin = _workday(self.end - timedelta(days=364))
            if not self.take(begin):
                self.narrow(begin)
                # Si casi todo el tramo estaba disponible, lo rechazado era un festivo.
                if (self.end - begin).days > 7:
                    return
            if self.empty_blocks >= 3:
                return


def _has_old_commissions(session: Session, account: Account) -> bool:
    query = select(Entry.id).where(
        Entry.account_id == account.id, Entry.review == importing.OLD_COMMISSION_REVIEW
    )
    return session.scalar(query.limit(1)) is not None


def update_history(session: Session, user_id: int) -> None:
    """Trae los años anteriores hasta el primer día que ofrece Interactive Brokers."""
    try:
        # El informe normal fija hasta dónde llega lo ya importado.
        if error := update_ibkr(session, user_id, BUTTON):
            _fail(session, user_id, HISTORY, error)
            return
        starts = []
        for account in session.scalars(
            select(Account).where(Account.user_id == user_id, Account.kind == "ibkr")
        ):
            report = portfolio.last_report(session, account)
            period = portfolio.coverage(session, account)
            if report and report.from_date and _has_old_commissions(session, account):
                starts.append(report.from_date)  # se repasa todo para añadirlas
            elif period:
                starts.append(period[0])
        history = _History(session, user_id, max(starts) - timedelta(days=1))
        history.run()
        session.add(
            ImportRun(
                user_id=user_id, source=HISTORY, ok=True,
                summary={"new": history.new, "reason": "inicio"},
            )
        )
        session.commit()
    except Exception as exc:
        session.rollback()
        _fail(session, user_id, HISTORY, _message(exc))


def start(user_id: int, history: bool = False) -> threading.Thread | None:
    """Actualiza en segundo plano: Interactive Brokers puede tardar más de un minuto."""
    lock = acquire()
    if lock is None:
        return None

    def work() -> None:
        try:
            with Session(engine()) as session:
                update_fx(session, user_id)
                if history:
                    update_history(session, user_id)
                else:
                    update_ibkr(session, user_id, BUTTON)
                update_market(session)
        except Exception as exc:
            log.error("Actualización interrumpida: %s", _message(exc))
        finally:
            release(lock)

    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    return thread


def _last(session: Session, user: User, *sources: str) -> ImportRun | None:
    return session.scalar(
        select(ImportRun)
        .where(ImportRun.user_id == user.id, ImportRun.source.in_(sources))
        .order_by(ImportRun.id.desc())
        .limit(1)
    )


def status(session: Session, user: User) -> dict:
    report = session.scalar(
        select(BrokerReport)
        .join(Account, Account.id == BrokerReport.account_id)
        .where(Account.user_id == user.id)
        .order_by(BrokerReport.report_date.desc())
        .limit(1)
    )
    imported = _last(session, user, BUTTON, DAILY, "archivo", "tramo")
    ready = configured_for(user)
    return {
        "configured": ready,
        "running": ready and running(session),
        "ibkr": _last(session, user, BUTTON, DAILY),
        "ecb": _last(session, user, ECB),
        "report": report,
        "history": _last(session, user, HISTORY),
        "missing": imported.summary.get("missing", []) if imported and imported.ok else [],
    }
