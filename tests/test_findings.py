"""Geología, recursos y reservas que copia la IA: qué se acepta, qué se descarta y qué se enseña."""

import json
from collections import Counter
from dataclasses import replace
from datetime import date, timedelta

import pytest
from sqlalchemy import select

from cartera import ai, companies, findings, i18n, locate, places
from cartera.models import ProjectFact

from .test_agents import connected, provider  # noqa: F401
from .test_gather import _reply, _text
from .test_locate import _answer, _follow, claude, lost  # noqa: F401
from .test_web import _login, client  # noqa: F401

SITE = "minera.example"
URL = f"https://www.{SITE}/recursos"
TITLE = "Los Pinos Mineral Resource Estimate, effective December 31, 2025"
HEAD = "| Class | Tonnes (Mt) | Au (g/t) | Au (koz) |"
ROW = "| Inferred | 58.9 | 1.07 | 2,030 |"
BODY = f"{TITLE}\n{HEAD}\n{ROW}\nLos Pinos is a low-sulphidation epithermal deposit in Jalisco."
GOOD = {
    "n": 1, "dato": "INF", "toneladas": "58.9", "unidad": "Mt", "leyes": [["Au", "1.07", "g/t"]],
    "contenido": [["Au", "2,030", "koz"]], "parte": False, "fecha": "2025-12-31",
    "titulo": TITLE, "cabecera": HEAD, "frase": ROW, "url": URL,
}
KIND = {
    "n": 1, "dato": "tipo", "es": "epitermal de baja sulfuración",
    "en": "Low-sulphidation epithermal", "titulo": "", "url": URL,
    "frase": "Los Pinos is a low-sulphidation epithermal deposit in Jalisco.",
}


@pytest.fixture
def wanted():
    return [companies.Project(
        "x", "Los Pinos", ("Oro",), "México", "Producción", None, "", date(2026, 1, 1))]


def _said(*items, body=BODY, quotes=()):
    text = "\n".join(f"DATO | {json.dumps(x, ensure_ascii=False)}" for x in items)
    return ai.Browsed(text, [ai.Quote(q, 9) for q in quotes], 0, 0, 0, pages=body,
                      opened={URL: body})


def _kinds(reply, wanted):
    return set(findings.read(reply, wanted, [SITE]).get("x", {}))


def test_copies_what_the_document_says(wanted):
    found = findings.read(_said(GOOD, KIND), wanted, [SITE])["x"]
    size = found["INF"]
    assert size.value == {"mt": 58.9, "leyes": [["Au", 1.07, "g/t"]],
                          "dentro": [["Au", 2030.0, "koz"]], "parte": False}
    assert size.dated == date(2025, 12, 31) and ROW in size.quote and size.source == URL
    assert found["tipo"].value["es"] == "Epitermal de baja sulfuración"


@pytest.mark.parametrize("change", [
    {"toneladas": "59.9"},  # no está en la fila
    {"unidad": "kt"},  # con esa unidad no cuadra con el contenido
    {"contenido": [["Au", "2,030", "Moz"]]},
    {"leyes": [["Au", "1.7", "g/t"]]},
    {"leyes": [["AuEq", "1.07", "g/t"]], "contenido": []},  # equivalente
    {"frase": "| Inferred | 58.9 | 1.07 | 2,030 | inventada"},
    {"cabecera": "| Class | kt |", "contenido": []},
    {"titulo": "Resource Estimate", "cabecera": ""},
    {"titulo": ""},  # nada de lo citado nombra el proyecto
    {"n": 2}, {"n": "uno"}, {"dato": "otro"}, {"url": "https://foro.example/a"},
    {"url": URL + "/otra"}, {"leyes": "x", "contenido": None}, {"leyes": [["Au", "1.07"]]},
])
def test_discards_what_cannot_be_checked(wanted, change):
    assert _kinds(_said(GOOD | change), wanted) == set()


@pytest.mark.parametrize("change", [
    {"n": "1"}, {"toneladas": 58.9}, {"toneladas": "58.9 Mt"}, {"unidad": "MT"},
    {"leyes": [["Gold", 1.07, "gpt"]], "contenido": [["gold", "2,030", "Koz"]]},
    {"url": "https://minera.example/recursos/#tabla"},  # la misma página, escrita de otra forma
    {"titulo": f"**{TITLE}**", "frase": "Inferred 58.9 1.07 2,030"},
    {"cabecera": "Class, Tonnes and Gold"},  # no cuenta, pero la fila sí
])
def test_small_differences_do_not_lose_a_good_figure(wanted, change):
    assert _kinds(_said(GOOD | change), wanted) == {"INF"}


def test_spaces_between_figures_are_kept():
    assert findings.flat("| 10 | 5.2 |") != findings.flat("105.2")


def test_the_page_can_name_the_project_unless_the_quote_names_another(wanted):
    other = companies.replace(wanted[0], key="y", name="La Loma")
    item = GOOD | {"titulo": ""}
    named = _said(item)
    named.titles[URL] = "Los Pinos Project | Minera"
    assert set(findings.read(named, [*wanted, other], [SITE])) == {"x"}
    body = BODY.replace("Class", "La Loma")
    crossed = _said(item | {"cabecera": HEAD.replace("Class", "La Loma")}, body=body)
    crossed.titles[URL] = named.titles[URL]
    dropped = Counter()
    assert findings.read(crossed, [*wanted, other], [SITE], dropped) == {}
    assert dropped == {findings.NAME: 1}


def test_a_page_that_redirects_and_an_answer_in_several_lines(wanted):
    reply = _said(GOOD)
    asked = f"https://www.{SITE}/viejo"
    moved = replace(reply, asked={asked: URL}, text="**DATO** |\n```json\n" + json.dumps(
        GOOD | {"url": asked}, indent=2) + "\n```")
    assert _kinds(moved, wanted) == {"INF"}
    store = "https://static1.squarespace.com/a.pdf"  # otro alojamiento: solo si lo enlazan
    outside = replace(reply, opened={store: BODY}, text="DATO | " + json.dumps(
        GOOD | {"url": store}))
    assert _kinds(outside, wanted) == set()
    assert _kinds(replace(outside, asked={asked: store}), wanted) == {"INF"}


def test_says_why_each_item_was_discarded(wanted):
    dropped = Counter()
    findings.read(_said(
        GOOD | {"url": URL + "/otra"}, GOOD | {"frase": "Inferred 1 Mt"}, GOOD | {"n": 7},
        GOOD | {"unidad": "kt"}), wanted, [SITE], dropped)
    assert dropped == dict.fromkeys(
        (findings.PAGE, findings.TEXT, findings.FORMAT, findings.FIGURES), 1)


def test_the_text_of_a_pdf_is_read_here(wanted, monkeypatch):
    reply = replace(_said(GOOD, body=""), files={URL: "JVBERi0="})
    assert _kinds(reply, wanted) == set()  # un PDF roto no detiene la búsqueda
    monkeypatch.setattr(findings, "pdf_text", lambda data: BODY)
    assert _kinds(reply, wanted) == {"INF"}


def test_only_the_figures_need_the_country_format_of_the_source(wanted):
    # Sin contenido publicado no hay con qué cuadrar, pero la fila tiene que decir la unidad.
    assert _kinds(_said(GOOD | {"contenido": []}), wanted) == {"INF"}
    assert _kinds(_said(GOOD | {"contenido": [], "cabecera": ""}), wanted) == set()


@pytest.mark.parametrize("change", [
    {"es": "Epitermal de 12 Mt"}, {"en": ""}, {"es": "x" * 200}, {"frase": "No está escrito."},
])
def test_texts_are_checked_too(wanted, change):
    assert _kinds(_said(KIND | change), wanted) == set()


def test_a_pdf_only_counts_with_what_is_cited(wanted):
    assert _kinds(_said(GOOD, body=""), wanted) == set()
    assert _kinds(_said(GOOD, body="", quotes=[TITLE, HEAD, ROW]), wanted) == {"INF"}


def test_a_date_that_is_not_in_the_document_is_left_out(wanted):
    for day in ("2024-12-31", "2999-01-01", "diciembre"):
        assert findings.read(_said(GOOD | {"fecha": day}), wanted, [SITE])["x"]["INF"].dated is None


def test_broken_lines_do_not_stop_the_rest(wanted):
    reply = _said(KIND)
    broken = ai.Browsed("DATO | {roto}\nDATO | [1]\n" + reply.text, [], 0, 0, 0, pages=BODY,
                        opened=reply.opened)
    assert _kinds(broken, wanted) == {"tipo"}


def test_similar_names_are_told_apart(wanted):
    south = companies.Project("s", "Los Ricos Sur", ("Oro",), "México", "Producción", None, "",
                              date(2026, 1, 1))
    assert companies.names(south, "Los Ricos South resource")
    assert not companies.names(south, "Los Ricos North resource")


def test_reserves_are_only_asked_when_they_can_exist(wanted):
    profile = companies.Profile("valor:1", None, tuple(wanted), False)
    assert places.gaps(profile, wanted[0]) == ["tipo", "geologia", "recursos", "reservas"]
    early = companies.replace(wanted[0], stage="Exploración")
    assert "reservas" not in places.gaps(profile, early)
    assert places.gaps(profile, companies.replace(wanted[0], metals=("Petróleo",))) == []


def test_the_search_fills_the_map_and_can_be_undone(  # noqa: F811
    client, session, user, claude, lost,  # noqa: F811
):
    company, project = lost
    _follow(session, user, company)
    _login(client)
    url = f"https://www.{company.sites[0]}/recursos"
    title = TITLE.replace("Los Pinos", project.name)
    body = BODY.replace("Los Pinos", project.name)
    [target] = locate.targets(session, user, set())
    n = 1 + [w.project.key for w in target.wants()].index(project.key)
    said = [GOOD | {"n": n, "titulo": title, "url": url}, KIND | {
        "n": n, "url": url, "frase": KIND["frase"].replace("Los Pinos", project.name)}]
    lines = "\n".join(f"DATO | {json.dumps(x, ensure_ascii=False)}" for x in said)
    claude.answers = [_reply([
        {"type": "web_fetch_tool_result", "tool_use_id": "1", "content": {
            "type": "web_fetch_result", "url": url, "content": {
                "type": "document", "source": {"type": "text", "data": body}}}},
        _text(lines)])] + [_answer(url, "Texto", "-")] * 5
    page = client.post("/ubicaciones/buscar").text
    assert "0 ubicaciones y 2 datos" in page and "Recursos inferidos" in page and url in page
    asked = str(claude.sent[0]["body"]["messages"])
    assert "tipo de depósito" in asked and "ana@example.com" not in asked
    count = len(claude.sent)
    client.post("/ubicaciones/buscar")  # lo buscado hoy no se vuelve a pagar
    assert len(claude.sent) == count

    session.expire_all()
    profile = companies.known(company.key, companies.edits(session, user))
    spot = next(x for x in places.payload(profile) if x["name"] == project.name)
    facts = dict(spot["facts"])
    assert facts["Recursos inferidos"] == "58,9 Mt · 1,07 g/t Au (2,03 Moz Au)"
    assert facts["Fecha de los recursos"] == "31/12/2025" and spot["review"]
    assert "Epitermal de baja sulfuración" in client.get(f"/ficha/{company.key}").text
    form = {"compania": company.key, "proyecto": project.key, "dato": "INF"}
    assert "Dato quitado" in client.post("/ubicaciones/dato", data=form).text
    assert client.post("/ubicaciones/dato", data=form | {"dato": "visto"}).status_code == 404
    session.expire_all()
    kinds = session.scalars(select(ProjectFact.kind).where(ProjectFact.project_key == project.key))
    assert set(kinds) == {"tipo", "visto"}


def test_a_new_estimate_replaces_the_old_one(session, user, wanted):
    def fact(kind):
        return findings.Finding(kind, {"mt": 1, "leyes": [["Au", 1, "g/t"]], "dentro": []}, None,
                                URL, "x", "México", date.today())

    findings.save(session, user.id, "c", wanted[0], {k: fact(k) for k in ("M", "I", "PP")})
    session.flush()
    findings.save(session, user.id, "c", wanted[0], {"MI": fact("MI")})
    session.commit()
    found = companies.edits(session, user).found["c"]["x"]
    assert {f.kind for f in found} == {"MI", "PP", "visto"}


def test_the_catalogue_wins_and_a_new_country_drops_the_rest(session, user):
    company = companies.catalog()["newmont"]
    project = next(p for p in company.projects if p.name == "Galore Creek")
    value = {"mt": 1, "leyes": [["Au", 9, "g/t"]], "dentro": []}
    findings.save(session, user.id, company.key, project, {
        k: findings.Finding(k, value, None, URL, "x", project.country, date.today())
        for k in ("MI", "PP")})
    session.commit()

    def seen():
        profile = companies.known(company.key, companies.edits(session, user))
        mine = next(p for p in profile.projects if p.key == project.key)
        return {name for name, _, _ in places.details(profile, mine)}

    assert seen() == {"Reservas probadas y probables"}
    session.scalars(select(ProjectFact).where(ProjectFact.kind == "PP")).one().country = "Chile"
    session.commit()
    assert seen() == set()


def test_it_waits_before_asking_again(session, user, lost):  # noqa: F811
    company, project = lost
    _follow(session, user, company)
    findings.save(session, user.id, company.key, project, {})
    session.commit()
    [target] = locate.targets(session, user, set())

    def asked(day):
        what = next((w.what for w in target.wants(day) if w.project.key == project.key), ())
        return "tipo" in what

    today = date.today()
    assert asked(None) and not asked(today) and asked(today + timedelta(days=91))


def test_in_english(wanted):
    found = findings.read(_said(GOOD, KIND), wanted, [SITE])["x"]
    project = companies.replace(wanted[0], found=tuple(found.values()))
    profile = companies.Profile("valor:1", None, (project,), False)
    i18n.use("en")
    try:
        assert [(n, v) for n, v, _ in places.details(profile, project)] == [
            ("Deposit type", "Low-sulphidation epithermal"),
            ("Inferred resources", "58.9 Mt · 1.07 g/t Au (2.03 Moz Au)")]
    finally:
        i18n.use("es")
