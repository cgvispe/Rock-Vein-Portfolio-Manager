"""Fase, calendario, accionistas, dirección y estimación por supuestos. Todo es inventado."""

import json
from copy import deepcopy
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from cartera import agents, brief, outlook, report, report_company, studies, supposition, venture
from cartera.models import Analysis, MarketPoint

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
from .test_venture import FUNDING, NO_IDEA, NO_MINE, STAGE, _resource
from .test_web import client  # noqa: F401

BODY = """The first mineral resource estimate is expected by June 2027.
Management and directors own 19.2% of the shares. Minera Grande holds 9.9% of the company.
Fondo Norte owns 7.0% on a partly diluted basis. A shareholder rights plan is in place.
Ana Ruiz, chief executive, built and sold the Mina Vieja in 2015.
The company delivered its 2025 drilling program on time. The team financed itself at a premium."""


def _step(key, quote, month="", state="previsto"):
    return {"paso": key, "estado": state, "mes": month, "detalle": "Lo anuncia.", "fuente": 1,
            "cita": quote}


def _holder(name, kind, share, quote, diluted="no"):
    return {"nombre": name, "clase": kind, "porcentaje": share, "diluido": diluted, "fuente": 1,
            "cita": quote}


def _merit(key, points, quote):
    return {"criterio": key, "puntos": points, "detalle": "Consta.", "fuente": 1, "cita": quote}


SAID = {
    "estudios": [],
    "fase": {"estado": "descubrimiento", "detalle": "Corta oro.", "cifras": ["C1", "C9"]},
    "pasos": [
        _step("recurso", "resource estimate is expected by June 2027", "2027-06"),
        _step("preliminar", "The study is expected in 2028", "2028-01"),  # cita inventada
        _step("viabilidad", "", state="no lo dice"),
    ],
    "accionistas": [
        _holder("Dirección", "dirección", "19.2", "directors own 19.2% of the shares"),
        _holder("Minera Grande", "minera", "9.9 %", "Minera Grande holds 9.9%"),
        _holder("Fondo Norte", "institución", "7.0", "Fondo Norte owns 7.0%", "sí"),
        _holder("Fondo Sur", "institución", "8.0", "Fondo Norte owns 7.0%"),  # no está en la cita
    ],
    "defensas": [{"detalle": "Plan de derechos.", "fuente": 1,
                  "cita": "shareholder rights plan is in place"}],
    "directivos": [{"nombre": "Ana Ruiz", "cargo": "consejera delegada",
                    "historial": "Construyó y vendió una mina.", "fuente": 1,
                    "cita": "Ana Ruiz, chief executive, built and sold"}],
    "criterios": [
        _merit("minas", "bien", "built and sold the Mina Vieja in 2015"),
        _merit("plazos", "regular", "delivered its 2025 drilling program on time"),
        _merit("fase", "bien", "a world class team"),  # cita inventada
        _merit("descubrimientos", "no consta", ""),
    ],
}
GUESS = {"area": 1.0, "espesor": 4.0, "densidad": 2.8, "continuidad": 50.0, "ley": 5.0,
         "probabilidad": 40.0, "gasto": 10.0}
IDEA = {
    "aplica": "sí", "metal": "oro", "medida": "g/t", "participacion": 100.0,
    "prudente": {**GUESS, "continuidad": 25.0, "gasto": 20.0}, "base": GUESS,
    "favorable": {**GUESS, "ley": 6.0},
    "motivos": [{"supuesto": "Ley", "motivo": "Es criterio.", "cifras": []}],
}
PRICES = {"oro": {"precio": "4000", "dia": "2026-12-23", "fuente": "NBP"}}


def _checked(**changes):
    return outlook.check({**deepcopy(SAID), **changes}, [BODY], {"C1"})


def _analysis(company=None, idea=IDEA, resources=(), prices=PRICES, **money):
    return Analysis(
        company="Minera Ficticia", currency="CAD", share_price=Decimal("0.5"), fx=Decimal(2),
        language="es", created_at=datetime(2026, 12, 28, tzinfo=UTC), steps={
            "geologia": {"produccion": STAGE}, "compania": company or _checked(),
            "caja": {**deepcopy(FUNDING), "recursos": list(resources), "estimacion": idea,
                     "precios": prices, **money}})


# --- Lo que se comprueba ---


def test_only_what_is_quoted_stays():
    c = _checked()
    assert [x["paso"] for x in c["pasos"]] == ["recurso"] and c["fase"]["cifras"] == ["C1"]
    assert [x["nombre"] for x in c["accionistas"]] == ["Dirección", "Minera Grande", "Fondo Norte"]
    assert [x["criterio"] for x in c["criterios"]] == ["minas", "plazos"]
    assert c["descartados"] == 3  # el estudio, el fondo y el criterio con citas falsas


def test_a_date_needs_its_year_in_the_quote():
    row = _step("recurso", "The first mineral resource estimate is expected", "2027-06")
    assert _checked(pasos=[row])["pasos"][0]["mes"] == ""


@pytest.mark.parametrize("stage, phase, good", [
    ("sin estudio", "descubrimiento", True), ("sin estudio", "desarrollo", False),
    ("produce", "concepto", False), ("con estudio", "viabilidad", True),
    ("no consta", "arranque", True), ("produce", "no consta", True),
])
def test_the_phase_agrees_with_the_geologist(stage, phase, good):
    said = {"fase": {"estado": phase}}
    assert bool(outlook.problem(said, stage)) is not good


# --- Calendario ---


def test_what_is_not_published_is_said_not_filled():
    steps = outlook.steps(_checked(), date(2026, 12, 28))
    assert [s.key for s in steps] == list(outlook.STEPS)
    assert {s.key for s in steps if s.state != "no lo dice"} == {"recurso"}
    assert not any(s.month for s in steps if s.key != "recurso")


def test_dates_that_do_not_add_up():
    rows = [_step("recurso", "", "2026-10"), _step("preliminar", "", "2028-06"),
            _step("viabilidad", "", "2027-06"), _step("permisos", "", "2027-03")]
    found = {s.key: s.warning for s in outlook.steps({"pasos": rows}, date(2026, 12, 28))}
    assert found["recurso"] == "late" and found["viabilidad"] == "order"
    assert not found["preliminar"] and not found["permisos"]


# --- Accionistas ---


def _owners(currency, *shares):
    rows = [_holder(f"S{n}", kind, share, "") for n, (kind, share) in enumerate(shares)]
    return outlook.owners({"accionistas": rows}, currency)


def test_who_could_stop_a_purchase():
    held = outlook.owners(_checked(), "CAD")
    # 19,2 + 9,9: no llegan al tercio que hace falta en Canadá, pero pasan de la mitad de él.
    assert held.verdict == "negotiable" and held.firm == pytest.approx(29.1)
    assert held.miner == "Minera Grande" and held.mixed
    assert held.slices[-1].name == "" and held.slices[-1].share == pytest.approx(63.9)
    assert outlook.owners(_checked(), "AUD").verdict == "hard"  # allí basta un cuarto
    assert _owners("CAD", ("dirección", "4")).verdict == "open"
    # Un fondo vende por el precio: no cuenta para frenar, salvo que mande él solo.
    assert _owners("CAD", ("institución", "40")).verdict == "open"
    assert _owners("CAD", ("otro", "51")).verdict == "controlled"
    assert _owners("CAD") is None


def test_repeated_shares_are_not_drawn():
    held = _owners("CAD", ("dirección", "60"), ("institución", "55"))
    assert held.verdict == "excess" and held.slices == []


def test_a_single_owner_can_be_drawn():
    whole = _owners("CAD", ("minera", "100"))
    assert len(whole.slices) == 1 and "nan" not in whole.slices[0].path


# --- Dirección ---


def test_the_rating_ignores_what_is_unknown():
    team = outlook.team(_checked())
    # Minas, 2; plazos, 1; y acciones propias, 2 por pasar del 10 %: cinco de seis puntos.
    assert team.judged == 3 and team.score == 8
    assert outlook.team(_checked(accionistas=[])).score is None  # con dos criterios no hay nota


# --- Estimación por supuestos ---


def test_the_estimate_by_hand():
    e = agents.guess(_analysis())
    base = e.cases[1]
    # 1 km² × 4 m × 2,8 t/m³ × 50 % = 5,6 Mt; a 5 g/t, 0,9002 millones de onzas.
    assert base.tonnes == Decimal("5.6") and float(base.metal) == pytest.approx(0.9002, rel=1e-3)
    # × 4.000 USD × 0,75 % × 40 % = 10,80 M USD. Tiene 8 netos y 3 firmados, y gasta 10.
    assert float(base.asset) == pytest.approx(10.803, rel=1e-3) and base.raised == 0
    assert float(e.base) == pytest.approx((10.803 + 1) / 100 * 2, rel=1e-3)
    # En el prudente faltan 9 millones, que se piden a 0,25 USD por acción.
    low = e.cases[0]
    new = 9 / 0.95 / 0.25
    assert low.raised == 9
    assert float(low.per_share) == pytest.approx(float(low.asset) / (100 + new) * 2, rel=1e-6)
    assert e.low < e.base < e.high
    # En bolsa vale 25 y tiene 8: los 17 que se pagan son 0,57 millones de onzas a 30 USD.
    assert float(e.needed) == pytest.approx(17 / 30)


def test_published_resources_replace_the_guess():
    rows = [{**_resource(), "comprobado": True},
            {**_resource(clase="inferidos"), "comprobado": True}]
    e = agents.guess(_analysis(resources=rows))
    assert e.kind == "recursos" and e.needed is None
    ounces = 0.0482262  # cada fila
    assert float(e.cases[0].asset) == pytest.approx(ounces * 4000 * (0.01 + 0.005), rel=1e-3)
    assert float(e.cases[2].asset) == pytest.approx(ounces * 4000 * (0.02 + 0.01), rel=1e-3)


@pytest.mark.parametrize("changes, reason", [
    ({"idea": NO_IDEA}, "none_base"), ({"prices": {}}, "none_price"),
    ({"resources": [{**_resource(), "comprobado": False}]}, "none_left"),
])
def test_without_a_basis_there_is_no_estimate(changes, reason):
    a = _analysis(**changes)
    assert agents.guess(a) is None and "estimacion" not in agents.results(a)
    for language in ("es", "en"):
        idea = report_company.idea(a, language)
        assert idea.missing == report_company.IDEA[language][reason] and not idea.rows


def test_impossible_guesses_are_sent_back():
    assert not supposition.problem(IDEA) and not supposition.problem(NO_IDEA)
    for bad in ({"ley": 0.0}, {"probabilidad": 120.0}, {"gasto": -1.0}, {"area": float("nan")}):
        assert supposition.problem({**IDEA, "base": {**GUESS, **bad}})
    assert "de menos a más" in supposition.problem({**IDEA, "prudente": {**GUESS, "ley": 9.0}})
    assert supposition.problem({**IDEA, "participacion": 0.0})


# --- Lo que no se publica no es un cero ---


def test_unknown_costs_do_not_look_like_enough_money():
    zero = {"valor": 0.0, "detalle": "No consta.", "cifras": []}
    money = {"caja": {**zero, "valor": 60.0}, "deuda": zero, "gasto_anual": zero,
             "compromisos": [{**zero, "nombre": "Sondeos de 2027", "cifras": ["C1"]}]}
    a = _analysis(**money)
    assert "No digas que la caja llega" in venture.summary(agents.funds(a))[
        "hay_gastos_sin_publicar"]
    es, en = report.money(a, "es"), report.money(a, "en")
    assert es.facts[1][1] == "No se sabe" and en.facts[1][1] == "Not known"
    assert es.notices[0].startswith("No se sabe si la caja llega")
    assert [r[2] for r in es.rows[1:4]] == ["No consta"] * 3
    assert "deuda no consta" in es.facts[0][2]
    known = _analysis(deuda={**zero, "cifras": ["C1"]})  # una cifra dice que no hay deuda
    assert report.money(known, "es").rows[1][2] == "0,0"


# --- Recorrido y pantalla ---


def _run(client, session, provider, idea=IDEA, mine=NO_MINE):  # noqa: F811
    session.add(MarketPoint(series="oro", day=date.today(), value=500.0))
    session.commit()
    provider.brief = json.dumps(FRONT)
    provider.company = json.dumps(SAID)
    provider.answers = [json.dumps(x) for x in (
        ANSWERS["datos"], {**GEOLOGY, "produccion": STAGE}, REPORT, REPORT,
        {**FUNDING, "recursos": [], "estimacion": idea, "mina": mine}, ANSWERS["contrario"],
        ANSWERS["auditor"])]
    a, _ = _create(client, session, texto1=f"{BODY} Las reservas son de 120 millones.")
    client.post(f"/analisis/{a.id}/enviar")
    session.expire_all()
    return a


def test_the_whole_way(client, session, provider, connected, wait, monkeypatch):  # noqa: F811
    monkeypatch.setattr(agents, "_prices", lambda session: PRICES)
    a = _run(client, session, provider)
    assert a.status == agents.DONE, a.error
    assert len(provider.companies) == 1 and len(provider.sent) == 7
    assert a.steps["resultado"]["estimacion"]["base"]
    assert '"estimacion"' in provider.sent[5]["body"]["input"]
    assert "cuentas_de_compania" in str(provider.briefs[0]["body"])
    page = client.get(f"/analisis/{a.id}").text
    for text in ("Fase 3 de 7", "Estimación por supuestos, no una valoración", "Primer cálculo de "
                 "recursos", "antes de acabar junio de 2027", "No lo dice", "Minera Grande",
                 "de 10", 'id="estimacion"'):
        assert text in page, text
    assert "Todavía no hay valor por acción" not in page and 'id="ampliar"' not in page
    paper = client.get(f"/analisis/{a.id}/informe").text
    assert "paper whole" in client.get(f"/analisis/{a.id}/informe?tipo=completo").text
    assert 'id="accionistas"' in paper and 'id="estimacion"' in paper
    assert not brief.stale(a) and not studies.stale(a)


def test_older_studies_can_be_completed(
    client, session, provider, connected, wait, monkeypatch,  # noqa: F811
):
    monkeypatch.setattr(agents, "_prices", lambda session: PRICES)
    a = _run(client, session, provider)
    a.steps = {k: v for k, v in a.steps.items() if k != "compania"} | {
        "caja": {k: v for k, v in a.steps["caja"].items() if k != "estimacion"}}
    session.commit()
    assert 'id="ampliar"' in client.get(f"/analisis/{a.id}").text
    provider.sent.clear()
    provider.answers = [json.dumps(x) for x in (
        {**FUNDING, "recursos": [], "estimacion": IDEA, "mina": NO_MINE},
        ANSWERS["contrario"], ANSWERS["auditor"])]
    client.post(f"/analisis/{a.id}/repetir", data={"desde": "compania"})
    session.expire_all()
    b = session.query(Analysis).order_by(Analysis.id.desc()).first()
    assert b.id != a.id and b.status == agents.DONE, b.error
    assert len(provider.sent) == 3 and b.steps["compania"]["accionistas"]
    assert "estimacion" in b.steps["resultado"]


def test_without_the_company_the_study_goes_on(
    client, session, provider, connected, wait, monkeypatch,  # noqa: F811
):
    monkeypatch.setattr(agents, "_prices", lambda session: PRICES)
    provider.company = "no es JSON"
    provider.answers = [json.dumps(ANSWERS[r.key]) for r in agents.ROLES]
    a, _ = _create(client, session)
    client.post(f"/analisis/{a.id}/enviar")
    session.expire_all()
    assert a.status == agents.DONE and a.steps["compania"]["fallo"] == "respuesta"
    assert "No se pudieron leer el calendario" in client.get(f"/analisis/{a.id}").text


def test_both_languages_say_the_same():
    for texts in (report_company.COMPANY, report_company.IDEA):
        assert texts["es"].keys() == texts["en"].keys()
    a = _analysis()
    es, en = (report_company.company(a, x) for x in ("es", "en"))
    assert es.phase.n == 3 and [len(es.road), len(es.owner_notes)] == [
        len(en.road), len(en.owner_notes)]
    assert en.road[1]["when"] == "Planned, by the end of June 2027"
    assert es.holders[0].share == "19,2 %" and en.holders[-1].name == "Not identified"
    one, two = (report_company.idea(a, x) for x in ("es", "en"))
    assert len(one.rows) == len(two.rows) and len(one.notes) == len(two.notes)
    assert one.range == "0,05 a 0,37" and two.range == "0.05 to 0.37"
    assert one.answer == "Cotiza por encima de lo supuesto"
    a.steps = {**a.steps, "portada": {}}
    texts = [node[key] for node, key in brief._texts(brief._to_translate(a))]
    assert "Construyó y vendió una mina." in texts and "2026-12-23" not in texts
