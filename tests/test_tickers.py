"""El símbolo y la bolsa junto al nombre de cada compañía."""

import re
from decimal import Decimal

from cartera import companies, tickers
from cartera.models import Instrument, Symbol, User

from .conftest import FLEX, TODAY
from .test_web import _login, client  # noqa: F401


def _own(**changes):
    return Instrument(**{"symbol": "ABC", "currency": "CAD", "asset_class": "STK", **changes})


def _canadian():
    """Una compañía del catálogo que cotiza en Canadá, y su símbolo allí."""
    return next((c, s) for c in companies.catalog().values() for m, s in c.listings if m == "CA")


def test_exchanges_have_their_usual_name():
    assert tickers.own(_own(exchange="TSE")) == "ABC · TSX"
    assert tickers.own(_own(exchange="VENTURE")) == "ABC · TSXV"
    assert tickers.own(_own(exchange="NYSE", currency="USD")) == "ABC · NYSE"
    # Sin bolsa se dice el país, y un fondo no cotiza en ninguna.
    assert tickers.own(_own()) == "ABC · Canadá"
    assert tickers.own(_own(asset_class="FUND")) == "ABC"


def test_catalog_companies_find_their_canadian_exchange(session, user):
    company, symbol = _canadian()
    assert tickers.Tickers(session, user).place("CA", symbol) == "Canadá"
    session.add(Symbol(code="CV", symbol=symbol, kind="Common Stock", name="X", seen_on=TODAY))
    session.flush()
    book = tickers.Tickers(session, user)
    assert book.of(company.key, "CA") == f"{symbol} · TSXV"
    assert book.place("AU", "ZZZ") == "ASX" and book.place("US", "ZZZ") == "EE. UU."
    assert book.of("libre:GB:ZZZ") == "ZZZ · LSE" and book.of("no-existe") == ""
    # El mismo símbolo en otra bolsa canadiense puede ser de otra compañía: no se adivina.
    session.add(Symbol(code="CT", symbol=symbol, kind="Common Stock", name="Y", seen_on=TODAY))
    session.flush()
    assert tickers.Tickers(session, user).place("CA", symbol) == "Canadá"


def test_own_keys_belong_to_their_user(session, user):
    other = User(email="otra@example.com", password_hash="x")
    session.add(other)
    session.flush()
    foreign = Instrument(user_id=other.id, symbol="AJENO", currency="EUR")
    session.add(foreign)
    session.flush()
    assert tickers.Tickers(session, user).of(f"valor:{foreign.id}") == ""
    assert tickers.Tickers(session, other).of(f"valor:{foreign.id}").startswith("AJENO")
    assert tickers.Tickers(session, user).of("valor:no") == ""


def test_pages_show_symbol_and_exchange(client, user, session):  # noqa: F811
    _login(client)
    client.post("/importar/flex", files={"archivo": ("i.xml", FLEX)})
    inst = session.query(Instrument).filter_by(symbol="ORO.F").one()
    shown = tickers.own(inst)
    assert " · " in shown
    for path in ("/", f"/compania/{inst.id}", "/operaciones", "/cuadre"):
        assert shown in client.get(path).text, path


def test_sorting_does_not_carry_exact_figures(client, user, session):  # noqa: F811
    """Un peso con todos sus decimales permitiría deducir los importes que se han tapado."""
    _login(client)
    client.post("/importar/flex", files={"archivo": ("i.xml", FLEX)})
    client.post("/importes", data={"ocultar": "1"})
    values = re.findall(r'data-v="([^"]+)"', client.get("/").text)
    assert values and all(-Decimal(v).as_tuple().exponent <= 4 for v in values)
