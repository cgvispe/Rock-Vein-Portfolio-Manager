"""Screener con un catálogo ficticio."""

import zipfile
from datetime import timedelta
from decimal import Decimal
from io import BytesIO
from urllib.parse import parse_qsl

import pytest
from sqlalchemy import select

from cartera import companies, prices, screener
from cartera.models import (
    CompanyPrice,
    Instrument,
    Price,
    Screen,
    SecAccounts,
    SecCompany,
    SecDay,
    User,
    Watch,
)

from .conftest import TODAY
from .test_ideas import _filing, _trade, world  # noqa: F401
from .test_web import _login, client  # noqa: F401


def _criteria(query):
    found, wrong = screener.read(parse_qsl(query))
    assert not wrong
    return found


def _names(session, user, query):
    result = screener.apply(screener.build(session, user, TODAY), _criteria(query))
    return [r.key for r in result.rows], [r.key for r in result.unknown]


def _accounts(session, key, cik, days=60, **values):
    data = {
        "currency": "CAD", "cash": Decimal(20_000_000), "pace": Decimal(-10_000_000),
        "invested": True, "shares": Decimal(100_000_000), "shares_on": TODAY,
        "shares_before": Decimal(80_000_000), "shares_before_on": TODAY - timedelta(days=365),
    } | values
    session.add(SecAccounts(
        cik=cik, company_key=key, checked_on=TODAY, cash_on=TODAY - timedelta(days=days), **data
    ))


@pytest.fixture
def quoted(world, session, user, monkeypatch):  # noqa: F811
    monkeypatch.setattr(prices, "allowed", lambda user: True)
    for key, price in (("obra", "0.8"), ("mina", "10"), ("plan", "1")):
        session.add(CompanyPrice(
            company_key=key, market="US", price=Decimal(price), day=TODAY, currency="USD",
            source="Finnhub",
        ))
    _accounts(session, "obra", 1)
    _accounts(session, "mina", 2, days=300, pace=Decimal(5_000_000))
    _accounts(session, "plan", 3, invested=False)
    session.commit()


def test_figures(quoted, session, user):
    rows = {r.key: r for r in screener.build(session, user, TODAY)}
    assert "vacia" not in rows  # sin proyectos no hay nada que filtrar
    obra = rows["obra"]
    # 1 CAD son 1,25 / 1,6 USD.
    assert obra.size == 80_000_000 and obra.cash == Decimal("15625000")
    assert obra.months == 24 and obra.dilution == Decimal("0.25") and obra.fresh
    assert obra.backed == obra.cash / obra.size
    assert rows["mina"].earns and not rows["mina"].fresh
    # Cotiza en Australia: su título en EE. UU. puede ser varias acciones. Y no separa la inversión.
    assert rows["plan"].size is None and rows["plan"].months is None
    assert rows["uranio"].quote is None and rows["uranio"].size is None


def test_filters_combine_and_missing_data_is_kept_apart(quoted, session, user):
    assert _names(session, user, "valor_max=100") == (["obra"], ["plan", "cobriza", "uranio"])
    assert _names(session, user, "valor_max=100&metal=Cobre") == ([], ["cobriza"])
    # Las cuentas viejas no cuentan salvo que se pida.
    assert "mina" in _names(session, user, "meses_min=12")[1]
    assert _names(session, user, "meses_min=12&antiguas=1")[0] == ["obra", "mina"]
    assert _names(session, user, "meses_max=24&antiguas=1")[0] == ["obra"]
    assert _names(session, user, "tendencia=up") == (["obra", "plan", "mina"], ["uranio"])
    assert _names(session, user, "q=uranio")[0] == ["uranio"]
    assert _names(session, user, "mercado=AU")[0] == ["plan"]


def test_metal_country_and_stage_belong_to_the_same_project(world, session, user):  # noqa: F811
    assert _names(session, user, "metal=Oro&pais=Chile&fase=Producción") == ([], [])
    assert _names(session, user, "metal=Oro&pais=Chile&fase=Construcción")[0] == ["cobriza"]
    assert _names(session, user, "metal=Oro&pais=Chile&principal=1")[0] == []


def test_unknown_stage_is_not_a_no(monkeypatch, world, session, user):  # noqa: F811
    from .test_ideas import _company, _project
    monkeypatch.setattr(companies, "catalog", lambda: {
        c.key: c for c in [_company("niebla", _project("x", "Sin dato"))]})
    assert _names(session, user, "fase=Exploración") == ([], ["niebla"])


def test_insiders_and_news(quoted, session, user):
    session.add_all([SecDay(day=TODAY), SecCompany(cik=1, company_key="obra"),
                     SecCompany(cik=2, company_key="mina")])
    form = _filing(session, 1, "obra", "4")
    _trade(session, form, "Ana")
    _trade(session, form, "Luis")
    _trade(session, form, "Eva", planned=True)
    _filing(session, 2, "mina", title="Mina announces bought deal financing")
    session.commit()
    assert _names(session, user, "compras=2") == (["obra"], ["plan", "cobriza", "uranio"])
    assert _names(session, user, "nota=dinero")[0] == ["mina"]


def test_order_leaves_missing_data_last(quoted, session, user):
    rows = screener.build(session, user, TODAY)
    for down in (True, False):
        keys = [r.key for r in screener.order(rows, "valor", down)]
        assert keys[:2] == (["mina", "obra"] if down else ["obra", "mina"])
        assert keys[2:] == ["cobriza", "plan", "uranio"]
    for key in screener.SORTS:
        assert len(screener.order(rows, key, True)) == len(rows)


def test_address_round_trip_and_wrong_values():
    query = ("q=oro&metal=Oro&pais=Chile&fase=Producción&mercado=CA&principal=1&antiguas=1"
             "&mias=nuevas&tendencia=up&nota=hito&compras=2&valor_max=1500&margen_min=-10")
    found = _criteria(query)
    assert screener.read(found.query())[0] == found
    assert len(found.chips) == 11
    for _, rest in found.chips:
        assert len(screener.read(parse_qsl(rest))[0].query()) < len(found.query())
    # Un número con puntos de miles solo se admite donde no cabe duda.
    assert _criteria("valor_max=1.500").limits == (("valor", "max", Decimal(1500)),)
    empty, wrong = screener.read(parse_qsl("precio_min=1.500&metal=Queso&compras=9&fase="))
    assert len(wrong) == 1 and not empty.query()


def test_ready_searches_are_valid():
    for _, _, query in screener.READY:
        found = _criteria(query)
        assert found.query()
        params = dict(parse_qsl(query))
        assert params.get("orden", "valor") in screener.SORTS
        assert params.get("vista", "resumen") in screener.VIEWS


def test_pages(client, session):  # noqa: F811
    _login(client)
    for view in screener.VIEWS:
        page = client.get(f"/screener?vista={view}&metal=Uranio")
        assert page.status_code == 200 and "Cameco" in page.text
    assert "Hecla" not in page.text
    assert "es ambiguo" in client.get("/screener?precio_min=1.500").text
    assert client.get("/screener?orden=inventado&vista=x&sentido=y").status_code == 200
    assert "podrían cumplir" in client.get("/screener?valor_min=1").text
    assert "falta algún dato" in client.get("/screener?valor_min=1&faltan=1").text
    assert "&lt;b&gt;" in client.get("/screener?q=<b>").text
    book = client.get("/screener.xlsx?metal=Uranio")
    with zipfile.ZipFile(BytesIO(book.content)) as z:
        sheet = z.read("xl/worksheets/sheet1.xml").decode()
    assert "Cameco" in sheet and "Hecla" not in sheet


def test_company_page_without_following(client, session):  # noqa: F811
    _login(client)
    page = client.get("/ficha/cameco").text
    assert "Cigar Lake" in page and "Datos clave" in page and "Seguir esta compañía" in page
    assert client.get("/ficha/inventada").status_code == 404
    followed = client.post("/seguimiento", data={"clave": "cameco", "volver": "ficha"})
    assert "Dejar de seguir" in followed.text and "/seguimiento/" in str(followed.url)


def test_ownership_is_of_each_user(world, session, user):  # noqa: F811
    other = User(email="b@example.com", password_hash="")
    session.add(other)
    session.flush()
    session.add(Watch(user_id=user.id, company_key="obra", name="Obra"))
    session.commit()
    assert _names(session, user, "mias=sigo")[0] == ["obra"]
    assert _names(session, other, "mias=sigo")[0] == []
    assert "obra" not in _names(session, user, "mias=nuevas")[0]


def test_own_price_when_there_is_no_other(quoted, session, user):
    """Lo que está en cartera usa el precio de sus informes si es más nuevo."""
    mine = Instrument(user_id=user.id, symbol="OBRA", name="Obra", exchange="TSE", currency="CAD")
    session.add(mine)
    session.flush()
    session.add(Price(instrument_id=mine.id, price_date=TODAY, close=Decimal(2), source="flex"))
    session.commit()
    found = screener._own_quotes(session, {"cobriza": mine}, TODAY)
    assert found["cobriza"].price == 2 and found["cobriza"].market == "CA"
    assert not screener._own_quotes(session, {"cobriza": mine}, TODAY + timedelta(days=30))


def test_saved_search_says_who_enters_and_leaves(client, session, world, monkeypatch):  # noqa: F811
    _login(client)
    query = "fase=Construcción&metal=Oro&orden=nombre&vista=x&otro=1"
    page = client.post("/screener/guardar", data={"nombre": "Obras", "busqueda": query})
    assert "Búsqueda guardada" in page.text and "Entra" not in page.text
    saved = session.scalars(select(Screen)).one()
    assert saved.seen == ["obra", "cobriza"] and "otro" not in saved.query
    assert "orden=nombre" in saved.query and "vista" not in saved.query
    saved.seen = ["obra", "mina"]
    session.commit()
    page = client.get("/screener").text
    assert "Entra" in page and ">Cobriza</a>" in page and "Sale</b> Mina" in page
    client.post(f"/screener/{saved.id}/vista")
    session.expire_all()
    assert saved.seen == ["obra", "cobriza"]
    # Con el mismo nombre se sustituye, y hace falta algún filtro.
    client.post("/screener/guardar", data={"nombre": "Obras", "busqueda": "metal=Uranio"})
    session.expire_all()
    assert session.scalars(select(Screen)).one().seen == ["uranio"]
    assert "Pon algún filtro" in client.post(
        "/screener/guardar", data={"nombre": "Todo", "busqueda": "orden=valor"}).text
    client.post(f"/screener/{saved.id}/borrar")
    session.expire_all()
    assert not session.scalars(select(Screen)).all()


def test_oil_companies_have_no_points(world, session, user, monkeypatch):  # noqa: F811
    monkeypatch.setattr(companies, "sells_fuel", lambda key: key == "mina")
    rows = {r.key: r for r in screener.build(session, user, TODAY)}
    assert rows["mina"].points is None and not rows["mina"].reasons
    assert rows["obra"].points is not None
    # Sin puntos va al final, se ordene como se ordene.
    assert screener.order(list(rows.values()), "puntos", False)[-1].key == "mina"


def test_header_search_opens_the_company(client, session, world):  # noqa: F811
    _login(client)

    def go(text):
        return client.get(f"/buscar?q={text}", follow_redirects=False).headers["location"]

    ticker = companies.catalog()["mina"].listings[0][1]
    assert go(ticker) == go("Mina") == "/ficha/mina"
    assert go("nadie") == "/screener?q=nadie"
    found = client.get("/buscar/lista?q=mina").json()
    assert found[0] == {"nombre": "Mina", "simbolos": f"{ticker} · Canadá", "ir": "/ficha/mina"}
    assert client.get("/buscar/lista?q=").json() == []


def test_watchlist_shows_the_figures(quoted, client, session):  # noqa: F811
    _login(client)
    client.post("/seguimiento", data={"clave": "obra"})
    page = client.get("/seguimiento").text
    assert 'data-vivo="obra"' in page and "0,800 USD" in page and ">80</td>" in page


def test_alert_link_reaches_the_quote(quoted, client, session):  # noqa: F811
    _login(client)
    link = "/alertas?para=cotiza:mina:US"
    assert link in client.get("/ficha/mina").text
    assert '<option value="cotiza:mina:US" selected>' in client.get(link).text


def test_companies_side_by_side(quoted, client, session):  # noqa: F811
    _login(client)
    assert "Elige aquí la primera" in client.get("/comparar").text
    page = client.get("/comparar?c=obra&c=mina&c=obra&c=nadie").text
    assert page.index('href="/ficha/obra"') < page.index('href="/ficha/mina"')
    assert "0,800 USD" in page and page.count('scope="col"') == 2
    assert 'value="nadie"' not in page and 'href="/comparar?c=mina"' in page
    every = "&".join(f"c={k}" for k in companies.catalog())
    assert client.get(f"/comparar?{every}").text.count('scope="col"') <= screener.MAX_COMPARED
    assert 'form="comparar"' in client.get("/screener").text
