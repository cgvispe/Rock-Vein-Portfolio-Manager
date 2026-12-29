"""Prospecciones de petróleo y gas: comprobaciones, cuentas y sección. Todo es inventado."""

import json
import math
from copy import deepcopy
from decimal import Decimal

import pytest

from cartera import agents, brief, gather, prospects, report, studies
from cartera.models import Analysis

from .test_agents import ANSWERS, REPORT, _create, _settings, connected, provider, wait  # noqa: F401
from .test_gather import NO_PLAN, OIL_SCENARIO, PRODUCES
from .test_studies import _news, _sources
from .test_web import client  # noqa: F401

OLD = """Exploration wells update. The Alfa prospect in Block 7 will be drilled in Q4 2026."""
DECK = """Prospective resources of the Alfa prospect, Block 7, offshore.
Alfa gross P90 100 bcf, Pmean 500 bcf, P10 900 bcf.
Alfa geological chance of success 80%, chance of development 50%.
The company holds a 20% interest in Block 7. Water depth 300 ft.
The Alfa exploration well is now planned for mid-2027.
The Beta-1 exploration well found 30 m of net pay in the Upper sand.
It flowed at 26.4 mmcf/d from the Lower sand.
Production of 20,000 boe/d from 40 wells, costs of 14 per boe and prices of 60 per bbl.
Reserves of 9 mmboe. Wells cost 2 million."""
PAPERS = [(DECK, "2026-09-01"), (OLD, "2026-03-01")]


def _prospect(name="Alfa", quote="Prospective resources of the Alfa prospect", **changes):
    return {"nombre": name, "bloque": "Block 7", "entorno": "mar", "estado": "por perforar",
            "autor": "compañía", "fuente": 1, "cita": quote, **changes}


def _figure(what, value, unit, quote, **changes):
    return {"prospecto": "Alfa", "dato": what, "valor": value, "unidad": unit, "base": "bruto",
            "fuente": 1, "cita": quote, **changes}


SIZES = "Alfa gross P90 100 bcf, Pmean 500 bcf, P10 900 bcf."
ODDS = "Alfa geological chance of success 80%, chance of development 50%."


def _result(what, value, unit, quote, **changes):
    return {"pozo": "Beta-1", "prospecto": "", "capa": "Upper", "dato": what, "valor": value,
            "unidad": unit, "clase": "registros", "horas": "", "fuente": 1, "cita": quote,
            **changes}


TABLE = {
    "prospecciones": [_prospect()],
    "datos": [
        _figure("bajo", "100", "bcf", SIZES), _figure("media", "500", "bcf", SIZES),
        _figure("alto", "900", "bcf", SIZES), _figure("exito", "80", "%", ODDS),
        _figure("desarrollo", "50", "%", ODDS),
        _figure("participacion", "20", "%", "holds a 20% interest in Block 7"),
        _figure("agua", "300", "pies", "Water depth 300 ft"),
    ],
    "resultados": [
        _result("espesor", "30", "m", "Beta-1 exploration well found 30 m of net pay"),
        _result("caudal", "26.4", "mmcf/d", "It flowed at 26.4 mmcf/d", capa="Lower",
                clase="instantáneo"),
    ],
    "plazos": [
        {"prospecto": "Alfa", "mes": "2027-06", "fuente": 1,
         "cita": "The Alfa exploration well is now planned for mid-2027"},
        {"prospecto": "Alfa", "mes": "2026-12", "fuente": 2,
         "cita": "The Alfa prospect in Block 7 will be drilled in Q4 2026"},
    ],
}


def _checked(**changes):
    return prospects.check({**deepcopy(TABLE), **changes}, PAPERS)


def _case(*figures, **changes):
    """Una prospección con las cifras que se den, sin pasar por los documentos."""
    rows = [{"id": f"P{n}", "dia": "2026-01-01", **_figure(*x[:3], ""), **(x[3] if x[3:] else {})}
            for n, x in enumerate(figures, 1)]
    head = _prospect(**changes)
    return prospects.study({**prospects.EMPTY, "prospecciones": [head], "datos": rows})[0]


def _keys(case):
    return [w.key for w in case.warnings]


# --- Comprobaciones ---


def test_only_figures_found_in_the_document_are_used():
    done = _checked()
    assert not done["bloqueados"]
    assert [x["id"] for x in prospects.rows(done)] == [f"P{n}" for n in range(1, 12)]
    assert done["plazos"][1]["dia"] == "2026-03-01"


@pytest.mark.parametrize("kind, row, reason", [
    ("datos", _figure("media", "500", "bcf", "Alfa Pmean 500 bcf"), "no aparece"),
    ("datos", _figure("media", "50", "bcf", SIZES), "esa cifra"),
    ("datos", _figure("media", "500", "%", SIZES), "unidad"),
    ("datos", _figure("exito", "80", "fracción", ODDS), "unidad"),
    ("datos", _figure("media", "500", "bcf", SIZES, prospecto="Beta-1"), "qué prospección"),
    ("datos", _figure("participacion", "20", "%", "holds a 20% interest", prospecto="Gamma"),
     "qué prospección"),
    ("datos", _figure("media", "500", "bcf", SIZES, fuente=3), "no existe"),
    ("resultados", _result("caudal", "26.4", "mmcf/d", "It flowed at 26.4 mmcf/d", horas="24"),
     "todos los datos"),
    ("resultados", _result("caudal", "26.4", "m", "It flowed at 26.4 mmcf/d"), "unidad"),
    ("plazos", {**TABLE["plazos"][0], "mes": "2028-06"}, "ese año"),
    ("prospecciones", _prospect("Gamma"), "no nombra"),
])
def test_wrong_rows_are_set_aside(kind, row, reason):
    done = _checked(**{kind: [row]})
    assert not done[kind] and reason in done["bloqueados"][0]["problema"]


def test_prospects_are_only_asked_for_when_they_have_figures():
    assert prospects.mentioned([DECK])
    assert not prospects.mentioned(["Prospective resources carry a chance of discovery."] * 5)
    assert not prospects.mentioned(["Production was 20,000 boe/d and prospects are good, up 5%."])


# --- Cuentas ---


def test_the_mean_is_not_the_central_case():
    alfa, beta = prospects.study(_checked())
    assert alfa.middle == pytest.approx(300) and alfa.size == 500
    assert alfa.joint == pytest.approx(0.4) and alfa.risked == pytest.approx(200)
    assert alfa.own(alfa.risked) == pytest.approx(40)
    assert alfa.depths["agua"].value == pytest.approx(91.44)
    assert _keys(alfa) == ["mean_only", "own", "slipped"]
    assert alfa.warnings[-1].values == {"antes": "2026-12", "ahora": "2027-06", "meses": 6}
    # Un pozo sin prospección va con su nombre, y perforado ya no se pondera.
    assert beta.name == "Beta-1" and beta.drilled and beta.risked is None
    assert _keys(beta) == ["instant"]


def test_a_lognormal_range_agrees_with_its_mean():
    low, high = 100, 900
    mean = 300 * math.exp((math.log(9) / 2.5631) ** 2 / 2)
    case = _case(("bajo", str(low), "bcf"), ("central", "300", "bcf"),
                 ("media", f"{mean:.0f}", "bcf"), ("alto", str(high), "bcf"),
                 autor="independiente")
    assert _keys(case) == ["no_chance", "no_share"] and case.middle is None
    assert case.chart.low < case.chart.middle < case.chart.mean < case.chart.high < 600


def test_a_mean_far_from_its_range_is_doubted():
    case = _case(("bajo", "100", "bcf"), ("media", "700", "bcf"), ("alto", "900", "bcf"))
    told = next(w for w in case.warnings if w.key == "shape")
    assert told.values["calculada"] == pytest.approx(433, abs=1)


def test_misprints_are_said_and_not_drawn():
    case = _case(("bajo", "900", "bcf"), ("alto", "100", "bcf"))
    assert "mismatch" in _keys(case) and case.chart is None and case.size is None


def test_the_company_share_is_not_mixed_with_the_whole():
    net = {"base": "neto"}
    both = _case(("media", "50", "mmboe"), ("media", "10", "mmboe", net),
                 ("exito", "0.5", "fracción"), ("participacion", "20", "%"))
    assert both.size == 50 and both.unit == "MMboe" and "conflict" not in _keys(both)
    assert both.own(both.risked) == pytest.approx(5) and "no_development" in _keys(both)
    alone = _case(("media", "10", "mmboe", net), ("exito", "50", "%"))
    assert alone.net and alone.own(alone.risked) == 5


def test_the_most_recent_figure_wins_and_the_change_is_said():
    case = _case(("media", "500", "bcf"), ("exito", "80", "%"),
                 ("exito", "60", "%", {"dia": "2026-05-01"}))
    assert case.chance("exito") == 0.6
    told = next(w for w in case.warnings if w.key == "conflict")
    assert told.values == {"dato": "exito", "valores": [0.6, 0.8]} and told.figures == ("P2", "P3")


@pytest.mark.parametrize("rows, warned", [
    ([("espesor", "30", "m", "registros", "")], ["logs_only"]),
    ([("caudal", "5", "mmcf/d", "prueba", "")], ["instant"]),
    ([("caudal", "5", "mmcf/d", "prueba", "24")], []),
    ([("caudal", "900", "bbl/d", "producción", "")], []),
])
def test_an_instant_is_not_production(rows, warned):
    found = [{"id": f"P{n}", "dia": "", **_result(what, value, unit, "", clase=kind, horas=hours)}
             for n, (what, value, unit, kind, hours) in enumerate(rows, 1)]
    assert _keys(prospects.study({**prospects.EMPTY, "resultados": found})[0]) == warned


def test_new_figures_join_the_old_ones():
    old = _checked()
    new = prospects.check({**TABLE, "resultados": [], "plazos": [], "datos": [
        _figure("exito", "80", "%", ODDS)]}, PAPERS, prospects.following(old))
    both = prospects.merge(old, new)
    assert len(both["datos"]) == 7 and both["datos"][-1]["id"] == "P12"
    assert len(both["prospecciones"]) == 1 and prospects.merge(None, new) is new


# --- Recorrido ---

VIEW = {
    "prospecto": "Alfa", "detalle": "Promete gas.", "apoya": [
        {"detalle": "Está cerca de otro campo.", "cifras": ["P1", "P99"]}],
    "debilita": [], "por_demostrar": [{"detalle": "El sello.", "cifras": []}],
    "dato_clave": {"detalle": "Un pozo seco.", "cifras": []},
}
FACTS = {"cifras": [{
    "nombre": "Reservas", "valor": "9", "unidad": "mmboe", "fecha": "2026", "fuente": 1,
    "cita": "Reserves of 9 mmboe"}], "faltan": []}
ONE = {**TABLE, "plazos": TABLE["plazos"][:1]}


def _team(**changes):
    answers = {
        **ANSWERS, "datos": FACTS, "prospectos": ONE,
        "geologia": {**REPORT, "prospecciones": [VIEW], "produccion": PRODUCES},
        "valoracion": {
            **{k: v for k, v in ANSWERS["valoracion"].items() if k != "metal"}, "plan": NO_PLAN,
            **dict.fromkeys(agents.SCENARIOS, OIL_SCENARIO)},
        **changes,
    }
    keys = [r.key for r in agents.ROLES]
    keys.insert(keys.index("geologia"), "prospectos")
    return [json.dumps(answers[k]) for k in keys]


def _explored(client, session, provider, answers=None):  # noqa: F811
    provider.answers = answers or _team()
    a, _ = _create(client, session, texto1=DECK, clave="", compania="Petrolera Ficticia")
    client.post(f"/analisis/{a.id}/enviar")
    session.expire_all()
    assert a.status == agents.DONE, a.error
    assert agents.is_oil(a.steps)
    return a


def test_the_engineer_gets_the_checked_prospects(
    client, session, provider, connected, wait,  # noqa: F811
):
    a = _explored(client, session, provider)
    sent = [c["body"]["input"] for c in provider.sent]
    assert len(sent) == 8 and "cuentas_de_prospecciones" in sent[2]
    assert "cuentas_de_prospecciones" not in sent[3]
    assert "cuentas_de_prospecciones" in sent[6] and "cuentas_de_prospecciones" in sent[7]
    view = a.steps["geologia"]["prospecciones"][0]
    assert view["apoya"][0]["cifras"] == ["P1"] and "P10" in agents.evidence(a.steps)
    assert "prospecciones" in brief._to_translate(a)
    page = client.get(f"/analisis/{a.id}").text
    assert 'id="prospecciones"' in page and 'id="P1"' in page and "p-try" in page
    assert "200 Bcf" in page and "40 Bcf para la compañía, con el 20 %" in page
    assert "El caso central rondaría 300 Bcf" in page and "Está cerca de otro campo." in page
    paper = client.get(f"/analisis/{a.id}/informe").text
    assert "paper whole" in client.get(f"/analisis/{a.id}/informe?tipo=completo").text
    assert "Prospecciones" in paper and "p-try" not in paper


def test_without_prospects_the_analysis_goes_on(
    client, session, provider, connected, wait,  # noqa: F811
):
    answers = _team()
    answers[1:2] = ["no es JSON", "tampoco"]
    a = _explored(client, session, provider, answers)
    assert a.steps["prospectos"]["fallo"] == "respuesta"
    assert "No se pudieron leer las prospecciones" in client.get(f"/analisis/{a.id}").text


def test_prospects_do_not_eat_the_budget_of_the_others(
    client, session, provider, connected, wait, monkeypatch,  # noqa: F811
):
    monkeypatch.setattr(agents, "likely", lambda *a: Decimal(100))
    answers = _team()
    del answers[1]
    a = _explored(client, session, provider, answers)
    assert a.steps["prospectos"]["fallo"] == "gasto"


def test_a_failed_valuation_keeps_the_prospects(
    client, session, provider, connected, wait,  # noqa: F811
):
    answers = _team()
    idle = json.loads(answers[5])
    for name in agents.SCENARIOS:
        idle[name] = {**idle[name], "rate": [0.0]}
    provider.answers = [*answers[:5], *[json.dumps(idle)] * 3]
    a, _ = _create(client, session, texto1=DECK, clave="", compania="Petrolera Ficticia")
    client.post(f"/analisis/{a.id}/enviar")
    session.expire_all()
    assert a.status == agents.FAILED and "valoración" in a.error
    page = client.get(f"/analisis/{a.id}").text
    assert 'id="prospecciones"' in page and "200 Bcf" in page


def test_new_results_make_the_engineer_work_again(
    client, session, provider, connected, wait,  # noqa: F811
):
    a = _explored(client, session, provider)
    more = ("The Alfa exploration well found 12 m of net pay. Prospective resources of 5 bcf. "
            "Chance of success 100%.")
    news = {**_news(), "cifras": []}
    added = {**{k: [] for k in TABLE}, "resultados": [_result(
        "espesor", "12", "m", "The Alfa exploration well found 12 m of net pay", pozo="Alfa",
        prospecto="Alfa", fuente=2)]}
    revised = {**json.loads(_team()[5]), "cambios": []}
    provider.sent.clear()
    provider.answers = [json.dumps(x) for x in (
        news, added, {**REPORT, "prospecciones": [], "produccion": PRODUCES}, revised,
        ANSWERS["contrario"], ANSWERS["auditor"])]
    client.post(f"/analisis/{a.id}/actualizar", data={
        "precio": "6", "titulo1": "Novedad", "texto1": more, "fecha1": "2026-12-20"})
    b = session.query(Analysis).order_by(Analysis.id.desc()).first()
    assert "Leer y comprobar las prospecciones añade" in client.get(f"/analisis/{b.id}").text
    client.post(f"/analisis/{b.id}/enviar")
    session.expire_all()
    assert b.status == agents.DONE, b.error
    assert "heredado" not in b.steps["geologia"]
    assert all(c.drilled for c in prospects.study(b.steps["prospectos"]))


# --- Informe y coste ---


def test_both_languages_say_the_same():
    spanish, english = (report.PROSPECTS[k] for k in ("es", "en"))
    assert spanish.keys() == english.keys()
    a = Analysis(steps={"prospectos": _checked(), "geologia": {"prospecciones": [VIEW]}})
    es, en = report.leads(a, "es"), report.leads(a, "en")
    assert [len(x.notices) for x in es.leads] == [len(x.notices) for x in en.leads]
    assert es.leads[0].facts[2][1:] == ("40 %", "80 % por 50 %")
    assert en.leads[0].facts[2][1:] == ("40%", "80% times 50%")
    assert "12/2026 a 06/2027" in es.leads[0].notices[-1].text
    assert es.leads[0].trial.norway == 48


def test_other_analyses_have_no_section():
    assert report.leads(Analysis(steps={"datos": {}, "geologia": {}}), "es") is None


def test_the_added_cost_is_known_before_starting():
    s = _settings("anthropic")
    costs = studies.costs(s, _sources(100_000, 10_000), False, True)
    assert gather.tables(s) < costs["tables"] < costs["high"] / 3
    assert "tables" in studies.costs(s, [], True, False)


def test_the_schema_is_strict():
    for answer in (agents.Prospecting, agents.Reservoirs):
        shape = agents.schema(answer)
        assert "$ref" not in json.dumps(shape) and set(shape["required"]) == set(
            shape["properties"])
