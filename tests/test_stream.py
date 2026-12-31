"""El canal continuo, con un servidor simulado."""

import json
import logging
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import event, select
from websockets.datastructures import Headers
from websockets.exceptions import InvalidStatus
from websockets.http11 import Response

from cartera import funds, keys, prices, stream
from cartera.models import CompanyPrice, PricePoint

KEY = "clave-secreta"
NOON = datetime(2027, 1, 5, 12, tzinfo=prices.NEW_YORK).astimezone(UTC)  # martes
GOLD = funds.PREFIX + "GLD"


def _trade(price, at=NOON, symbol="GLD"):
    return stream.Trade(symbol, Decimal(str(price)), at)


def _message(*found):
    return json.dumps({"type": "trade", "data": [
        {"s": s, "p": p, "t": int(at.timestamp() * 1000), "v": 5} for s, p, at in found]})


class Channel:
    """Devuelve los mensajes dados; después, cierra la bolsa."""

    def __init__(self, messages, close):
        self.messages, self.close, self.sent = list(messages), close, []

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return None

    def send(self, text):
        self.sent.append(json.loads(text))

    def recv(self, timeout):
        if self.messages:
            return self.messages.pop(0)
        self.close()
        raise TimeoutError


@pytest.fixture
def channel(monkeypatch, session):
    monkeypatch.setenv("FINNHUB_KEY", KEY)
    is_open = [True]
    monkeypatch.setattr(prices, "in_session", lambda now: is_open[0])

    def make(*messages):
        made = Channel(messages, lambda: is_open.__setitem__(0, False))
        monkeypatch.setattr(stream, "_open", lambda key: made)
        return made

    return make


def _row(session, at, price=100, previous=99):
    session.add(CompanyPrice(
        company_key=GOLD, market="US", price=price, previous=previous, high=101, low=98,
        day=at.astimezone(prices.NEW_YORK).date(), currency="USD", source="Finnhub", at=at,
    ))
    session.commit()


def test_the_list_is_fixed_and_fits_the_free_plan():
    listened = stream.listened()
    assert len(stream.SYMBOLS) == len(set(stream.SYMBOLS)) == stream.LIMIT
    # Todos están en la lista que ya se pedía por vueltas.
    assert list(listened) == list(stream.SYMBOLS)


def test_saves_each_trade_as_it_arrives(channel, session, caplog):
    caplog.set_level(logging.DEBUG)
    now = datetime.now(UTC)
    _row(session, now - timedelta(minutes=5))
    made = channel('{"type":"ping"}', _message(("GLD", 100.5, now), ("OTRO", 7, now)))
    assert stream.run(session) is None and stream.error() is None
    assert made.sent == [{"type": "subscribe", "symbol": s} for s in stream.SYMBOLS]
    row = session.get(CompanyPrice, (GOLD, "US"), populate_existing=True)
    assert row.price == Decimal("100.5") and row.heard_at and row.asked_at is None
    assert [(p.key, p.price) for p in session.scalars(select(PricePoint))] == [
        (GOLD, Decimal("100.5"))]
    assert KEY not in caplog.text


def test_a_rejected_list_is_told_without_quoting(channel, session):
    now = datetime.now(UTC)
    _row(session, now - timedelta(minutes=5))
    channel(_message(("GLD", 100.5, now)), '{"type":"error","msg":"too many symbols"}')
    assert stream.run(session) is None and stream.refused() and stream.error() is None
    channel(_message(("GLD", 100.6, now)))
    stream.run(session)
    assert not stream.refused()


def test_new_day_and_old_trades(session):
    _row(session, NOON - timedelta(days=1))
    book = stream.Book({"GLD": GOLD})
    book.add(_trade(100.5), NOON)
    book.save(session, NOON)
    row = session.get(CompanyPrice, (GOLD, "US"), populate_existing=True)
    # El cierre anterior lo pone la siguiente vuelta: el de anteayer ya no vale.
    assert (row.previous, row.high, row.low) == (None, Decimal("100.5"), Decimal("100.5"))
    late = stream.Book({"GLD": GOLD})
    late.add(_trade(90, NOON - timedelta(minutes=1)), NOON)
    late.save(session, NOON)
    session.refresh(row)
    assert row.price == Decimal("100.5")


def test_writes_in_the_same_order_as_the_round(session):
    """Con el orden cruzado, las dos escrituras se bloqueaban entre sí."""
    session.add(CompanyPrice(company_key=GOLD, market="US", price=Decimal(1), day=NOON.date(),
                             currency="USD", source="Finnhub", asked_at=NOON))
    session.commit()
    orders = []

    def note(conn, cursor, statement, *rest):
        if statement.startswith(("UPDATE", "INSERT")):
            orders[-1].append(statement.split("SET")[0].split("(")[0].split()[-1])

    bind = session.get_bind()
    event.listen(bind, "before_cursor_execute", note)
    try:
        orders.append([])
        book = stream.Book({"GLD": GOLD})
        book.add(_trade(100), NOON)
        book.save(session, NOON)
        orders.append([])
        later = NOON + timedelta(minutes=1)
        quote = prices.Quote(Decimal(101), later, Decimal(99))
        prices._save(session, prices.SOURCES[0], GOLD, quote)
    finally:
        event.remove(bind, "before_cursor_execute", note)
    assert orders == [["company_prices", "price_points"]] * 2


def test_a_lone_jump_is_not_believed():
    book = stream.Book({"GLD": GOLD})
    for i, price in enumerate((100, 60, 100.1)):  # una operación con un precio suelto
        book.add(_trade(price, NOON + timedelta(seconds=i)), NOON)
    assert book.last["GLD"].price == Decimal("100.1")
    for i, price in enumerate((80, 80.2)):  # la segunda confirma la caída
        book.add(_trade(price, NOON + timedelta(seconds=5 + i)), NOON)
    assert book.last["GLD"].price == Decimal("80.2")


def test_ignores_what_does_not_belong():
    book = stream.Book({"GLD": GOLD})
    book.add(_trade(100, symbol="OTRO"), NOON)
    book.add(_trade(100, NOON + timedelta(hours=1)), NOON)  # del futuro
    book.add(_trade(100, NOON - timedelta(hours=5)), NOON)  # antes de abrir
    assert not book.last and not book.waiting
    assert stream.trades('{"type":"error","msg":"Subscribing to too many symbols"}') == []
    assert stream.trades(_message(("GLD", 0, NOON))) == []
    for text in ("x", "[]", "{}", '{"type":"trade","data":[{"s":"A","p":"x","t":1}]}'):
        with pytest.raises(stream.StreamError):
            stream.trades(text)


def test_failures_wait_longer_each_time(channel, session, monkeypatch, caplog):
    def refuse(key):
        raise OSError(f"wss://x?token={key}")

    monkeypatch.setattr(stream, "_open", refuse)
    waits = []
    for _ in range(3):
        assert "Se ha cortado" in stream.run(session)
        waits.append(round((stream._state.retry_at - datetime.now(UTC)).total_seconds()))
    assert waits == [5, 10, 20] and KEY not in caplog.text

    def reject(key):
        raise InvalidStatus(Response(401, "no", Headers()))

    monkeypatch.setattr(stream, "_open", reject)
    assert "no acepta la clave" in stream.run(session)
    assert stream._state.retry_at - datetime.now(UTC) > timedelta(minutes=14)


def test_silence_is_a_failure(channel, session, monkeypatch):
    monkeypatch.setattr(stream, "SILENT", -1.0)
    channel('{"type":"ping"}')
    assert "no envía operaciones" in stream.run(session)


def test_when_to_open(monkeypatch):
    opened = []
    monkeypatch.setattr(stream, "start", lambda: opened.append(1))
    monkeypatch.delenv("FINNHUB_KEY", raising=False)
    stream.keep_open(NOON)
    monkeypatch.setenv("FINNHUB_KEY", KEY)
    stream.keep_open(NOON - timedelta(hours=8))
    stream._state.retry_at = NOON + timedelta(seconds=1)
    stream.keep_open(NOON)
    assert not opened
    stream.keep_open(NOON + timedelta(seconds=2))
    assert opened == [1] and keys.get("FINNHUB_KEY") == KEY
