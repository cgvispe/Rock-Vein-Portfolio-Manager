"""Canal continuo de Finnhub: cada operación llega cuando se cruza, sin preguntar.

El plan gratuito admite un número limitado de símbolos, así que se escucha siempre la misma lista,
escrita aquí. No depende de la cartera, del seguimiento ni de la pantalla abierta. El resto del
catálogo sigue llegando por vueltas (`prices`), que además dan el cierre anterior.
"""

import json
import logging
import threading
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from urllib.parse import quote

from sqlalchemy import case, func, or_, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from websockets.exceptions import InvalidStatus, WebSocketException
from websockets.sync.client import ClientConnection, connect

from . import keys, prices, refresh, trail
from .db import describe, engine
from .models import CompanyPrice

LOCK = 7_625_012
URL = "wss://ws.finnhub.io"
MARKET = "US"
LIMIT = 50  # símbolos del plan gratuito, según terceros
# Por orden: si el límite fuese menor, se quedan fuera los últimos.
SYMBOLS = (
    "GLD", "SLV", "CPER", "USO", "GDX", "GDXJ", "SIL", "COPX", "URA", "SPY",
    "NEM", "B", "AEM", "FCX", "WPM", "KGC", "PAAS", "AG", "HL", "CDE",
    "CCJ", "UUUU", "MP", "LAC", "TECK", "SU", "CNQ", "NTR", "LIT", "REMX",
    "UUP", "BNO", "UNG", "PPLT", "IAG", "EGO", "EQX", "AGI", "BTG", "HBM",
    "NXE", "DNN", "SSRM", "NG", "FSM", "FANG", "EQT", "PR", "CNX", "HYMC",
)
FLUSH = 1.0  # segundos entre escrituras
SILENT = 90.0  # los fondos grandes cambian de manos cada segundo: más silencio es una avería
FIRST_WAIT, LAST_WAIT = timedelta(seconds=5), timedelta(minutes=15)
JUMP = Decimal("0.05")  # un salto así de una operación a otra tiene que confirmarlo la siguiente

log = logging.getLogger(__name__)
# La biblioteca anota la dirección, que lleva la clave.
_quiet = logging.getLogger("cartera.stream.canal")
_quiet.disabled = True


class StreamError(Exception):
    """Mensaje propio, apto para enseñarlo."""


@dataclass
class _State:
    fails: int = 0
    retry_at: datetime | None = None
    error: str | None = None
    refused: bool = False  # Finnhub ha rechazado parte de la lista en esta conexión


_state = _State()


@dataclass(frozen=True)
class Trade:
    symbol: str
    price: Decimal
    at: datetime


def trades(message: str | bytes) -> list[Trade]:
    """Las operaciones de un mensaje. Los avisos de Finnhub no llevan ninguna."""
    try:
        data = json.loads(message, parse_float=Decimal)
        if data["type"] == "error":  # su texto no se enseña: solo pedimos suscripciones
            _state.refused = True
        if data["type"] != "trade":
            return []
        found = [
            Trade(str(t["s"]), Decimal(t["p"]), datetime.fromtimestamp(t["t"] / 1000, UTC))
            for t in data["data"]
        ]
    except (
        ValueError, KeyError, TypeError, OverflowError, OSError, InvalidOperation,
    ) as exc:
        raise StreamError("No se entiende lo que envía el canal de Finnhub.") from exc
    return [t for t in found if t.price.is_finite() and t.price > 0]


@dataclass
class Book:
    """Lo recibido desde la última escritura."""

    keys: dict[str, str]  # símbolo y clave
    last: dict[str, Trade] = field(default_factory=dict)
    odd: dict[str, Trade] = field(default_factory=dict)
    waiting: dict[tuple[str, datetime], Trade] = field(default_factory=dict)

    def add(self, trade: Trade, now: datetime) -> None:
        if trade.symbol not in self.keys or trade.at > now + timedelta(minutes=1):
            return
        # Fuera del horario normal los precios saltan más y no hay con qué compararlos.
        if not prices.in_session(trade.at):
            return
        last = self.last.get(trade.symbol)
        if last and trade.at < last.at:
            return
        if last and abs(trade.price / last.price - 1) > JUMP:
            odd = self.odd.get(trade.symbol)
            if odd is None or abs(trade.price / odd.price - 1) > JUMP:
                self.odd[trade.symbol] = trade
                return
        self.odd.pop(trade.symbol, None)
        self.last[trade.symbol] = trade
        self.waiting[trade.symbol, trade.at.replace(second=0, microsecond=0)] = trade

    def save(self, session: Session, now: datetime) -> None:
        """Guarda el recorrido y el último precio. La fila la crea la primera vuelta."""
        latest: dict[str, Trade] = {}
        for trade in self.waiting.values():
            latest[trade.symbol] = trade
        # Primero los precios y luego el recorrido, como la vuelta: si cada una empieza por un
        # lado, se esperan mutuamente y la base de datos anula una de las dos.
        for trade in latest.values():
            day = trade.at.astimezone(prices.NEW_YORK).date()
            today, p = CompanyPrice.day == day, trade.price
            session.execute(
                update(CompanyPrice)
                .where(
                    CompanyPrice.company_key == self.keys[trade.symbol],
                    CompanyPrice.market == MARKET,
                    or_(CompanyPrice.at.is_(None), CompanyPrice.at <= trade.at),
                )
                .values(
                    price=p, at=trade.at, day=day, heard_at=now,
                    # Con la primera operación del día, lo de ayer deja de valer.
                    previous=case((today, CompanyPrice.previous), else_=None),
                    high=case((today, func.greatest(CompanyPrice.high, p)), else_=p),
                    low=case((today, func.least(CompanyPrice.low, p)), else_=p),
                )
                .execution_options(synchronize_session=False)
            )
        for trade in self.waiting.values():
            trail.note(session, self.keys[trade.symbol], trade.price, trade.at)
        session.commit()
        self.waiting.clear()


def listened() -> dict[str, str]:
    """Símbolo y clave de lo que se escucha. Igual para todos."""
    known = {symbol: key for key, symbol in prices.symbols(MARKET)}
    return {s: known[s] for s in SYMBOLS[:LIMIT] if s in known}


def _open(key: str) -> ClientConnection:
    # Finnhub documenta la clave en la dirección. No se escribe en ningún registro.
    return connect(f"{URL}?token={quote(key, safe='')}", open_timeout=20, logger=_quiet)


def listen(session: Session, channel: ClientConnection, key: str) -> bool:
    """Escucha hasta que cierra la bolsa o cambia la clave. Dice si ha llegado algo."""
    book = Book(listened())
    _state.refused = False
    for symbol in book.keys:
        channel.send(json.dumps({"type": "subscribe", "symbol": symbol}))
    heard = saved = time.monotonic()
    got = False
    while prices.in_session(datetime.now(UTC)) and keys.get("FINNHUB_KEY") == key:
        try:
            found = trades(channel.recv(timeout=FLUSH))
        except TimeoutError:
            found = []
        now = time.monotonic()
        for trade in found:
            book.add(trade, datetime.now(UTC))
        if found:
            heard, got = now, True
            _state.fails, _state.error = 0, None
        elif now - heard > SILENT:
            raise StreamError("El canal continuo de Finnhub no envía operaciones.")
        if book.waiting and now - saved >= FLUSH:
            book.save(session, datetime.now(UTC))
            saved = now
    if book.waiting:
        book.save(session, datetime.now(UTC))
    return got


def _message(exc: Exception) -> str:
    """Solo textos propios: los de la biblioteca pueden citar la clave."""
    if isinstance(exc, StreamError):
        return str(exc)
    if isinstance(exc, SQLAlchemyError):
        return f"Error de base de datos ({describe(exc)})."
    if isinstance(exc, InvalidStatus):
        code = exc.response.status_code
        if code == 401:
            return "Finnhub no acepta la clave para el canal continuo."
        return f"El canal continuo de Finnhub respondió con el error {code}."
    if isinstance(exc, WebSocketException | OSError):
        return "Se ha cortado el canal continuo de Finnhub."
    return f"Error inesperado ({type(exc).__name__})."


def run(session: Session) -> str | None:
    """Una conexión, de principio a fin. Si falla, apunta cuándo volver a intentarlo."""
    key = keys.get("FINNHUB_KEY")
    try:
        with _open(key) as channel:
            listen(session, channel, key)
        _state.error = None
        return None
    except Exception as exc:
        session.rollback()
        _state.error = _message(exc)
        refused = isinstance(exc, InvalidStatus) and exc.response.status_code in (401, 403)
        wait = LAST_WAIT if refused else min(LAST_WAIT, FIRST_WAIT * 2 ** min(_state.fails, 10))
        _state.fails += 1
        _state.retry_at = datetime.now(UTC) + wait
        log.warning("Canal continuo: %s", _state.error)
        return _state.error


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

    thread = threading.Thread(target=work, daemon=True, name="canal")
    thread.start()
    return thread


def keep_open(now: datetime | None = None) -> bool:
    """Abre el canal si la bolsa está abierta y no lo está ya."""
    now = now or datetime.now(UTC)
    if not keys.get("FINNHUB_KEY") or not prices.in_session(now):
        return False
    if _state.retry_at and now < _state.retry_at:
        return False
    return start() is not None


def refused() -> bool:
    """Si Finnhub no admite la lista entera. Lo que falta sigue llegando por vueltas."""
    return _state.refused


def error() -> str | None:
    return _state.error
