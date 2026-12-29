"""Lo que pone a prueba una valoración. Todas las cifras son inventadas."""

from datetime import date
from decimal import Decimal

import pytest

from cartera import agents, contrast, report, valuation
from cartera.market import Spot
from cartera.models import MarketPoint

from .test_agents import CONTRASTS, SCENARIO
from .test_gather import NO_PLAN, OIL_SCENARIO
from .test_valuation import OIL, SIMPLE
from .test_web import _login, client  # noqa: F401

WHY = {"motivo": "Por esto.", "cifras": ["C1"]}


def _spot(price, name="Cobre"):
    return Spot(name, Decimal(price), "USD por libra", date(2026, 11, 1), "Banco Mundial")


def _all(values, **changes):
    return dict.fromkeys(agents.SCENARIOS, valuation.read({**values, **changes}))


def test_a_mine_at_todays_price_and_against_its_study():
    answer = {
        "metal": "cobre", "aparte": [
            {"nombre": "Otra mina", "valor": 100, "probabilidad": 25, **WHY},
            {"nombre": "Sin cifra", "valor": 0, "probabilidad": 50, **WHY},
        ],
        "publicado": {"valor": 200, "impuestos": "después", "descuento": 0, "precio": 12, **WHY},
    }
    c = contrast.build(answer, _all(SIMPLE), {"cobre": _spot("12")})
    # Dos dólares más por cada una de las 30 unidades son 60, entre 10 acciones y a 2.
    assert c.market and c.market.per_share == 16 + 12
    assert c.published and (c.published.ours, c.published.same) == (80, 140)
    assert c.published.gap == Decimal("-0.3") and c.published.far
    assert [(a.name, a.per_share) for a in c.asides] == [("Otra mina", 5)]
    assert c.multiple is None and c.plan is None and not c.years  # aún no produce
    # Sin el metal, el de la portada; y si el precio es de otro orden, no se dice nada.
    assert contrast.build({}, _all(SIMPLE), {"cobre": _spot("12")}, "cobre").market
    assert not contrast.build(answer, _all(SIMPLE), {"cobre": _spot("4000")}).market


def test_gold_at_its_usual_rate():
    x = _all(SIMPLE, discount="8")
    c = contrast.build({"metal": "oro"}, x)
    assert c.low_rate and c.low_rate.per_share > valuation.value(x["base"]).per_share
    assert "por_accion_con_la_rentabilidad_habitual_del_oro" in contrast.summary(c)
    assert not contrast.build({"metal": "cobre"}, x).low_rate
    assert not contrast.build({"metal": "oro"}, _all(SIMPLE, discount="5")).low_rate
    for language in ("es", "en"):
        written = report.lines(c, report.texts(language), language)
        assert len(written) == 2 and not any("{" in x.name + x.text for x in written)


def test_an_oil_company_in_euros():
    x = _all(OIL, gas_price="12;9", gas="100", oil_price="70")
    c = contrast.build(
        {"multiplo": {"valor": 3, **WHY}, "plan": {
            "rate": [2, 4], "drilling": [8], "cost": [10], "probabilidad": 50, "multiplo": 3, **WHY,
        }}, x, {"gas_ue": _spot("28.3", "Gas en Europa")}, usd_per_eur=Decimal("1.2"),
    )
    assert [(y.label, y.gas, round(y.gas_eur)) for y in c.years] == [("1", 12, 34), ("2", 9, 26)]
    assert [row[0] for row in c.gas] == list(contrast.GAS_LEVELS)
    assert all(a[2][1] < b[2][1] for a, b in zip(c.gas, c.gas[1:], strict=False))
    assert c.gas_spot and round(c.gas_spot[1]) == 80
    base = valuation.value(x["base"]).per_share
    assert c.plan and c.plan.weighted == (c.plan.plan.per_share + base) / 2
    assert c.multiple and c.multiple.per_share == valuation.at_multiple(x["base"], Decimal(3))
    # Con gas barato, que no es europeo, no hay euros ni tabla.
    cheap = contrast.build({}, _all(OIL), usd_per_eur=Decimal("1.2"))
    assert cheap.years[0].gas_eur is None and not cheap.gas


@pytest.mark.parametrize("changes, message", [
    ({"plan": {**NO_PLAN, "rate": [2.0], "drilling": [1.0], "cost": [1.0]}}, "múltiplo"),
    ({"plan": {**NO_PLAN, "rate": [2.0], "drilling": [1.0, 2.0], "cost": [1.0], "multiplo": 3.0}},
     "Plan de la compañía"),
    ({"aparte": [{"nombre": "Campo", "valor": 5.0, "probabilidad": 120.0, **WHY}]}, "Campo"),
])
def test_impossible_checks_go_back_to_their_author(changes, message):
    assert message in contrast.check(changes, _all(OIL))


def test_the_next_agents_see_the_checks():
    x = _all(SIMPLE)
    answer = {**CONTRASTS, "publicado": {
        "valor": 200, "impuestos": "antes", "descuento": 0, "precio": 0, **WHY}}
    seen = contrast.summary(contrast.build(answer, x))
    assert seen["valor_publicado_del_proyecto"]["diferencia"] == "-60 %"
    assert "explicar" in seen["valor_publicado_del_proyecto"]["aviso"]
    assert contrast.summary(contrast.build({}, x)) == {
        "años_de_produccion_para_recuperar_la_inversion": "1.7"}  # 100 a 60 al año
    assert set(OIL_SCENARIO) == set(agents.OilScenario.model_fields)
    assert set(SCENARIO) == set(agents.Scenario.model_fields)


@pytest.mark.parametrize("language", ["es", "en"])
def test_every_check_is_written_in_both_languages(language):
    c = contrast.build(
        {"publicado": {"valor": 10, "impuestos": "antes", "descuento": 8, "precio": 0, **WHY},
         "aparte": [{"nombre": "Campo", "valor": 5, "probabilidad": 20, **WHY}],
         "plan": {"rate": [2], "drilling": [8], "cost": [10], "probabilidad": 50, "multiplo": 3,
                  **WHY},
         "multiplo": {"valor": 3, **WHY}},
        _all(OIL),
    )
    written = report.lines(c, report.texts(language, oil=True), language)
    assert len(written) == 4 and not any("{" in x.name + x.text + x.warning for x in written)
    assert written[0].warning


def test_the_page_shows_the_checks(client, session):  # noqa: F811
    session.add(MarketPoint(series="cobre", day=date.today().replace(day=1), value=13109))
    session.commit()
    _login(client)
    page = client.get("/analisis/ejemplo").text
    assert "Lo que pone a prueba este valor" in page and "Cobre a 5,95 USD por libra" in page
    assert "Nos alejamos un 35 %" in page and "el ácido cuesta más" in page
    paper = client.get("/analisis/ejemplo/informe?idioma=en").text
    assert "Copper at 5.95 USD per pound" in paper and "We are 35% away" in paper
