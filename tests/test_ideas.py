"""Buscador de ideas con un catálogo ficticio."""

from datetime import date, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select

from cartera import accounts, companies, ideas, market, studies
from cartera import technical as ta
from cartera.models import (
    Analysis,
    IdeaSearch,
    InsiderTrade,
    SecAccounts,
    SecCompany,
    SecDay,
    SecFiling,
    User,
    Watch,
)

from .conftest import TODAY
from .test_web import _login, client  # noqa: F401


def _project(key, stage, metals=("Oro",), country="Canadá", stake=100, checked=TODAY):
    return companies.Project(
        key, key.title(), tuple(metals), country, stage,
        None if stake is None else Decimal(str(stake)), "https://example.com/", checked,
    )


def _company(key, *projects, where="CA"):
    return companies.Company(key, key.title(), ((where, key.upper()),), (), projects)


CATALOG = [
    _company("obra", _project("alfa", "Construcción")),
    _company("plan", _project("beta", "Desarrollo"), where="AU"),
    _company("mina", _project("gamma", "Producción")),
    _company("cobriza", _project("delta", "Construcción", ["Cobre", "Oro"], "Chile", 49.5),
             _project("mina-vieja", "Producción", ["Cobre"], "Chile")),
    _company("uranio", _project("epsilon", "Construcción", ["Uranio"], "Namibia")),
    _company("vacia"),
]


def _indicator(key, trend, stale=False):
    series = market.SERIES[key]
    return market.Indicator(series, ta.Reading(series.freq, 1, TODAY, 1.0, trend=trend), [], stale)


@pytest.fixture
def world(monkeypatch):
    """Oro al alza, cobre sin dirección y dólar canadiense a la baja."""
    state = [_indicator("oro", ta.UP), _indicator("cobre", ta.FLAT), _indicator("cad", ta.DOWN)]
    monkeypatch.setattr(companies, "catalog", lambda: {c.key: c for c in CATALOG})
    monkeypatch.setattr(market, "indicators", lambda session, today: state)
    return state


def _filing(session, n, key, form="6-K", title="", day=TODAY):
    filing = SecFiling(
        accession=f"0000000000-26-{n:06}", company_key=key, cik=1, form=form, filed_on=day,
        title=title, body="", cut=False, topics=[],
    )
    session.add(filing)
    session.flush()
    return filing


def _trade(session, filing, person, code="P", days=1, planned=False, derivative=False):
    session.add(InsiderTrade(
        accession=filing.accession, person=person, role="", security="Common",
        trade_date=TODAY - timedelta(days=days), code=code, acquired=code == "P", shares=1,
        price=1, owned_after=1, derivative=derivative, planned=planned,
    ))


def _names(found):
    return [x["key"] for x in found]


def test_ranks_by_visible_points(world, session, user):
    found = ideas.search(session, user, TODAY)
    assert [(x["key"], x["points"]) for x in found.ideas] == [("obra", 6), ("plan", 5),
                                                             ("cobriza", 1)]
    for idea in (*found.ideas, *found.apart):
        assert idea["points"] == sum(r["points"] for r in idea["reasons"])
        assert all(r["source"] for r in idea["reasons"]) and idea["missing"]
        assert any(r["breaks"] for r in idea["reasons"])
    assert "49,5 %" in str(found.ideas[2])
    # Con viento a favor pero sin motivo propio no es una idea; aun así se guardan sus puntos.
    assert found.scores["mina"] == 3
    # Sin precio de su metal va aparte, no mejor ni peor colocada.
    assert _names(found.apart) == ["uranio"] and found.coverage["priced"] == 4


def test_missing_data_is_said_and_scores_nothing(world, session, user):
    before = ideas.search(session, user, TODAY)
    assert "todavía no se ha descargado" in str(before.ideas[0]["missing"])
    session.add_all([SecDay(day=TODAY), SecCompany(cik=1, company_key="obra")])
    session.commit()
    after = ideas.search(session, user, TODAY)
    assert after.scores == before.scores and after.coverage["sec"] == 1
    assert "Notas de prensa" not in str(after.ideas[0]["missing"])
    assert "no publica en la SEC" in str(after.ideas[1]["missing"])


def test_old_market_data_is_not_used(world, session, user):
    world[0] = _indicator("oro", ta.UP, stale=True)
    found = ideas.search(session, user, TODAY)
    assert _names(found.ideas) == ["cobriza"] and "obra" in _names(found.apart)


def test_falling_metal_leaves_nothing(world, session, user):
    world[:] = [_indicator("oro", ta.DOWN), _indicator("cad", ta.UP)]
    found = ideas.search(session, user, TODAY)
    assert found.ideas == [] and found.scores["obra"] == 0


def test_unknown_stage_is_not_taken_as_no_production(world, session, user, monkeypatch):
    doubt = _company("duda", _project("alfa", "Desarrollo"), _project("otra", "Sin dato"))
    monkeypatch.setattr(companies, "catalog", lambda: {"duda": doubt})
    found = ideas.search(session, user, TODAY)
    assert found.scores == {"duda": 4} and "no hay fase de Otra" in str(found.ideas[0]["missing"])


def test_insiders(world, session, user):
    form = _filing(session, 1, "mina", "4")
    _trade(session, form, "A")
    for skipped in ({"planned": True}, {"derivative": True}, {"days": 91}, {"code": "S"}):
        _trade(session, form, "B", **skipped)
    session.commit()
    found = ideas.search(session, user, TODAY, metal="Oro")
    assert found.scores["mina"] == 4 and "Un insider" in str(found.ideas)
    assert "ha vendido 1 insider " in str(found.ideas)
    _trade(session, form, "C")
    session.commit()
    assert ideas.search(session, user, TODAY).scores["mina"] == 5


@pytest.mark.parametrize("title, points", [
    ("Mina Pours First Gold at Gamma", 1),
    ("Mina Announces C$50 Million Bought Deal", -1),
    ("Mina Delays First Gold at Gamma", -1),
    ("Mina Announces Annual Meeting Results", 0),
])
def test_headlines(world, session, user, title, points):
    _filing(session, 1, "mina", title=title)
    _filing(session, 2, "mina", title=title)  # dos notas del mismo tipo cuentan una vez
    _filing(session, 3, "plan", title=title, day=TODAY - timedelta(days=60))
    session.commit()
    found = ideas.search(session, user, TODAY, metal="Oro")
    assert (found.scores["mina"], found.scores["plan"]) == (3 + points, 5)
    assert ("mina" in _names(found.ideas)) == (points > 0)


def test_limits_filters_and_repeats(world, session, user, monkeypatch):
    many = [_company(f"c{n}", _project("alfa", "Construcción")) for n in range(7)]
    monkeypatch.setattr(companies, "catalog", lambda: {c.key: c for c in (*many, *CATALOG)})
    found = ideas.search(session, user, TODAY)
    assert _names(found.ideas) == ["c0", "c1", "cobriza"]  # dos de oro
    assert ideas.search(session, user, TODAY).id == found.id
    assert ideas.search(session, user, TODAY + timedelta(days=1)).id != found.id
    gold = ideas.search(session, user, TODAY, metal="Oro", skip={"c0"})
    assert _names(gold.ideas) == ["c1", "c2", "c3", "c4", "c5"]
    assert gold.coverage["tied"] == 2 and gold.coverage["skipped"] == 1
    assert _names(ideas.search(session, user, TODAY, where="AU").ideas) == ["plan"]


def _accounts(session, **values):
    session.execute(SecAccounts.__table__.delete())
    session.add(SecAccounts(**({
        "cik": 1, "company_key": "obra", "checked_on": TODAY, "currency": "CAD", "cash": 90_000_000,
        "cash_on": TODAY - timedelta(days=60), "accession": "0000000000-26-000009",
        "pace": -30_000_000, "invested": True, "shares": 100_000_000, "shares_on": TODAY,
        "shares_before": 95_000_000, "shares_before_on": TODAY - timedelta(days=365),
    } | values)))
    session.commit()


@pytest.mark.parametrize("values, points, text", [
    ({}, 1, "le daba para unos 36 meses"),
    ({"pace": -120_000_000}, -1, "unos 9 meses"),
    ({"pace": -60_000_000}, 0, "unos 18 meses"),
    ({"pace": 5_000_000}, 1, "daba más dinero"),
    ({"pace": 5_000_000, "invested": False}, 0, "sin contar la inversión"),
    ({"pace": None}, 0, "90 millones de CAD"),
    ({"cash_on": TODAY - timedelta(days=300)}, 0, "no puntúa"),
    ({"pace": -120_000_000, "investments": 60_000_000}, 0, "unos 15 meses"),
    ({"shares_before": 80_000_000}, 0, "crecido un 25 %"),
    ({"shares_before": 10_000_000}, 1, "desdoblamiento"),
])
def test_cash_and_shares(world, session, user, values, points, text):
    before = ideas.search(session, user, TODAY)
    assert "faltan las cuentas" in str(before.ideas[0]["missing"])
    _accounts(session, **values)
    found = ideas.search(session, user, TODAY)
    assert found.scores["obra"] == before.scores["obra"] + points
    assert text in str(found.ideas[0]) and found.coverage["accounts"] == 1
    assert "la SEC no tiene cuentas" in str(found.ideas[1]["missing"])


def _fact(val, end, start=None, filed="2026-11-10"):
    out = {"val": val, "end": end, "accn": "0000000000-26-000001", "filed": filed}
    return out | ({"start": start} if start else {})


def test_reading_accounts():
    def tag(unit, *facts):
        return {"units": {unit: list(facts)}}

    data = {"facts": {
        "ifrs-full": {
            "CashAndCashEquivalents": tag("CAD", _fact(50, "2025-12-31"), _fact(40, "2026-09-30"),
                                          _fact(41, "2026-09-30", filed="2026-12-01")),
            "Cash": tag("CAD", _fact(3, "2026-09-30")),
            "CurrentInvestments": tag("CAD", _fact(5, "2026-09-30"), _fact(9, "2025-12-31")),
            "PurchaseOfExplorationAndEvaluationAssets": tag(
                "CAD", _fact(4, "2026-09-30", "2026-01-01")),
            "CashFlowsFromUsedInOperatingActivities": tag(
                "CAD", _fact(-9, "2026-09-30", "2026-07-01"), _fact(-20, "2026-09-30", "2026-01-01")
            ),
            "PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities": tag(
                "CAD", _fact(6, "2026-09-30", "2026-01-01")),
        },
        "dei": {"EntityCommonStockSharesOutstanding": tag(
            "shares", _fact(80, "2025-10-31"), _fact(100, "2026-10-31"), _fact(1, "2033-10-31"))},
    }}
    got = accounts.read(data)
    assert (got["cash"], got["currency"], got["cash_on"]) == (41, "CAD", date(2026, 9, 30))
    assert got["investments"] == 5
    assert got["pace"] == -40 and got["invested"]  # nueve meses pasados a un año
    assert (got["shares"], got["shares_before"]) == (100, 80)
    assert accounts.read({"facts": {}}) == {}


def test_saved_analysis_is_shown_without_points(world, session, user, monkeypatch):
    other = User(email="b@example.com", password_hash="x")
    session.add(other)
    session.flush()
    for owner in (user, other):
        session.add(Analysis(
            user_id=owner.id, company="Obra", company_key="obra", share_price=2, currency="CAD",
            fx=1, status="done", provider="", model="", steps={},
        ))
    session.commit()
    mine = session.scalars(select(Analysis).where(Analysis.user_id == user.id)).one()
    base = type("Base", (), {"per_share": Decimal("3")})()
    monkeypatch.setattr(studies, "summary", lambda a: studies.Summary(
        [], [], [], [], base=base, gap=Decimal("0.5")))
    found = ideas.search(session, user, TODAY)
    assert found.scores["obra"] == 6 and "3,00 CAD por acción" in str(found.ideas[0])
    assert f"/analisis/{mine.id}" in str(found.ideas[0]) and found.coverage["studied"] == 1


def test_series_and_metals_exist():
    assert set(ideas.METAL_SERIES) <= set(companies.METALS)
    assert {*ideas.METAL_SERIES.values(), *ideas.COUNTRY_SERIES.values()} <= set(market.SERIES)


def test_page(world, client, session):  # noqa: F811
    _login(client)
    _filing(session, 1, "obra", title="Obra <b>First Gold</b>")
    session.commit()
    page = client.post("/ideas", data={}).text
    assert "2 ideas con motivos suficientes" in page and "&lt;b&gt;First Gold" in page
    assert "/analisis?clave=obra" in page and "SEDAR+" in page and "Aparte" in page
    assert "https://ceo.ca/obra" in page and "https://ceo.ca/plan" not in page  # australiana
    assert "https://x.com/search?q=%24OBRA&amp;f=live" in page
    # Lo que ya se sigue no vuelve a salir, salvo que se pida.
    client.post("/seguimiento", data={"clave": "obra"})
    assert session.scalars(select(Watch.company_key)).one() == "obra"
    assert "Ya la tienes o la sigues" in client.get("/ideas").text
    client.post("/ideas", data={})
    assert "Ya la tienes" in client.post("/ideas", data={"incluir": "1"}).text
    saved = session.scalars(select(IdeaSearch).order_by(IdeaSearch.id)).all()
    assert ["obra" in _names(s.ideas) for s in saved] == [True, False, True]
    assert client.post("/ideas", data={"metal": "Kriptonita"}).status_code == 400
    assert client.post("/ideas", data={"mercado": "XX"}).status_code == 400
    client.post(f"/ideas/{saved[0].id}/borrar")
    assert client.get(f"/ideas/{saved[0].id}").status_code == 404


def test_search_opens_no_connection(world, session, user, monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("conexión externa")

    monkeypatch.setattr("socket.create_connection", refuse)
    monkeypatch.setattr("httpx.Client.send", refuse)
    assert ideas.search(session, user, date(2026, 12, 24)).ideas


def test_oil_companies_are_left_out(session, user, monkeypatch):
    oil = companies.Project("a", "Pozo", ("Petróleo",), "Canadá", "Producción", None, "", TODAY)
    firm = companies.Company("petrolera", "Petrolera Ficticia", (("CA", "PF"),), (), (oil,))
    monkeypatch.setattr(companies, "catalog", lambda: {c.key: c for c in (*CATALOG, firm)})
    assert "petrolera" not in ideas.search(session, user, TODAY).scores
