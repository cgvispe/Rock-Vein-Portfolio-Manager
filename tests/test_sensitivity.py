"""Estudios económicos publicados y valor según las reservas y el AISC. Todo es inventado."""

from copy import deepcopy
from dataclasses import replace
from decimal import Decimal

import pytest

from cartera import agents, outlook, report_company, sensitivity, valuation

from .test_agents import ANSWERS, SCENARIO, connected, provider, wait  # noqa: F401
from .test_outlook import IDEA, PRICES, SAID, _analysis, _run
from .test_venture import NO_IDEA, NO_MINE, _resource
from .test_web import client  # noqa: F401

BODY = """Results of the preliminary economic assessment of Veta Alta, June 2025.
After-tax NPV 5% of US$1,234.5 million and IRR of 31%. AISC of US$1,150 per ounce.
At a gold price of US$3,000 the after-tax NPV is US$1,900 million."""


def _fact(key, value, unit, quote, detail=""):
    return {"concepto": key, "valor": value, "unidad": unit, "detalle": detail, "cita": quote}


STUDY = {
    "tipo": "preliminar", "proyecto": "Veta Alta", "mes": "2025-06", "fuente": 1,
    "cita": "preliminary economic assessment of Veta Alta, June 2025",
    "datos": [
        _fact("aisc", "1,150", "USD por onza", "AISC of US$1,150 per ounce"),
        _fact("van_despues", "1,234.5", "millones de USD", "NPV 5% of US$1,234.5 million"),
        _fact("tir_despues", "31", "%", "IRR of 31%"),
        _fact("vida", "12", "años", "a mine life of 12 years"),  # cita inventada
        _fact("precio", "2,000", "USD por onza", "AISC of US$1,150 per ounce"),  # no está en ella
        _fact("sensibilidad", "1,900", "millones de USD", "after-tax NPV is US$1,900 million",
              "Oro a 3.000 USD"),
    ],
}
MINE = {
    "aplica": "sí", "metal": "oro", "convertible": 50.0, "recuperacion": 90.0, "vida": 5,
    "aisc": 1500.0, "inversion": 200.0, "espera": 4.0, "obra": 2, "impuesto": 30.0,
    "descuento": 8.0, "probabilidad": 10.0,
    "motivos": [{"supuesto": "AISC", "motivo": "Es criterio.", "cifras": []}],
}


def _study(**changes):
    return outlook.check({**deepcopy(SAID), "pasos": [], "accionistas": [], "defensas": [],
                          "directivos": [], "criterios": [],
                          "estudios": [{**deepcopy(STUDY), **changes}]}, [BODY], set())


def _mine(**changes):
    a = _analysis(mina={**MINE, **changes})
    return agents.sensitivities(a)


def _inputs(**changes):
    return valuation.read({**SCENARIO, **changes, "share_price": 5, "fx": Decimal("1.4")})


# --- Lo que publican los estudios ---


def test_only_quoted_study_figures_stay():
    c = _study()
    assert [d["concepto"] for d in c["estudios"][0]["datos"]] == [
        "aisc", "van_despues", "tir_despues", "sensibilidad"]
    assert c["descartados"] == 2 and c["estudios"][0]["mes"] == "2025-06"
    assert _study(cita="a feasibility study was completed")["estudios"] == []


def test_the_study_is_summarised_in_both_languages():
    a = _analysis(company=_study())
    es, en = (report_company.company(a, x) for x in ("es", "en"))
    one = es.studies[0]
    assert one.title == "Estudio económico preliminar (PEA), junio de 2025"
    assert one.facts[0][1] == "1.234,5 millones de USD" and one.facts[-1][1] == "1.150 USD por onza"
    assert en.studies[0].facts[0][1].startswith("1,234.5 ") and en.studies[0].facts[1][1] == "31%"
    assert one.cases == [("Oro a 3.000 USD", "1.900 millones de USD")]
    assert "vida de la mina" in one.silent and "inversión" in one.silent
    # El geólogo dijo que no había estudio: se avisa.
    assert "como si no tuviera" in es.study_notes[1]


def test_without_a_study_it_says_so():
    a = _analysis()
    assert report_company.company(a, "es").studies == []
    old = {k: v for k, v in a.steps["compania"].items() if k != "estudios"}
    a.steps = {**a.steps, "compania": old}
    assert report_company.company(a, "es").studies is None  # entonces no se buscaba


# --- Mina con estudio ---


def test_the_middle_cell_is_the_base_case():
    x = _inputs()
    t = sensitivity.of_mine(x, "cobre")
    assert t.base == valuation.value(x).per_share and t.risked is None
    for row in t.rows:
        assert row == sorted(row, reverse=True)  # más coste, menos valor


def test_aisc_by_hand():
    x = _inputs(production=[10.0, 30.0], cost=[2.0, 1.0], sustaining=[4.0], corporate=2.0,
                price=4.0, royalty=5.0)
    # (20 + 30 + 8 + 4) / 40 = 1,55, y 0,20 de regalías.
    assert sensitivity.aisc(x) == Decimal("1.75")


def test_reserves_change_the_years_not_the_plant():
    x = _inputs(production=[10.0, 30.0, 20.0], cost=[2.0, 1.0, 1.5], sustaining=[4.0])
    less, more = (sensitivity.resized(x, Decimal(s)) for s in ("0.5", "1.5"))
    assert less.production == (10, 20) and more.production == (10, 30, 20, 20, 10)
    assert float(less.sustaining[1]) == pytest.approx(4 * 2 / 3)
    assert float(more.cost[-1]) == pytest.approx(80 / 60)
    assert less.capex == more.capex == x.capex
    assert sensitivity.resized(x, Decimal(1)) == x


# --- Mina supuesta ---


def test_the_assumed_mine_by_hand():
    t = _mine()
    held = agents.guess(_analysis()).cases[1].metal
    assert t.kind == "supuesto" and t.held == held and t.sizes[2] == held / 2
    yearly = float(held) / 2 * 0.9 / 5
    # 4.000 USD menos 1.500; la obra se deduce en cinco años, cada vez con menos valor real.
    value, discount = 0.0, 1.08
    for i in range(5):
        margin = yearly * 2500
        writeoff = 200 / 5 / 1.02 ** (6 + i + 0.5 - 5)
        value += (margin - max(margin - writeoff, 0) * 0.3) / discount ** (6 + i + 0.5)
    value -= sum(100 / discount ** (4 + i + 0.5) for i in range(2))
    rest = 8 + 3 - 10  # caja neta y lo firmado, menos el gasto hasta el primer recurso
    assert float(t.base) == pytest.approx((value + rest) / 100 * 2, rel=1e-6)
    assert float(t.risked) == pytest.approx((value * 0.1 + rest) / 100 * 2, rel=1e-6)
    assert t.after < t.base


def test_a_bigger_plant_does_not_cost_in_proportion():
    # Sin margen, lo único que cambia entre filas es la obra.
    t = _mine(aisc=4000.0, impuesto=0.0)
    cost = [float(t.rows[i][2]) - 0.02 for i in (2, 4)]  # sin el millón que queda en caja
    assert cost[1] / cost[0] == pytest.approx(1.5 ** 0.6)


def test_published_resources_are_the_starting_point():
    row = {**_resource(), "comprobado": True}
    a = _analysis(idea=NO_IDEA, resources=[row], mina=MINE)
    t = agents.sensitivities(a)
    assert float(t.held) == pytest.approx(0.0482262, rel=1e-4)
    assert "mina_supuesta" in agents.results(a)


@pytest.mark.parametrize("changes", [
    {"mina": NO_MINE}, {"mina": {**MINE, "metal": "plata"}}, {"mina": MINE, "prices": {}},
    {"mina": MINE, "idea": NO_IDEA}, {},
])
def test_without_a_basis_there_is_no_table(changes):
    a = _analysis(**changes)
    assert agents.sensitivities(a) is None and "mina_supuesta" not in agents.results(a)
    assert report_company.sense(a, "es") is None


def test_impossible_mines_are_sent_back():
    assert not sensitivity.problem(MINE) and not sensitivity.problem(NO_MINE)
    for bad in ({"aisc": 0.0}, {"vida": 0}, {"convertible": 120.0}, {"espera": -1.0},
                {"inversion": float("nan")}, {"descuento": 80.0}):
        assert sensitivity.problem({**MINE, **bad})


# --- Pantalla ---


def test_both_languages_say_the_same():
    for texts in (report_company.STUDY, report_company.SENSE):
        assert texts["es"].keys() == texts["en"].keys()
    a = _analysis(mina=MINE)
    es, en = (report_company.sense(a, x) for x in ("es", "en"))
    assert len(es.notes) == len(en.notes) == 4 and len(es.assumed) == len(en.assumed) == 10
    assert es.corner == "Reservas, millones de onzas" and en.column == "AISC, USD per ounce"
    assert "10 %" in es.risked and not any(tone for _, row in es.rows for _, tone in row)
    assert es.costs == ["1.200", "1.350", "1.500", "1.650", "1.800"]


def test_the_table_is_on_screen_and_on_paper(
    client, session, provider, connected, wait, monkeypatch,  # noqa: F811
):
    monkeypatch.setattr(agents, "_prices", lambda session: PRICES)
    a = _run(client, session, provider, IDEA, MINE)
    assert a.status == agents.DONE, a.error
    for path in (f"/analisis/{a.id}", f"/analisis/{a.id}/informe"):
        page = client.get(path).text
        for text in ('id="sensibilidad"', "No es una valoración", "Reservas, millones de onzas",
                     'id="estudios"', "Ninguno de los documentos leídos trae"):
            assert text in page, text


def test_a_valued_mine_has_its_table():
    a = _analysis()
    a.steps = {"valoracion": deepcopy(ANSWERS["valoracion"])}
    s = report_company.sense(a, "es")
    assert s.kind == "estudio" and s.corner == "Metal que vende, millones de libras"
    assert "acciones que haga falta emitir" in s.notes[1]
    x = replace(valuation.read(agents.scenario_inputs(a, "base")), wait=Decimal(0))
    assert sensitivity.of_mine(x, "otro").metal == ""
    a.steps = {**a.steps, "negocio": agents.OIL}
    assert report_company.sense(a, "es") is None
