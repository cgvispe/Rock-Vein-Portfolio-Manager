"""Catálogo de compañías, relleno automático y correcciones del usuario."""

from decimal import Decimal

import pytest
from sqlalchemy import select

from cartera import companies, flex, importing, portfolio
from cartera.models import Analysis, Instrument, ProjectEdit
from cartera.studies import Subject

from .conftest import FLEX, TODAY
from .test_web import _login, client  # noqa: F401

# El valor ficticio COBF pasa a ser una compañía real del catálogo con varios metales.
HUDBAY = FLEX.replace(b"COBRE FICTICIO INC", b"HUDBAY MINERALS INC").replace(b"COBF", b"HBM")


def _stock(symbol, name="", currency="CAD", exchange="", isin=None, asset_class="STK"):
    return Instrument(
        id=1, symbol=symbol, name=name, currency=currency, exchange=exchange, isin=isin,
        asset_class=asset_class,
    )


def test_catalog_is_well_formed():
    raw = companies.catalog().values()
    assert len(raw) >= 100
    listings = [pair for c in raw for pair in c.listings]
    assert len(listings) == len(set(listings))
    for c in raw:
        assert c.projects and len({p.key for p in c.projects}) == len(c.projects)
        assert {market for market, _ in c.listings} <= {"CA", "US", "AU", "GB"}
        for p in c.projects:
            assert p.metals and set(p.metals) <= {*companies.METALS, *companies.FUELS}, p
            assert p.stage in companies.STAGES and p.country, p
            assert p.source.startswith("https://") and p.checked <= TODAY.replace(day=31), p
            assert p.stake is None or 0 < p.stake <= 100, p


@pytest.mark.parametrize(
    "stock, key",
    [
        (_stock("AEM", "AGNICO EAGLE MINES LTD", exchange="TSE"), "agnico-eagle-mines"),
        (_stock("B", "BARRICK MINING CORP", "USD", "NYSE"), "barrick-mining"),
        (_stock("GGP", currency="GBP"), "greatland-resources"),  # apunte manual, sin nombre
        (_stock("NG", "NOVAGOLD RESOURCES INC", "USD", "AMEX"), "novagold-resources"),
        (_stock("B", "BANCO FICTICIO", "USD", "NYSE"), None),  # símbolo reutilizado
        # Una bolsa que no consta: solo vale el nombre completo.
        (_stock("AE9", "AGNICO EAGLE MINES LTD", "EUR", "IBIS"), "agnico-eagle-mines"),
        (_stock("AE9", "AGNICO FICTICIA LTD", "EUR", "IBIS"), None),
        (_stock("SU", "SUNCOR ENERGY INC", exchange="TSE"), "suncor-energy"),
        (_stock("USAU", "US GOLD CORP", "USD", "NASDAQ"), "us-gold"),
        (_stock("AEM", asset_class="FUND"), None),
        (_stock("ORO.F", "ORO FICTICIO CORP", exchange="VENTURE"), None),
    ],
)
def test_match(stock, key):
    found = companies.match(stock)
    assert (found.key if found else None) == key


def test_concentration_does_not_split_mixed_companies(session, user):
    importing.import_statements(session, user.id, flex.parse(HUDBAY), "archivo")
    session.commit()
    p = portfolio.build(session, user, TODAY)
    metals = {e.name: e for e in p.groups["Metal"]}
    # HBM vale 100×22/1,25: cuenta entera en cada metal, como compartida.
    assert metals["Cobre"].shared == metals["Oro"].shared == Decimal(1760)
    assert metals["Cobre"].only == 0
    assert metals["Sin clasificar"].only == Decimal("937.5")
    countries = {e.name for e in p.groups["País del proyecto"]}
    assert {"Canadá", "Perú", "Estados Unidos"} <= countries
    assert sum(e.only + e.shared for e in p.groups["Divisa"]) == p.total


def test_correct_hide_and_restore(client, session):  # noqa: F811
    _login(client)
    client.post("/importar/flex", files={"archivo": ("i.xml", HUDBAY)})
    inst = session.scalars(select(Instrument).where(Instrument.symbol == "HBM")).one()
    base = f"/valores/{inst.id}/proyecto"
    assert "Hudbay Minerals" in client.get("/valores").text
    form = {"clave": "constancia", "nombre": "Constancia", "metales": ["Oro", "Cobre"],
            "pais": "Perú", "fase": "Producción", "participacion": "99,5", "fuente": "Mi nota"}
    assert "proyecto guardado" in client.post(base, data=form).text
    edit = session.scalars(select(ProjectEdit)).one()
    # El cobre ya era el principal y lo sigue siendo.
    assert (edit.stake, edit.metals) == (Decimal("99.5"), ["Cobre", "Oro"])
    assert "Dato tuyo" in client.get("/valores").text
    assert "El catálogo dice" in client.get(f"{base}?clave=constancia").text

    client.post(f"{base}/ocultar", data={"clave": "constancia"})
    assert "Quitado, no cuenta" in client.get("/valores").text
    assert "Perú" not in client.get("/").text
    client.post(f"{base}/restaurar", data={"clave": "constancia"})
    session.expire_all()
    assert session.scalars(select(ProjectEdit)).all() == []


def test_add_project_outside_catalog(client, session):  # noqa: F811
    _login(client)
    client.post("/importar/flex", files={"archivo": ("i.xml", FLEX)})
    inst = session.scalars(select(Instrument).where(Instrument.symbol == "ORO.F")).one()
    base = f"/valores/{inst.id}/proyecto"
    form = {"nombre": "Mina <b>", "metales": "Plata", "pais": "México", "fase": "Exploración",
            "fuente": "javascript:alert(1)"}
    assert "Faltan" in client.post(base, data=form | {"pais": " "}).text
    assert "participación" in client.post(base, data=form | {"participacion": "120"}).text
    page = client.post(base, data=form).text
    assert "Mina &lt;b&gt;" in page and 'href="javascript' not in page
    assert "Plata" in client.get("/").text


def test_choose_company_by_hand(client, session):  # noqa: F811
    _login(client)
    client.post("/importar/flex", files={"archivo": ("i.xml", HUDBAY)})
    inst = session.scalars(select(Instrument).where(Instrument.symbol == "HBM")).one()
    url = f"/valores/{inst.id}/compania"
    client.post(url, data={"compania": companies.NO_COMPANY})
    assert "Constancia" not in client.get("/valores").text
    client.post(url, data={"compania": "cameco"})
    assert "Cigar Lake" in client.get("/valores").text
    client.post(url, data={"compania": ""})
    assert "Constancia" in client.get("/valores").text
    assert client.post(url, data={"compania": "inventada"}).status_code == 400


def _label(stock, attr="metal", **typed):
    for name, value in typed.items():
        setattr(stock, name, value)
    found = companies.label(stock, companies.profile(stock, companies.Own({}, {})), attr)
    return found.names, found.origin


@pytest.mark.parametrize(
    "stock, metals, origin",
    [
        (_stock("PHYS", "SPROTT PHYSICAL GOLD TRUST", "USD"), ["Oro"], companies.BY_FUND),
        (_stock("X", "FICTICIO S&P 500 UCITS ETF", "EUR"), ["Fondos"], companies.BY_FUND),
        (_stock("F", "Fondo ficticio", "EUR", asset_class="FUND"), ["Fondos"], companies.BY_CLASS),
        (_stock("W", "ORO WARRANT", asset_class="WAR"), ["Opciones y warrants"],
         companies.BY_CLASS),
        (_stock("SU", "SUNCOR ENERGY INC"), ["Petróleo"], companies.CATALOGUE),
        # El nombre de una compañía no basta, ni «trust» sin un metal.
        (_stock("GLD", "FICTICIA GOLD CORP"), [], ""),
        (_stock("T", "FICTICIO ROYALTY TRUST"), [], ""),
    ],
)
def test_what_is_not_a_catalogued_company(stock, metals, origin):
    assert _label(stock) == (metals, origin)


def test_what_the_user_typed_always_wins():
    assert _label(_stock("SU", "SUNCOR ENERGY INC"), metal="Oro") == (["Oro"], companies.YOURS)
    # Si solo era una parte de lo que ahora se sabe, se usa lo más completo.
    metals, origin = _label(_stock("HBM", "HUDBAY MINERALS INC"), metal="Cobre")
    assert {"Cobre", "Oro"} <= set(metals) and origin == companies.CATALOGUE
    # Lo que no es una compañía minera no tiene fase ni país que preguntar.
    assert _label(_stock("X", "X"), "stage", metal="No minera")[0] == ["No aplica"]


def test_page_only_asks_for_what_nobody_knows(client, session):  # noqa: F811
    _login(client)
    known = HUDBAY.replace(b"ORO FICTICIO CORP", b"FICTICIO GOLD ETF")
    client.post("/importar/flex", files={"archivo": ("i.xml", known)})
    page = client.get("/valores").text
    assert "No tienes que rellenar nada" in page and "Solo falta esto" not in page
    assert "Nombre del fondo" in page


def test_a_name_is_only_a_suggestion(client, session):  # noqa: F811
    _login(client)
    client.post("/importar/flex", files={"archivo": ("i.xml", FLEX)})
    inst = session.scalars(select(Instrument).where(Instrument.symbol == "ORO.F")).one()
    page = client.get("/valores").text
    assert "0 ya están clasificados" in page and "El nombre sugiere oro" in page
    assert "Sin clasificar" in client.get("/").text
    page = client.post(f"/valores/{inst.id}", data={"metal": "Oro"}).text
    assert "1 ya están clasificados" in page and "El nombre sugiere oro" not in page
    assert "Lo pusiste tú" in page
    # Al cambiarla por una del catálogo con otros metales, se puede volver a lo automático.
    page = client.post(f"/valores/{inst.id}/compania", data={"compania": "suncor-energy"}).text
    assert "Usar lo automático" in page
    assert "Usar lo automático" not in client.post(f"/valores/{inst.id}").text


def test_projects_come_from_the_users_own_analysis(client, session, user):  # noqa: F811
    _login(client)
    client.post("/importar/flex", files={"archivo": ("i.xml", FLEX)})
    inst = session.scalars(select(Instrument).where(Instrument.symbol == "ORO.F")).one()
    project = {"nombre": "Pozo Uno", "lugar": "Alberta, Canadá", "metales": ["Petróleo", "X"],
               "situacion": "En producción desde 2020"}
    mine = Analysis(
        user_id=user.id, company="Oro Ficticio", company_key=companies.own_key(inst),
        share_price=1, currency="CAD", fx=1, status="failed", provider="", model="",
        steps={"portada": {"proyectos": [project]}},
    )
    session.add(mine)
    session.commit()
    assert "Pozo Uno" not in client.get("/valores").text  # sin terminar no cuenta
    mine.status = "done"
    session.commit()
    page = client.get("/valores").text
    assert "Pozo Uno" in page and "Tu análisis" in page
    found = companies.profile(inst, companies.edits(session, user))
    assert (found.metals, found.countries, found.stages) == (
        ["Petróleo"], ["Canadá"], ["Producción"])
    base, key = f"/valores/{inst.id}/proyecto", found.projects[0].key
    client.post(base, data={"clave": key, "nombre": "Pozo Uno", "metales": "Gas natural",
                            "pais": "Canadá", "fase": "Parada"})
    assert "Tu análisis dice" in client.get(base, params={"clave": key}).text
    fixed = companies.profile(inst, companies.edits(session, user))
    assert (fixed.metals, fixed.stages) == (["Gas natural"], ["Parada"])
    client.post(f"{base}/restaurar", data={"clave": key})
    back = companies.profile(inst, companies.edits(session, user))
    assert back.metals == ["Petróleo"]


def test_known_sites_are_not_asked():
    known = companies._webs()
    listings = {pair for c in companies.catalog().values() for pair in c.listings}
    assert known and not known.keys() & listings
    assert all(companies.site(web) == web for _, web in known.values())
    (market, symbol), (name, web) = next(iter(known.items()))
    assert companies.web(market, symbol, name.upper()) == web
    assert companies.web(market, symbol, "Banco Ficticio") == ""  # símbolo reutilizado
    listed = Subject(f"libre:{market}:{symbol}", name, {f"libre:{market}:{symbol}"}, False)
    assert listed.sites == [web]


def test_made_materials_are_not_mines():
    maker = _stock("GRA", "NANOXPLORE INC", exchange="TSE")
    profile = companies.profile(maker, companies.Own({}, {}))
    assert companies.makes_material(profile.key) and not companies.is_miner(profile.key)
    assert companies.is_miner("hudbay-minerals") and not companies.is_miner("suncor-energy")
    # Decir que no es minera no contradice al catálogo; elegir otro metal, sí.
    maker.metal = "No minera"
    assert companies.label(maker, profile, "metal").names == ["Grafeno"]
    maker.metal = "Oro"
    assert companies.label(maker, profile, "metal").names == ["Oro"]
    miner = _stock("HBM", "HUDBAY MINERALS INC", exchange="TSE")
    miner.metal = "No minera"
    profile = companies.profile(miner, companies.Own({}, {}))
    assert companies.label(miner, profile, "metal").names == ["No minera"]
