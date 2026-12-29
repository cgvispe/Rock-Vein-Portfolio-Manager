"""Sondeos y ensayos: lo que se comprueba, las cuentas y la sección. Todo es inventado."""

import json
from copy import deepcopy
from decimal import Decimal

import pytest

from cartera import agents, assays, brief, geology, report
from cartera.models import Analysis

from .test_agents import ANSWERS, _create, connected, provider, wait  # noqa: F401
from .test_studies import _news, _revised
from .test_web import _login, client  # noqa: F401

RELEASE = """Drill results. Assays from drill holes at Mina Uno.
True widths are about 80% of length.
Blanks and standards were inserted.
Hole East North Elevation Azimuth Dip Depth
MU-01 500000 7000000 1000 270 -60 300
MU-02 500100 7000000 1000 270 -60 300
MU-03 500200 7000010 1002 270 -60 250
Hole From To Interval Cu %
MU-01 100 150 50 1.00
including 120 124 4 9.00
MU-02 180 200 20 0.50
MU-03 no significant results"""


def _hole(name, east, north, level="1000", dip="-60", depth="300", **changes):
    return {
        "pozo": name, "este": east, "norte": north, "cota": level, "azimut": "270",
        "inclinacion": dip, "profundidad": depth, "medida": "m", "fuente": 1,
        "cita": f"{name} {east} {north} {level} 270 {dip} {depth}", **changes,
    }


def _run(name, start, end, grade, quote, **changes):
    return {
        "pozo": name, "desde": str(start), "hasta": str(end), "longitud": str(end - start),
        "ley": grade, "metal": "Cu", "unidad": "%", "ancho_real": "", "medida": "m", "fuente": 1,
        "cita": quote, **changes,
    }


TABLE = {
    "pozos": [
        _hole("MU-01", "500000", "7000000"), _hole("MU-02", "500100", "7000000"),
        _hole("MU-03", "500200", "7000010", "1002", depth="250"),
    ],
    "tramos": [
        _run("MU-01", 100, 150, "1.00", "MU-01 100 150 50 1.00"),
        _run("MU-01", 120, 124, "9.00", "including 120 124 4 9.00"),
        _run("MU-02", 180, 200, "0.50", "MU-02 180 200 20 0.50"),
    ],
    "zonas": [],
    "notas": [
        {"tema": "ancho real", "texto": "Es el 80 %.", "fuente": 1,
         "cita": "True widths are about 80% of length."},
        *({"tema": x, "texto": "Los usa.", "fuente": 1,
           "cita": "Blanks and standards were inserted."} for x in ("blancos", "patrones")),
    ],
}


def _checked(**changes):
    return geology.check({**deepcopy(TABLE), **changes}, [RELEASE])


def _bare(name, start, end, grade, number=1, **changes):
    return {"id": f"S{number}", **_run(name, start, end, grade, ""), **changes}


def _table(*runs, **changes):
    rows = [{**x, "id": f"S{n}"} for n, x in enumerate(runs, 1)]
    return {**geology.EMPTY, "tramos": rows, **changes}


# --- Comprobaciones ---


@pytest.mark.parametrize("text, value", [
    ("1,234.5", 1234.5), ("1.234,5", 1234.5), ("7,000,000", 7e6), ("1,250", 1250), ("0,725", .725),
    ("5,11", 5.11), ("−60°", -60), ("", None), ("NSR", None), ("1.2.3", None),
])
def test_numbers_are_read_as_documents_write_them(text, value):
    assert geology.number(text) == value


def test_only_rows_found_in_the_document_are_used():
    done = _checked()
    assert len(done["pozos"]) == 3 and not done["bloqueados"]
    assert [x["id"] for x in done["tramos"]] == ["S1", "S2", "S3"]


@pytest.mark.parametrize("row, reason", [
    (_run("MU-01", 100, 150, "2.00", "MU-01 100 150 50 2.00"), "no aparece"),
    (_run("MU-01", 100, 150, "7.00", "MU-01 100 150 50 1.00"), "todos los datos"),
    (_run("MU-02", 120, 124, "9.00", "including 120 124 4 9.00"), "qué sondeo"),
    (_run("MU-01", 100, 150, "1.00", "MU-01 100 150 50 1.00", longitud="1"), "todos los datos"),
    (_run("MU-01", 50, 100, "1.00", "MU-01 100 150 50 1.00", longitud="150"), "longitud"),
    (_run("MU-01", 100, 150, "1.00", "MU-01 100 150 50 1.00", fuente=2), "no existe"),
])
def test_wrong_rows_are_set_aside(row, reason):
    done = _checked(tramos=[row])
    assert not done["tramos"] and reason in done["bloqueados"][0]["problema"]


def test_a_table_is_only_asked_for_when_there_is_one():
    assert geology.mentioned([RELEASE])
    assert not geology.mentioned(["Las reservas son de 120 millones de toneladas."])
    assert not geology.mentioned(["Drill holes and drilling assays will start in May."])


# --- Cuentas ---


def test_what_is_left_without_the_rich_part():
    s = geology.study(_checked())
    first = s.main[0]
    # 50 metros al 1 % llevan 50; los 4 ricos ponen 36, y quedan 14 en 46 metros.
    assert first.hole == "MU-01" and first.rest == pytest.approx(14 / 46)
    assert s.average == pytest.approx(60 / 70) and s.without_best == 0.5
    assert (s.drilled, s.hit, s.spacing) == (3, 2, pytest.approx(100, abs=1))
    assert [w.key for w in s.warnings] == ["smeared", "few_controls"]
    assert s.warnings[0].figures == ("S1", "S2")


def test_an_inner_interval_cannot_carry_more_metal():
    s = geology.study(_table(_bare("A-1", 0, 50, "1"), _bare("A-1", 10, 20, "9")))
    assert "mismatch" in [w.key for w in s.warnings]


def test_nested_intervals_are_not_counted_twice():
    s = geology.study(_table(
        _bare("A-1", 0, 100, "1"), _bare("A-1", 20, 40, "3"), _bare("A-1", 25, 30, "6")))
    assert [x.id for x in s.main] == ["S1"] and [x.id for x in s.main[0].inner] == ["S2"]
    assert s.main[0].rest == pytest.approx(0.5)


def test_feet_and_units_are_converted():
    s = geology.study(_table(
        _bare("A-1", 0, 100, "5000", unidad="ppm", medida="pies", ancho_real="50")))
    assert s.main[0].length == pytest.approx(30.48) and s.main[0].grade == 0.5
    assert s.main[0].width == pytest.approx(15.24)
    assert "narrow" in [w.key for w in s.warnings]


def test_equivalents_are_a_last_resort():
    runs = [_bare("A-1", 0, 10, "2", metal="CuEq"), _bare("A-1", 0, 10, "1")]
    assert geology.study(_table(*runs)).metal == "Cu"
    only = geology.study(_table(runs[0]))
    assert only.metal == "CuEq" and "equivalent" in [w.key for w in only.warnings]


def test_missing_things_are_said():
    s = geology.study(_table(_bare("A-1", 0, 10, "1")))
    assert [w.key for w in s.warnings] == ["no_width", "no_controls", "no_place"]
    assert s.plan is None and s.section is None
    assert geology.study(geology.EMPTY) is None and geology.study(None) is None


def test_one_hole_can_carry_the_whole_story():
    runs = [_bare(f"A-{n}", 0, 10, "8" if n == 1 else "1") for n in range(1, 6)]
    s = geology.study(_table(*runs))
    notice = next(w for w in s.warnings if w.key == "one_hole")
    assert notice.values["pozo"] == "A-1" and notice.values["parte"] == pytest.approx(200 / 3)


def test_missing_numbers_in_a_series():
    names = ["X-01", "X-02", "X-03A", "X-05", "X-06", "Y-1", "Y-9"]
    assert geology.gaps(names) == ["X-04"]


def test_new_holes_join_the_old_ones():
    old = _checked()
    new = geology.check(
        {**TABLE, "tramos": [_run("MU-02", 180, 200, "0.50", "MU-02 180 200 20 0.50")]},
        [RELEASE], geology.following(old),
    )
    both = geology.merge(old, new)
    assert [x["id"] for x in both["tramos"]] == ["S1", "S2", "S4"] and len(both["pozos"]) == 3
    assert geology.merge(None, new) is new


# --- Leyes y dinero ---

PRICES = {
    "cobre": {"precio": "4.5", "dia": "2026-11-30", "fuente": "x"},
    "oro": {"precio": "3110.35", "dia": "2026-12-01", "fuente": "x"},
}
COSTS = {"metal": "cobre", "costes": [10.0, 5.5], "recuperacion": 85.0, "regalia": 2.0,
         "cifras": ["C1", "C2", "C99"]}
FIGURES = {"C1": {"valor": "10"}, "C2": {"valor": "5.50 y 85%, royalty 2.0"}}


def test_elements_become_the_oxide_they_are_sold_as():
    # Factores habituales en la industria.
    for symbol, name, factor in (
        ("Li", "Li2O", 2.153), ("W", "WO3", 1.261), ("U", "U3O8", 1.179), ("V", "V2O5", 1.785),
        ("Nd", "Nd2O3", 1.166), ("Pr", "Pr6O11", 1.208), ("Ce", "CeO2", 1.228),
    ):
        assert assays.oxide(symbol) == (name, pytest.approx(factor, abs=0.001))
    assert assays.oxide("Cu") is None
    s = geology.study(_table(_bare("A-1", 0, 10, "5000", metal="Li", unidad="ppm")))
    assert (s.metal, s.unit, s.converted) == ("Li2O", "%", ["Li"])
    assert s.average == pytest.approx(1.076, abs=0.001)
    both = geology.study(_table(
        _bare("A-1", 0, 10, "5000", metal="Li", unidad="ppm"),
        _bare("A-1", 0, 10, "1.10", metal="Li2O")))
    assert both.average == 1.1 and not both.converted and len(both.runs) == 1


def test_rare_earths_are_added_up_only_when_the_main_ones_are_there():
    rows = [("La2O3", "0.5"), ("CeO2", "1"), ("Pr6O11", "0.1"), ("Nd2O3", "0.4")]
    parts = [_bare("A-1", 0, 10, grade, metal=name) for name, grade in rows]
    s = geology.study(_table(*parts))
    assert s.metal == "TREO" and s.summed and s.average == pytest.approx(2) and not s.others
    assert s.magnets == pytest.approx(0.25)
    assert not geology.study(_table(*parts[1:])).summed
    published = geology.study(_table(*parts, _bare("A-1", 0, 10, "2.5", metal="TREO")))
    assert not published.summed and published.magnets == pytest.approx(0.2)


def test_the_value_of_every_priced_metal_is_added():
    runs = [_bare("A-1", 0, 10, "1"), _bare("A-1", 0, 10, "0.5", metal="Au", unidad="g/t"),
            _bare("A-1", 0, 10, "0.02", metal="Mo")]
    s = geology.study(_table(*runs, precios=PRICES))
    # Un 1 % de cobre son 22,05 libras; medio gramo de oro, 50 dólares.
    assert s.value == pytest.approx(22.0462 * 4.5 + 50, abs=0.01)
    assert s.equivalent == pytest.approx(1 + 50 / (22.0462 * 4.5), abs=0.001)
    assert (s.priced, s.unpriced, s.dated) == (["Au", "Cu"], ["Mo"], "2026-11-30")
    assert geology.study(_table(*runs)).value is None


def test_a_generous_equivalent_is_noticed():
    def seen(said, *more):
        s = geology.study(_table(
            _bare("A-1", 0, 10, "1"), _bare("A-1", 0, 10, said, metal="CuEq"), *more,
            precios=PRICES))
        return [w for w in s.warnings if w.key == "eq_high"]

    assert seen("1.3")[0].values["parte"] == pytest.approx(30)
    assert not seen("1.05")
    assert not seen("1.3", _bare("A-1", 0, 10, "0.05", metal="Mo"))  # sin precio, no se sabe


def test_the_grade_that_pays_the_costs():
    answer = assays.check(deepcopy(COSTS), FIGURES)
    assert answer["comprobado"] and answer["cifras"] == ["C1", "C2"]
    s = geology.study(_table(
        _bare("A-1", 0, 10, "1"), _bare("A-2", 0, 30, "0.1"), precios=PRICES))
    cut = geology.cutoff(answer, {"precios": PRICES}, s)
    # 15,5 dólares, entre lo que se cobra por cada libra: 4,5 por 0,85 y por 0,98.
    assert cut.grade == pytest.approx(15.5 / (4.5 * 0.85 * 0.98) / 22.0462, abs=1e-4)
    assert cut.over == pytest.approx(0.25) and not cut.below
    assert geology.cutoff(answer, {}, s) is None
    other = geology.study(_table(_bare("A-1", 0, 10, "1", metal="Au", unidad="g/t")))
    assert geology.cutoff(answer, {"precios": PRICES}, other).over is None


@pytest.mark.parametrize("change", [
    {"costes": [10.0, 6.0]}, {"recuperacion": 90.0}, {"costes": []}, {"metal": "ninguno"},
    {"regalia": 3.0}, {"cifras": []},
])
def test_costs_that_are_not_in_a_figure_are_not_used(change):
    answer = assays.check({**deepcopy(COSTS), **change}, FIGURES)
    assert not answer["comprobado"] and geology.cutoff(answer, {"precios": PRICES}, None) is None


@pytest.mark.parametrize("azimuth, dip, towards, slope, width", [
    (270, 60, 90, 30, 10),  # de frente
    (270, 60, 270, 60, 0),  # a lo largo
    (0, 90, 180, 30, 8.66), (270, 60, 90, 90, 5),
])
def test_true_width_depends_on_both_angles(azimuth, dip, towards, slope, width):
    assert assays.true_width(10, azimuth, dip, towards, slope) == pytest.approx(width, abs=0.01)


def test_a_published_dip_gives_the_width():
    text = RELEASE + "\nThe Uno zone dips 90 degrees to the west."
    zone = {"zona": "Uno", "hacia": "O", "inclinacion": "90", "fuente": 1,
            "cita": "The Uno zone dips 90 degrees to the west."}

    def read(*zones):
        return geology.check({**deepcopy(TABLE), "zonas": list(zones)}, [text])

    s = geology.study(read(zone))
    assert s.main[0].likely == pytest.approx(25) and s.main[0].width is None
    assert "narrow" in [w.key for w in s.warnings]
    assert not read({**zone, "hacia": "E"})["zonas"] and not read({**zone, "inclinacion": "80"})[
        "zonas"]
    # Con dos zonas no se sabe cuál corta el pozo.
    assert geology.study(read(zone, {**zone, "zona": "Dos"})).main[0].likely is None


@pytest.mark.parametrize("towards, quote, said", [
    ("O", "dips west", True), ("O", "dips southwest", False), ("O", "dips south-west", False),
    ("S", "dips south-west", False), ("SO", "dips South-West", True), ("NO", "dips NW", True),
    ("NO", "no dip is given", False), ("NE", "buza al noreste", True),
    ("NE", "buza al nordeste", True), ("SE", "buza al sudeste", True), ("N", "buza al norte", True),
])
def test_directions_are_read_whole(towards, quote, said):
    assert assays.says(towards, quote) is said


def test_the_section_tells_the_money_and_the_controls():
    table = _checked()
    table["precios"] = PRICES
    deposit = {**ANSWERS["geologia"]["yacimiento"], "modelo": "epitermal_baja"}
    a = Analysis(steps={"sondeos": table, "geologia": {
        **ANSWERS["geologia"], "yacimiento": deposit,
        "corte": assays.check(deepcopy(COSTS), FIGURES)}})
    es, en = report.rocks(a, "es"), report.rocks(a, "en")
    names = [x[0] for x in es.facts]
    assert "Valor del metal en la roca" in names and "Ley que paga los costes" in names
    assert ("Controles de los ensayos", "2 / 5", "Se mencionan: blancos, patrones") in es.facts
    assert es.rows[0].worth == "99,2" and len(es.facts) == len(en.facts)
    assert "duplicados, laboratorio" in es.notices[-1].text
    assert "core recovery" in en.notices[-1].text
    assert "De los 41 yacimientos" in es.model and "110 g/t Ag" in es.model
    assert "Son datos de 1986" in es.model and "1986" in en.model
    assert "3.2.6" in es.card[2] and "franja vertical" in es.card[0] and "band" in en.card[0]


def test_a_class_without_figures_and_a_small_one_can_be_told():
    def said(model):
        return report._model({"modelo": model}, report.GEOLOGY["es"], "es")

    assert said("pegmatita") == "Comparado con: Pegmatita de litio y metales raros."
    assert "supera las 7.600 toneladas" in said("vetas_polimetalicas")
    assert "supera los 220 millones de toneladas" in said("porfido_cu")


def test_every_class_has_its_card():
    cards = geology.cards()
    assert {m["ficha"] for m in geology.models().values()} == set(cards)
    for card in cards.values():
        assert all(card[k][part] for k in ("es", "en") for part in ("forma", "mirar"))


# --- Dibujos ---


def test_the_section_keeps_the_scale():
    s = geology.study(_checked())
    d = s.section
    assert d.angle == 90 and len(d.traces) == 3 and len(s.plan.traces) == 3
    pixels = d.scale[0] / d.scale[1]
    x1, y1, x2, y2 = next(t for t in d.traces if t.name == "MU-01").line
    # 300 metros a 60 grados hacia el oeste: 150 en horizontal y 260 en vertical.
    assert (x1 - x2) / pixels == pytest.approx(150, abs=1)
    assert (y2 - y1) / pixels == pytest.approx(259.8, abs=1)
    for t in (*d.traces, *s.plan.traces):
        assert all(0 <= v <= d.width for v in (t.line[0], t.line[2]))


def test_places_that_are_not_metres_are_not_drawn():
    holes = [_hole("A-1", "-70.1", "-23.2"), _hole("A-2", "-70.2", "-23.3")]
    s = geology.study(_table(_bare("A-1", 0, 10, "1"), pozos=holes))
    assert s.plan is None and "no_place" in [w.key for w in s.warnings]


def test_vertical_holes_are_cut_along_their_line():
    holes = [_hole(f"A-{n}", str(5000 + 50 * n), str(5000 + 50 * n), dip="-90", azimut="")
             for n in range(4)]
    runs = [_bare(f"A-{n}", 0, 10, "1") for n in range(4)]
    s = geology.study(_table(*runs, pozos=holes))
    assert s.section.angle == 45 and len(s.section.traces) == 4


# --- Recorrido ---


def _team(**changes):
    answers = {**{r.key: ANSWERS[r.key] for r in agents.ROLES}, "sondeos": TABLE, **changes}
    keys = [r.key for r in agents.ROLES]
    keys.insert(keys.index("geologia"), "sondeos")
    return [json.dumps(answers[k]) for k in keys]


FACTS = {"cifras": [{
    "nombre": "Ancho", "valor": "80", "unidad": "%", "fecha": "2026", "fuente": 1,
    "cita": "True widths are about 80% of length"}], "faltan": []}
CITED = {**ANSWERS["geologia"], "afirmaciones": [
    {"tipo": "hecho", "texto": "Tramo rico.", "cifras": ["S2"], "efecto": "a favor"},
    {"tipo": "hecho", "texto": "Inventado.", "cifras": ["S77"], "efecto": "a favor"}]}


def _drilled(client, session, provider):  # noqa: F811
    provider.answers = _team(datos=FACTS, geologia=CITED)
    a, _ = _create(client, session, texto1=RELEASE)
    client.post(f"/analisis/{a.id}/enviar")
    session.expire_all()
    assert a.status == agents.DONE, a.error
    return a


def test_the_geologist_gets_the_checked_table(
    client, session, provider, connected, wait,  # noqa: F811
):
    a = _drilled(client, session, provider)
    assert len(provider.sent) == 8 and len(a.steps["sondeos"]["tramos"]) == 3
    seen = provider.sent[2]["body"]["input"]
    assert "cuentas_de_sondeos" in seen and "ley_del_resto" in seen and "porfido_cu" in seen
    assert "que_comprobar" in seen and "control_de_calidad" in seen
    # A Finanzas no le hace falta; al contrario y al auditor, sí.
    assert "cuentas_de_sondeos" not in provider.sent[3]["body"]["input"]
    assert "cuentas_de_sondeos" in provider.sent[6]["body"]["input"]
    claims = a.steps["geologia"]["afirmaciones"]
    assert claims[0]["cifras"] == ["S2"] and [c["sin_respaldo"] for c in claims] == [False, True]
    page = client.get(f"/analisis/{a.id}").text
    assert "Sondeos y geología" in page and 'id="S2"' in page and "g-draw" in page
    assert "MU-01: 50 m a 1,00 % vive de sus 4 m más ricos" in page
    assert "Sondeos y geología" in client.get(f"/analisis/{a.id}/informe").text


def test_the_front_page_can_cite_an_interval(
    client, session, provider, connected, wait,  # noqa: F811
):
    a = _drilled(client, session, provider)
    assert {"C1", "S1", "S2", "S3"} == set(agents.evidence(a.steps))
    assert "yacimiento" in brief._to_translate(a)


def test_without_a_table_the_analysis_goes_on(
    client, session, provider, connected, wait,  # noqa: F811
):
    provider.answers = _team(datos=FACTS)
    provider.answers[1:2] = ["no es JSON", "tampoco"]
    a, _ = _create(client, session, texto1=RELEASE)
    page = client.post(f"/analisis/{a.id}/enviar").text
    session.expire_all()
    assert a.status == agents.DONE and a.steps["sondeos"]["fallo"] == "respuesta"
    assert "No se pudo leer la tabla de sondeos" in page


def test_the_table_does_not_eat_the_budget_of_the_others(
    client, session, provider, connected, wait, monkeypatch,  # noqa: F811
):
    provider.answers = _team(datos=FACTS)
    del provider.answers[1]
    a, _ = _create(client, session, texto1=RELEASE)
    monkeypatch.setattr(agents, "likely", lambda *a: Decimal(100))
    client.post(f"/analisis/{a.id}/enviar")
    session.expire_all()
    assert a.status == agents.DONE and a.steps["sondeos"]["fallo"] == "gasto"


def test_new_holes_make_the_geologist_work_again(
    client, session, provider, connected, wait,  # noqa: F811
):
    a = _drilled(client, session, provider)
    more = "Drill results. More assays from drill holes.\nMU-04 10 30 20 2.00\nCu 20 m at 2.00 %"
    news = _news()
    news["cifras"] = []
    added = {**geology.EMPTY, "tramos": [
        _run("MU-04", 10, 30, "2.00", "MU-04 10 30 20 2.00", fuente=2)]}
    del added["bloqueados"]
    provider.sent.clear()
    provider.answers = [json.dumps(x) for x in (
        news, added, ANSWERS["geologia"], _revised(), ANSWERS["contrario"], ANSWERS["auditor"])]
    client.post(f"/analisis/{a.id}/actualizar", data={
        "precio": "6", "titulo1": "Novedad", "texto1": more, "fecha1": "2026-12-20"})
    b = session.query(Analysis).order_by(Analysis.id.desc()).first()
    client.post(f"/analisis/{b.id}/enviar")
    session.expire_all()
    assert b.status == agents.DONE, b.error
    assert [x["id"] for x in b.steps["sondeos"]["tramos"]] == ["S1", "S2", "S3", "S4"]
    assert "heredado" not in b.steps["geologia"] and "heredado" in b.steps["finanzas"]


def test_older_analyses_have_no_section():
    old = {"datos": {}, "geologia": {"conclusion": "x"}}
    assert report.rocks(Analysis(steps=old), "es") is None


def test_both_languages_say_the_same():
    spanish, english = (report.GEOLOGY[k] for k in ("es", "en"))
    assert spanish.keys() == english.keys()
    a = Analysis(steps={"sondeos": _checked(), "geologia": ANSWERS["geologia"]})
    es, en = report.rocks(a, "es"), report.rocks(a, "en")
    assert len(es.notices) == len(en.notices) and es.facts[1][1] == "0,86 %"
    assert en.facts[1][1] == "0.86 %"


def test_the_schema_is_strict():
    assert "$ref" not in json.dumps(agents.schema(agents.Drilling))
    models = set(geology.models()) | {"otro"}
    shape = agents.schema(agents.Geology)["properties"]["yacimiento"]["properties"]["modelo"]
    assert set(shape["enum"]) == models
