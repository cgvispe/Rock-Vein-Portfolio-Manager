"""Ubicaciones escritas a mano o buscadas con la IA, con un proveedor simulado."""

from datetime import date, timedelta
from decimal import Decimal

import httpx
import pytest
from sqlalchemy import select

from cartera import ai, companies, coordinates, findings, gather, links, locate, places, usage
from cartera.models import AiCall, Instrument, ProjectPlace, User, Watch

from .test_agents import KEY, connected, provider  # noqa: F401
from .test_gather import _reply, _text
from .test_web import _login, client  # noqa: F401

MEXICO = (21.0458, -103.9361)


@pytest.mark.parametrize("text", [
    "21.0458, -103.9361", "21,0458; -103,9361",
    "longitude -103.9361, latitude 21.0458", "103.9361°W, 21.0458°N", "N 21.0458 W 103.9361",
    "21°02’45” N, 103°56’10” W", "21º 02' 45\" norte y 103º 56' 10\" oeste",
    "latitude 21° 02.75' north and longitude 103° 56.17' west",
    "21.045812, -103.936123", "21°02'44.9\"N 103°56'10.0\"W",  # como los copia Google Maps
    "UTM NAD27 Zone 13 North: 610,535 mE, 2,327,599 mN", "13Q 610535 E 2327599 N",
    "2,327,599 mN and 610,535 mE (Zone 13)",
])
def test_reads_the_usual_ways_of_writing_them(text):
    lat, lon = coordinates.read(text, "México")
    assert abs(lat - MEXICO[0]) < 0.001 and abs(lon - MEXICO[1]) < 0.001


def test_utm_matches_a_known_point():
    lat, lon = coordinates.from_utm(17, 630_084, 4_833_438, False)
    assert abs(lat - 43.642566) < 1e-4 and abs(lon + 79.387139) < 1e-4
    assert coordinates.read("MGA94 Zone 50 500000 E 7000000 N", "Australia")[1] == 117


@pytest.mark.parametrize("text, reason", [
    ("21, -103", "decimales"), ("21.046", "entienden"), ("hola", "entienden"),
    ("21.046, 103.936", "fuera del país"), ("-103.936, 21.046", "latitud"),
    ("21°70' N, 103°56' W", "minutos"), ("610535 E 2327599 N UTM", "zona UTM"),
    ("UTM zone 13 610535", "dos cifras"), ("x" * 300, "entienden"),
    ("21°02' N, 22°03' N", "longitud"),
])
def test_refuses_what_is_missing_or_wrong(text, reason):
    with pytest.raises(coordinates.PlaceError, match=reason):
        coordinates.read(text, "México")


def test_a_country_that_is_not_on_the_map_is_not_checked():
    assert coordinates.read("21.0458, -103.9361", "Sin dato") == MEXICO


# --- A mano ------------------------------------------------------------------------------------


@pytest.fixture
def lost():
    """Una compañía del catálogo con web y su primer proyecto sin situar, que está en México."""
    for c in sorted(companies.catalog().values(), key=lambda c: c.key):
        missing = [p for p in c.projects if f"{c.key}/{p.key}" not in places._points()]
        if c.sites and missing and missing[0].country == "México":
            return c, missing[0]
    raise AssertionError


def _follow(session, user, company):
    session.add(Watch(user_id=user.id, company_key=company.key, name=company.name))
    session.commit()


def _at(session, user, company, project):
    profile = companies.known(company.key, companies.edits(session, user))
    return places.at(profile, next(p for p in profile.projects if p.key == project.key))


def test_typed_places_reach_the_map_and_can_be_removed(client, session, user, lost):  # noqa: F811
    company, project = lost
    _follow(session, user, company)
    _login(client)
    page = client.get("/ubicaciones").text
    assert project.name in page
    # El enlace a Google no dice de qué compañía es el proyecto.
    assert links.maps(project.name, "México").replace("&", "&amp;") in page
    assert links.maps("Los Pinos", "México").endswith("query=Los%20Pinos%20mine%2C%20M%C3%A9xico")
    form = {"compania": company.key, "proyecto": project.key}
    page = client.post("/ubicaciones", data=form | {"coordenadas": "21.0458, -103.9361"}).text
    assert "ubicación guardada" in page and "La escribiste tú" in page
    assert _at(session, user, company, project) == list(MEXICO)
    page = client.post("/ubicaciones", data=form | {"coordenadas": "21.0458, 103.9361"}).text
    assert "fuera del país" in page and _at(session, user, company, project) == list(MEXICO)
    assert client.post("/ubicaciones", data=form | {"proyecto": "x"}).status_code == 404
    client.post("/ubicaciones", data=form)
    session.expire_all()
    assert _at(session, user, company, project) is None


def test_typed_beats_the_catalogue_and_the_catalogue_beats_the_ai(session, user):
    company = companies.catalog()["freeport-mcmoran"]
    project = next(p for p in company.projects if p.key == "morenci")
    listed = _at(session, user, company, project)
    for origin, expected in ((companies.AI, listed), (companies.HAND, [35.0, -110.0])):
        locate.save(session, user.id, company.key, project, (35.0, -110.0), origin)
        session.commit()
        assert _at(session, user, company, project) == expected
    locate.save(session, user.id, company.key, project, (35.0, -110.0), companies.HAND)
    session.scalars(select(ProjectPlace)).one().country = "Chile"
    session.commit()
    assert _at(session, user, company, project) == listed


# --- Con la IA ---------------------------------------------------------------------------------


@pytest.fixture
def claude(connected, provider, monkeypatch):  # noqa: F811
    monkeypatch.setenv("AI_PROVIDER", "anthropic")
    start = locate.start

    def and_wait(*args):
        thread = start(*args)
        if thread:
            thread.join(30)
        return thread

    monkeypatch.setattr(locate, "start", and_wait)
    return provider


def _answer(url, body, literal, quote=None, pdf=False):
    source = {"type": "base64", "data": "JVBERi0="} if pdf else {"type": "text", "data": body}
    cite = {"type": "page_location", "start_page_number": 9} if pdf else {
        "type": "char_location", "start_char_index": 0}
    return _reply([
        {"type": "web_fetch_tool_result", "tool_use_id": "1", "content": {
            "type": "web_fetch_result", "url": url,
            "content": {"type": "document", "source": source}}},
        _text(f"UBICACION | 1 | {literal} | {url}", [cite | {"cited_text": quote or body}]),
    ])


def test_the_ai_only_provides_what_the_document_says(  # noqa: F811
    client, session, user, claude, lost,  # noqa: F811
):
    company, project = lost
    _follow(session, user, company)
    _login(client)
    page = client.get("/ubicaciones").text
    assert "Buscar lo que falta" in page and not claude.sent  # abrir la pantalla no envía nada
    url = f"https://www.{company.sites[0]}/proyecto"
    body = f"{project.name} is centred at 21°02’45” N,  103°56’10” W in Jalisco."
    claude.answers = [_answer(url, body, "21°02’45” N, 103°56’10” W")] + [
        _answer(url, "Texto", "-")] * 5
    page = client.post("/ubicaciones/buscar").text
    session.expire_all()
    assert "La encontró la IA" in page and url in page
    assert _at(session, user, company, project) == [21.04583, -103.93611]
    sent = claude.sent[0]["body"]
    fetch, search = sent["tools"]
    assert search["allowed_domains"] == [*company.sites, "sec.gov"]
    assert fetch["allowed_domains"] == [*company.sites, "sec.gov", *gather.FILES]
    asked = str(sent["messages"])
    assert project.name in asked and "ana@example.com" not in asked and KEY not in asked
    assert set(session.scalars(select(AiCall.step))) == {usage.PLACE}
    # Los demás constan como buscados: no se vuelve a pagar por ellos.
    assert all(p.origin == companies.AI for p in session.scalars(select(ProjectPlace)))
    count = len(claude.sent)
    client.post("/ubicaciones/buscar")
    assert len(claude.sent) == count


@pytest.fixture
def wanted():
    return [companies.Project(
        "x", "Los Pinos", ("Oro",), "México", "Exploración", None, "", date(2026, 1, 1))]


URL, GOOD = "https://www.minera.example/a", "Los Pinos: 21.0458 N, 103.9361 W"


@pytest.mark.parametrize("body, literal, url, pdf, valid", [
    (GOOD, "21.0458 N, 103.9361 W", URL, False, True),
    (GOOD, "21.0458 N, 103.9361 W", URL, True, True),
    ("Los Pinos está en Jalisco.", "21.0458 N, 103.9361 W", URL, False, False),  # inventada
    ("Los Pinos está en Jalisco.", "21.0458 N, 103.9361 W", URL, True, False),
    (GOOD.replace("Los Pinos", "Otro"), "21.0458 N, 103.9361 W", URL, False, False),
    (GOOD.replace("W", "E"), "21.0458 N, 103.9361 E", URL, False, False),  # fuera del país
    (GOOD, "21.0458 N, 103.9361 W", "https://foro.example/a", False, False),
])
def test_every_answer_is_checked(claude, wanted, body, literal, url, pdf, valid):
    claude.answers = [_answer(url, body, literal, pdf=pdf)]
    s = ai.Settings("anthropic", "https://ia.example", "m", Decimal(1), Decimal(5), Decimal(5))
    reply = ai.browse(s, "a", "b", ["minera.example"], 1, 1)
    found = locate.found_in(reply, wanted, ["minera.example"])
    assert found == ({"x": (MEXICO, URL, GOOD)} if valid else {})
    # Un documento que no se abrió en esta respuesta no vale, aunque lo diga la IA.
    reply.opened.clear()
    assert locate.found_in(reply, wanted, ["minera.example"]) == {}


def test_it_stops_at_the_limit_and_explains_errors(  # noqa: F811
    client, session, user, claude, lost, monkeypatch,  # noqa: F811
):
    _follow(session, user, lost[0])
    _login(client)
    claude.answers = [httpx.Response(401)]
    assert "rechazó la clave" in client.post("/ubicaciones/buscar").text
    assert session.scalars(select(ProjectPlace)).all() == []
    monkeypatch.setenv("AI_MAX_USD", "1")
    page = client.post("/ubicaciones/buscar").text
    assert "gasto máximo" in page and len(claude.sent) == 1


def test_a_cut_answer_is_told_and_can_be_repeated(  # noqa: F811
    client, session, user, claude, lost,  # noqa: F811
):
    _follow(session, user, lost[0])
    _login(client)
    url = f"https://www.{lost[0].sites[0]}/a"
    cut = _answer(url, "Texto", "21.0458 N, 103.9361 W").json() | {"stop_reason": "max_tokens"}
    claude.answers = [httpx.Response(200, json=cut)] * 9
    page = client.post("/ubicaciones/buscar").text
    assert "La respuesta se cortó" in page and "la frase no está en el documento" in page
    assert "Documentos abiertos: 1" in page and "Buscar lo que falta" in page
    assert session.scalars(select(ProjectPlace)).all() == []
    claude.answers = [_reply([_text("Nada.")])] * 9
    assert "No se abrió ningún documento" in client.post("/ubicaciones/buscar").text
    claude.answers = [_answer(url, "Texto", "-")] * 9
    page = client.post("/ubicaciones/buscar").text
    sent = len(claude.sent)
    assert "Buscar otra vez" in page and "Buscar lo que falta" not in page
    client.post("/ubicaciones/buscar", data={"otra": "1"})
    assert len(claude.sent) > sent


def test_one_failure_does_not_stop_the_other_companies(  # noqa: F811
    session, user, claude, lost, monkeypatch,  # noqa: F811
):
    _follow(session, user, lost[0])
    other = next(c for c in companies.catalog().values() if c.sites and c.key != lost[0].key
                 and 0 < len(c.projects) <= locate.MOST)
    _follow(session, user, other)
    found = locate.targets(session, user, set())
    calls = []

    def one(session, user, target, wants, *rest):
        calls.append(target.name)
        now = locate.last(session, user).summary
        assert now["running"] and now["now"] == target.name
        if len(calls) == 1:
            raise ai.AIError("Se cortó la conexión con ia.example.", uncertain=True)
        return {"name": target.name, "asked": len(wants), "found": 0, "facts": 2, "opened": 1,
                "cut": False, "lost": {}, "problem": ""}, Decimal("0.1")

    monkeypatch.setattr(locate, "_one", one)
    s = ai.Settings("anthropic", "https://ia.example", "m", Decimal(1), Decimal(5), Decimal(5))
    locate.run(session, user, [(t, t.wants()) for t in found], s)
    done = locate.last(session, user).summary
    assert len(calls) == done["total"] >= 2 and done["facts"] == 2 * (len(calls) - 1)
    assert done["error"] == "" and not done["running"] and done["left"] > 0


def test_what_was_not_found_waits_unless_asked_again(session, user, lost):
    company, project = lost
    _follow(session, user, company)
    locate.save(session, user.id, company.key, project, None, companies.AI)
    session.commit()
    [target] = locate.targets(session, user, set())
    today = date.today()
    def asked(day):
        return {w.project.key for w in target.wants(day) if findings.PLACE in w.what}

    assert project.key in {p.key for p in target.missing} & asked(None)
    assert project.key not in asked(today)
    assert project.key in asked(today + timedelta(days=91))


def test_needs_the_ai_and_an_own_company(client, session, user, lost):  # noqa: F811
    _follow(session, user, lost[0])
    session.add(Instrument(
        user_id=user.id, symbol="SOLD", currency="CAD", asset_class="STK", name="Vendida"))
    session.add(User(email="b@example.com", password_hash="x"))
    session.commit()
    _login(client)
    assert "Es opcional" in client.get("/ubicaciones").text
    assert "conectar Claude" in client.post("/ubicaciones/buscar").text
    assert client.get("/ubicaciones?compania=cameco").status_code == 404
    assert [t.key for t in locate.targets(session, user, set())] == [lost[0].key]
