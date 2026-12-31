"""«Tus valores en la sesión»: qué es de la persona y qué se enseña con los importes ocultos."""

import json
import re
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from cartera import mine, panel, portfolio, prices
from cartera.models import CompanyPrice, Instrument, Watch

from .conftest import TODAY
from .test_web import PASSWORD, client  # noqa: F401


def _login(client):  # noqa: F811
    # Sin seguir a la portada, que necesita la cartera entera y no estas dos posiciones sueltas.
    client.post("/entrar", data={"email": "ana@example.com", "password": PASSWORD},
                follow_redirects=False)


def _instrument(user, number, symbol, exchange, currency, key=None):
    return Instrument(id=number, user_id=user.id, symbol=symbol, name=symbol, exchange=exchange,
                      currency=currency, asset_class="STK", company_key=key, multiplier=1)


@pytest.fixture
def held(session, user, monkeypatch):
    """Cien títulos de Barrick en Toronto y otros cien de una australiana."""
    monkeypatch.setenv("FINNHUB_KEY", "ficticia")
    monkeypatch.setenv("FINNHUB_USER_EMAIL", user.email)
    monkeypatch.setattr(prices, "keep_fresh", lambda s: None)
    barrick = _instrument(user, 901, "ABX", "TSE", "CAD", "barrick-mining")
    other = _instrument(user, 902, "29M", "ASX", "AUD", "29metals")
    session.add_all([barrick, other])
    now = datetime.now(UTC)
    session.add(CompanyPrice(
        company_key="barrick-mining", market="US", price=Decimal(33), previous=Decimal(30),
        day=now.astimezone(prices.NEW_YORK).date(), currency="USD", source="Finnhub",
        at=now - timedelta(minutes=2), asked_at=now,
    ))
    session.add(Watch(user_id=user.id, company_key="newmont", market="US", symbol="NEM",
                      name="Newmont"))
    session.add(Watch(user_id=user.id, company_key="libre:US:ZZZ", market="US", symbol="ZZZ",
                      name="Fuera del catálogo"))
    session.commit()

    def position(inst):
        row = portfolio.Row(None, inst, Decimal(100), None, Decimal(40), TODAY,
                            weight=Decimal("0.25"))
        return panel.Position(inst, [row])

    monkeypatch.setattr(panel, "positions", lambda current: [position(barrick), position(other)])
    return barrick, other


def test_what_is_live_and_what_is_not(held, session, user):
    found = mine.build(session, user, TODAY)
    assert [v.key for v in found.live] == ["barrick-mining"]
    value = found.live[0]
    # 100 títulos y 1,25 dólares por euro: cada dólar que sube son 80 euros.
    assert (value.units, value.weight, value.elsewhere) == (80, Decimal("0.25"), "ABX · TSX")
    assert found.covered == Decimal("0.25")
    out = {v.key: v for v in found.out}
    assert set(out) == {"29metals", "newmont", "libre:US:ZZZ"}
    assert out["newmont"].asked and not out["libre:US:ZZZ"].asked


def test_several_shares_in_one_receipt_are_not_added(held, session, user, monkeypatch):
    monkeypatch.setattr(prices, "one_to_one", lambda company, market: False)
    found = mine.build(session, user, TODAY)
    assert found.live[0].units is None and found.covered == 0
    assert mine.payload(found, False)["valores"][0]["cuenta"] is False


def test_page(held, session, client):  # noqa: F811
    assert client.get("/sesion").url.path == "/entrar"
    _login(client)
    page = client.get("/sesion").text
    own = json.loads(re.search(r'id="sesion">(.*?)</script>', page)[1])["valores"]
    assert [(v["clave"], v["titulos"], v["tuya"]) for v in own] == [("barrick-mining", 80.0, True)]
    assert "No cotiza en EE. UU." in page and "No está en el catálogo" in page
    assert "Finnhub todavía no ha dado su precio" in page and " style=" not in page
    # Los precios se piden enteros: la respuesta no dice qué tiene.
    assert "titulos" not in client.get("/mercado/directo").text
    client.post("/importes", data={"ocultar": "true"},
                follow_redirects=False)
    hidden = client.get("/sesion").text
    own = json.loads(re.search(r'id="sesion">(.*?)</script>', hidden)[1])["valores"]
    assert own[0]["titulos"] is None and own[0]["cuenta"] is True


def test_without_the_key_everything_is_out(held, session, user, client, monkeypatch):  # noqa: F811
    monkeypatch.delenv("FINNHUB_KEY")
    _login(client)
    page = client.get("/sesion").text
    assert not mine.build(session, user, TODAY).live
    assert "/ajustes?abrir=finnhub#finnhub" in page and "Falta la clave de Finnhub" in page
    assert "ABX · TSX" in page and "Newmont" in page


def test_empty(client):  # noqa: F811
    _login(client)
    assert "Todavía no tienes acciones" in client.get("/sesion").text
