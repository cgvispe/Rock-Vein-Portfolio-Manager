"""Compañías sin nada que valorar: el análisis termina sin valor por acción. Todo es inventado."""

import json
from copy import deepcopy
from decimal import Decimal

import pytest

from cartera import agents, brief, prospects, report, studies, supposition, venture
from cartera.models import Analysis

from .test_agents import (  # noqa: F401
    ANSWERS,
    FRONT,
    GEOLOGY,
    REPORT,
    _create,
    connected,
    provider,
    wait,
)
from .test_gather import PRODUCES
from .test_prospects import VIEW, _checked, _explored, _team
from .test_studies import _news
from .test_web import client  # noqa: F401

IDLE = {"estado": "sin producción", "detalle": "Solo tiene prospecciones.", "cifras": ["P1", "P99"]}


def _sum(value, **changes):
    return {"valor": value, "detalle": "Consta.", "cifras": ["C1"], **changes}


FUNDING = {
    "caja": _sum(10.0), "deuda": _sum(2.0), "gasto_anual": _sum(4.0),
    "compromisos": [_sum(20.0, nombre="Pozo Alfa")],
    "ingresos": [_sum(3.0, nombre="Venta firmada", seguro="sí"),
                 _sum(12.0, nombre="Un socio paga el pozo", seguro="no", cifras=["C99"])],
    "acciones": 100.0,
}


def _funds(**changes):
    return venture.study(
        {**deepcopy(FUNDING), **changes}, prospects.study(_checked()), Decimal("0.5"), Decimal(2))


# --- Cuentas ---


def test_what_it_has_and_what_it_lacks():
    f = _funds()
    # Dos años: 8 de gastos y 20 del pozo, menos 10 de caja y 3 firmados.
    assert f.lacks(False) == 15 and f.lacks(True) == 3 and f.months == 30 and f.net == 8
    # A 0,25 USD por acción, 15 millones más comisiones son unos 63 millones de acciones.
    new = Decimal(15) / Decimal("0.95") / Decimal("0.25")
    assert f.dilution(f.lacks(False)) == new / (100 + new)
    # En bolsa vale 25: paga 17 por las prospecciones, que ponderadas son 40 Bcf para la compañía.
    assert f.market == 25 and f.paid == 17
    assert float(f.per_barrel) == pytest.approx(17 / (40 / 6))


def test_enough_money_needs_no_shares():
    f = _funds(caja=_sum(60.0))
    assert f.lacks(False) == 0 and f.dilution(f.lacks(False)) == 0
    assert f.paid < 0 and f.per_barrel is None
    assert _funds(gasto_anual=_sum(0.0)).months is None


def test_barrels_are_not_shared_out_when_a_share_is_unknown():
    table = _checked()
    table["datos"] = [x for x in table["datos"] if x["dato"] != "participacion"]
    assert venture.weighted(prospects.study(table)) is None
    assert venture.weighted([]) is None


@pytest.mark.parametrize("changes", [
    {"acciones": 0.0}, {"caja": _sum(-1.0)}, {"deuda": _sum(float("nan"))},
])
def test_impossible_amounts_are_sent_back(changes):
    assert venture.problem({**FUNDING, **changes}) and _funds(**changes) is None


# --- Recorrido ---


def _answers(funding=FUNDING):
    answers = _team(geologia={**REPORT, "prospecciones": [VIEW], "produccion": IDLE})
    answers[5] = json.dumps(funding)
    return answers


def test_the_analysis_ends_without_a_value(
    client, session, provider, connected, wait,  # noqa: F811
):
    provider.brief = json.dumps(FRONT)
    a = _explored(client, session, provider, _answers())
    assert "valoracion" not in a.steps and agents.is_venture(a.steps)
    assert a.steps["resultado"]["caja"]["falta_para_dos_años_con_lo_seguro"] == "15.0"
    assert a.steps["caja"]["ingresos"][1]["cifras"] == []
    assert a.steps["geologia"]["produccion"]["cifras"] == ["P1"]
    assert {x["en_valor"] for x in a.steps["portada"]["proyectos"]} == {"no"}
    sent = [c["body"]["input"] for c in provider.sent]
    assert len(sent) == 8 and "Eres quien mira la caja" in sent[5]
    assert "lo_que_paga_el_mercado" in sent[6] and "lo_que_paga_el_mercado" in sent[7]
    assert "la probabilidad de las prospecciones" in sent[6]
    assert "no hay valor por acción" in str(provider.briefs[0]["body"])
    page = client.get(f"/analisis/{a.id}").text
    assert 'id="dinero"' in page and 'id="prospecciones"' in page and 'id="cuentas"' not in page
    assert "Todavía no hay valor por acción" in page and "15,0 M USD" in page
    assert "Pozo Alfa" in page and "¿Cuánto le dura la caja?" in page
    paper = client.get(f"/analisis/{a.id}/informe").text
    assert "paper whole" in client.get(f"/analisis/{a.id}/informe?tipo=completo").text
    assert "El dinero que tiene y el que le falta" in paper
    assert client.get("/analisis").status_code == 200
    assert not studies.stale(a) and not brief.stale(a)


def test_wrong_amounts_are_asked_again(
    client, session, provider, connected, wait,  # noqa: F811
):
    answers = _answers()
    answers.insert(5, json.dumps({**FUNDING, "acciones": 0.0}))
    a = _explored(client, session, provider, answers)
    assert "deben ser más de cero" in provider.sent[6]["body"]["input"]
    assert a.steps["caja"]["acciones"] == 100


def test_once_it_produces_it_is_valued(
    client, session, provider, connected, wait,  # noqa: F811
):
    a = _explored(client, session, provider, _answers())
    news = {**_news(), "cifras": [], "afecta": ["geologia"]}
    provider.sent.clear()
    provider.answers = [json.dumps(news), json.dumps({
        **REPORT, "prospecciones": [], "produccion": PRODUCES}), _team()[5],
        json.dumps(ANSWERS["contrario"]), json.dumps(ANSWERS["auditor"])]
    client.post(f"/analisis/{a.id}/actualizar", data={
        "precio": "6", "titulo1": "Novedad", "texto1": "Ya vende gas.", "fecha1": "2026-12-20"})
    b = session.query(Analysis).order_by(Analysis.id.desc()).first()
    client.post(f"/analisis/{b.id}/enviar")
    session.expire_all()
    assert b.status == agents.DONE, b.error
    assert "caja" not in b.steps and "valoracion" in b.steps
    assert "Se actualiza un análisis anterior" in provider.sent[2]["body"]["input"]
    page = client.get(f"/analisis/{b.id}")
    assert page.status_code == 200 and 'id="cambios"' in page.text


def test_doubts_do_not_skip_the_valuation():
    def idle(state, **steps):
        return agents.is_venture({
            "negocio": agents.OIL, "geologia": {"produccion": {"estado": state}}, **steps})

    assert idle("sin producción")
    assert not any(idle(x) for x in ("no consta", "produce", "en desarrollo"))
    assert not idle("sin producción", negocio="") and not agents.is_venture({})


# --- Informe ---


def _analysis():
    return Analysis(
        steps={"negocio": agents.OIL, "prospectos": _checked(), "caja": deepcopy(FUNDING),
               "geologia": {"prospecciones": [], "produccion": IDLE}},
        share_price=Decimal("0.5"), fx=Decimal(2), language="es")


def test_both_languages_say_the_same():
    spanish, english = (report.FUNDS[k] for k in ("es", "en"))
    assert spanish.keys() == english.keys()
    a = _analysis()
    es, en = report.money(a, "es"), report.money(a, "en")
    assert [len(es.facts), len(es.notices)] == [len(en.facts), len(en.notices)]
    assert es.facts[2][1:] == ("15,0 M USD", "Si llega también lo que no es seguro: 3,0 M USD")
    assert "12,0 M USD dependen" in es.notices[1] and "12.0 M USD depend" in en.notices[1]
    assert report.money(Analysis(steps={}), "es") is None
    a.steps = {**a.steps, "portada": {}}
    assert {"caja", "produccion"} <= brief._to_translate(a).keys()


def test_the_schema_is_strict():
    shape = agents.schema(agents.Funding)
    assert "$ref" not in json.dumps(shape) and set(shape["required"]) == set(shape["properties"])


# --- Minera que solo explora ---


QUOTE = "Indicated 1,250,000 tonnes grading 2.40 g/t Au"
FOUND = {"C1": {"valor": "1,250,000", "cita": QUOTE}}
NO_IDEA = {
    "aplica": "no", "metal": "oro", "medida": "g/t", "participacion": 0.0, "motivos": [],
    **{name: dict.fromkeys(agents.Guess.model_fields, 0.0) for name in supposition.CASES},
}
NO_MINE = {**dict.fromkeys(agents.Mine.model_fields, 0), "aplica": "no", "metal": "oro",
           "motivos": []}
STAGE = {"estado": "sin estudio", "detalle": "Solo tiene sondeos y recursos.", "cifras": ["C1"]}


def _resource(**changes):
    return {"nombre": "Zona Alta", "metal": "oro", "clase": "medidos e indicados",
            "toneladas": 1.25, "ley": 2.4, "medida": "g/t", "participacion": 50.0,
            "detalle": "Vigente.", "cifras": ["C1"], **changes}


def _explorer(*rows):
    answer = venture.check({**deepcopy(FUNDING), "recursos": list(rows)}, FOUND)
    return answer, venture.study(answer, [], Decimal("0.5"), Decimal(2))


def test_what_is_paid_per_ounce_in_the_ground():
    answer, f = _explorer(_resource(), _resource(clase="inferidos"))
    assert [x["comprobado"] for x in answer["recursos"]] == [True, True] and f.left == 0
    # 1,25 Mt a 2,4 g/t son 96.452 onzas, y la mitad es de la compañía, en dos filas.
    assert float(f.ground["oro"].total) == pytest.approx(0.096452, rel=1e-4)
    assert f.ground["oro"].share == Decimal("0.5")
    metal, each = f.per_unit
    assert metal == "oro" and float(each) == pytest.approx(17 / 0.096452, rel=1e-4)


def test_base_metals_are_counted_in_pounds():
    pounds = venture.contained(_resource(
        metal="cobre", toneladas=10.0, ley=0.5, medida="%", participacion=100.0))
    assert float(pounds) == pytest.approx(110.231)


@pytest.mark.parametrize("wrong", [
    {"toneladas": 12.6}, {"ley": 24.1}, {"cifras": ["C7"]}, {"metal": "otro"},
])
def test_resources_that_do_not_match_are_not_counted(wrong):
    _, f = _explorer(_resource(), _resource(**wrong))
    assert f.left == 1 and f.per_unit is None
    assert venture.summary(f)["recursos_sin_contar"] == 1


def test_the_price_is_not_split_among_metals():
    _, f = _explorer(_resource(), _resource(metal="plata"))
    assert len(f.ground) == 2 and f.per_unit is None


def test_impossible_resources_are_sent_back():
    for bad in ({"participacion": 120.0}, {"ley": 0.0}, {"ley": 140.0, "medida": "%"}):
        assert "recursos" in venture.problem({**FUNDING, "recursos": [_resource(**bad)]})
    assert not venture.problem({**FUNDING, "recursos": [_resource()]})


def test_an_explorer_ends_without_a_value(
    client, session, provider, connected, wait,  # noqa: F811
):
    provider.brief = json.dumps(FRONT)
    # En los documentos de prueba, 120 es la única cifra: sirve de toneladas y de ley.
    row = _resource(toneladas=120.0, ley=1.2)
    provider.answers = [json.dumps(x) for x in (
        ANSWERS["datos"], {**GEOLOGY, "produccion": STAGE}, REPORT, REPORT,
        {**FUNDING, "recursos": [row], "estimacion": NO_IDEA, "mina": NO_MINE},
        ANSWERS["contrario"], ANSWERS["auditor"])]
    a, _ = _create(client, session)
    client.post(f"/analisis/{a.id}/enviar")
    session.expire_all()
    assert a.status == agents.DONE, a.error
    assert "valoracion" not in a.steps and a.steps["caja"]["recursos"][0]["comprobado"]
    sent = [c["body"]["input"] for c in provider.sent]
    assert "minera que solo explora" in sent[4] and "La compañía solo explora" in sent[5]
    assert "metal_en_el_suelo" in sent[5] and "metal_en_el_suelo" in sent[6]
    front = str(provider.briefs[0]["body"])
    assert "no tiene mina ni estudio económico" in front and brief.CASH_LEFT in front
    page = client.get(f"/analisis/{a.id}").text
    assert 'id="dinero"' in page and 'id="cuentas"' not in page
    assert "Recursos en el suelo" in page and "Por onza en el suelo" in page
    assert "prospecciones" not in page.split('id="dinero"')[1].split("</section>")[0]
    assert "No tiene mina ni estudio económico" in page
    paper = client.get(f"/analisis/{a.id}/informe").text
    assert "paper whole" in client.get(f"/analisis/{a.id}/informe?tipo=completo").text
    assert "Recursos en el suelo" in paper and "Zona Alta, oro" in paper


def test_doubts_do_not_skip_the_valuation_of_a_mine():
    def idle(state):
        return agents.is_venture({"geologia": {"produccion": {"estado": state}}})

    assert idle("sin estudio")
    assert not any(idle(x) for x in ("no consta", "produce", "con estudio"))
    assert not agents.is_venture({"geologia": GEOLOGY | {"produccion": None}})
    assert [r.key for r in agents.team(False, True)][4] == "caja"


def test_explorers_read_the_same_in_both_languages():
    spanish, english = (report.EXPLORER[k] for k in ("es", "en"))
    assert spanish.keys() == english.keys()
    answer, _ = _explorer(_resource(), _resource(nombre="Zona Baja", ley=9.9))
    a = Analysis(
        steps={"caja": answer, "geologia": {"produccion": STAGE}},
        share_price=Decimal("0.5"), fx=Decimal(2), language="es")
    es, en = report.money(a, "es"), report.money(a, "en")
    assert [len(es.facts), len(es.notices)] == [len(en.facts), len(en.notices)]
    assert es.resources[0][:6] == (
        "Zona Alta, oro", "Medidos e indicados", "1,25", "2,40 g/t", "50 %",
        "0,05 millones de onzas")
    assert es.resources[1][5] == "Sin comprobar" and "Recursos sin contar: 1." in es.notices[-2]
    assert en.resources[0][0] == "Zona Alta, gold"
    empty = Analysis(steps={**a.steps, "caja": {**answer, "recursos": []}},
                     share_price=Decimal("0.5"), fx=Decimal(2))
    assert any("No hay recursos publicados" in x for x in report.money(empty, "es").notices)


def test_the_front_orders_really_change():
    for order in (brief.VENTURE_ORDER, brief.EXPLORER_ORDER):
        assert "así que no hay valor por acción" in order and "{" not in order
    assert "todas las prospecciones y licencias" in brief.VENTURE_ORDER
