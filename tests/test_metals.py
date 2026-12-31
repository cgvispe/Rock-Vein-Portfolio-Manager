"""Metales en directo, con una fuente simulada."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import httpx
import pytest

from cartera import i18n, market, metals
from cartera.models import MetalPrice

from .test_web import _login, client  # noqa: F401

PRICES = {"XAU": 4150, "XAG": 47.5, "XPT": 1400, "XPD": 1100, "HG": 5.9}


@pytest.fixture
def source(monkeypatch):
    sent, state = [], {"at": "2026-12-28T15:00:00Z", "prices": dict(PRICES), "answers": {}}

    def reply(request):
        sent.append(str(request.url))
        symbol = request.url.path.rpartition("/")[2]
        return state["answers"].get(symbol) or httpx.Response(200, json={
            "currency": "USD", "symbol": symbol, "name": symbol,
            "price": state["prices"][symbol], "updatedAt": state["at"],
        })

    real = httpx.Client
    monkeypatch.setattr(metals.httpx, "Client",
                        lambda **kw: real(transport=httpx.MockTransport(reply), **kw))
    monkeypatch.setattr(metals, "_pause", lambda seconds: None)
    return sent, state


def _spots(monkeypatch, **values):
    monkeypatch.setattr(market, "spots", lambda session, today: {
        k: market.Spot(k, Decimal(str(v)), "", date(2026, 12, 23), market.NBP)
        for k, v in values.items()})


def test_names_are_translated():
    english = i18n.catalog("en").exact
    assert {x for m in metals.METALS.values() for x in (m.name, m.unit)} <= set(english)


def _utc(text):
    return datetime.fromisoformat(text).replace(tzinfo=UTC)


def test_always_the_same_five(source, session):
    assert metals.run(session) is None
    assert source[0] == [f"https://api.gold-api.com/price/{s}" for s in PRICES]
    row = session.get(MetalPrice, "XAU")
    assert (row.price, row.at, row.change) == (4150, _utc("2026-12-28T15:00"), None)


def test_change_since_the_previous_session(source, session):
    metals.run(session)
    source[1].update(at="2026-12-28T21:00:00Z", prices=PRICES | {"XAU": 4200})
    metals.run(session)
    assert session.get(MetalPrice, "XAU").change is None  # misma sesión
    # A las 17:00 de Nueva York empieza la siguiente.
    source[1].update(at="2026-12-28T22:30:00Z", prices=PRICES | {"XAU": 4242})
    metals.run(session)
    row = session.get(MetalPrice, "XAU")
    assert (row.change, row.previous_at) == (Decimal("0.01"), _utc("2026-12-28T21:00"))


@pytest.mark.parametrize("at, day, is_open", [
    ("2026-12-28T15:00", date(2026, 12, 28), True), ("2026-12-28T22:30", date(2026, 12, 29), True),
    ("2027-01-01T21:00", date(2027, 1, 1), True), ("2027-01-01T23:00", date(2027, 1, 1), False),
    ("2027-01-03T12:00", date(2027, 1, 1), False), ("2027-01-03T23:00", date(2027, 1, 4), True),
])
def test_sessions(at, day, is_open):
    assert (metals.session_day(_utc(at)), metals.is_open(_utc(at))) == (day, is_open)


@pytest.mark.parametrize("response, text", [
    (httpx.Response(429), "pide esperar"), (httpx.Response(500, text="secreto"), "error 500"),
    (httpx.Response(200, text="<html>"), "No se entiende"),
    (httpx.Response(200, json={"symbol": "XAG", "price": 1, "updatedAt": "2026-12-28T15:00:00Z"}),
     "No se entiende"),
    (httpx.Response(200, json={"symbol": "XAU", "price": 1, "currency": "EUR",
                               "updatedAt": "2026-12-28T15:00:00Z"}), "No se entiende"),
    (httpx.Response(200, json={"symbol": "XAU", "price": "NaN",
                               "updatedAt": "2026-12-28T15:00:00Z"}), "No se entiende"),
])
def test_failures_wait(source, session, response, text):
    source[1]["answers"]["XAU"] = response
    assert text in metals.run(session) and len(source[0]) == 1
    now = datetime.now(UTC)
    assert not metals.due(session, now)
    assert metals.due(session, now + timedelta(minutes=6))
    assert text in metals.board(session, now).error
    source[1]["answers"].clear()
    assert metals.run(session) is None and metals.board(session, now).error is None


def test_when_to_ask(session):
    now = _utc("2026-12-28T15:00")
    assert metals.due(session, now)
    session.add(MetalPrice(symbol="XAU", price=1, at=now, asked_at=now))
    session.commit()
    assert not metals.due(session, now + timedelta(seconds=29))
    assert metals.due(session, now + timedelta(seconds=30))
    saturday = _utc("2027-01-02T12:00")
    session.get(MetalPrice, "XAU").asked_at = saturday
    session.commit()
    assert not metals.due(session, saturday + timedelta(minutes=30))


def test_compared_with_official_data(source, session, monkeypatch):
    metals.run(session)
    now = _utc("2026-12-28T15:05")
    _spots(monkeypatch, oro=4120, cobre=5.9)
    b = metals.board(session, now)
    assert len(b.items) == 5 and not b.far and not b.odd and not any(x.old for x in b.items)
    _spots(monkeypatch, oro=3500, cobre=0.4)  # el cobre, en otra unidad
    b = metals.board(session, now + timedelta(hours=1))
    assert b.far and [x.symbol for x in b.odd] == ["HG"] and len(b.items) == 4
    assert all(x.old for x in b.items)


def test_page_works_without_any_key(source, session, client, monkeypatch):  # noqa: F811
    assert client.get("/mercado/directo").url.path == "/entrar"
    assert client.get("/mercado/recorrido?valor=metal:XAU").url.path == "/entrar"
    _login(client)
    assert client.get("/mercado/directo").json()["valores"] == {}
    source[1]["at"] = datetime.now(UTC).isoformat()
    metals.run(session)
    _spots(monkeypatch, oro=3500, cobre=0.4)
    page = client.get("/mercado").text
    assert "Desconfía del precio del oro" in page and "Cobre: no se enseña" in page
    session.get(MetalPrice, "XAU").previous = Decimal(4000)
    session.commit()
    data = client.get("/mercado/directo").json()
    assert "bolsa" not in data and "metal:HG" not in data["valores"]
    gold = data["valores"]["metal:XAU"]
    assert (gold["nombre"], gold["precio"], gold["previo"]) == ("Oro", 4150, 4000)
    assert [p[1] for p in data["recorridos"]["metal:XAU"]] == [4150]
    assert len(client.get("/mercado/recorrido?valor=metal:XAU").json()) == 1
    # Los de la bolsa son solo para quien puso la clave.
    assert client.get("/mercado/recorrido?valor=fondo:GLD").status_code == 404
    later = client.get(f"/mercado/directo?desde={data['ahora'] + 60_000}").json()
    assert later["valores"] == {} and "recorridos" not in later


def test_session_span():
    start, end = metals.session_span(_utc("2027-01-02T12:00"))  # sábado: la del viernes
    assert (start, end) == (_utc("2026-12-31T22:00"), _utc("2027-01-01T22:00"))
