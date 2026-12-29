"""Reunir la información oficial, con un proveedor simulado: ninguna prueba sale a Internet."""

import json
import re
from datetime import date
from decimal import Decimal

import httpx
import pytest
from sqlalchemy import select

from cartera import agents, ai, companies, gather, studies, valuation
from cartera.models import Analysis, AnalysisSource

from .test_agents import (  # noqa: F401
    ANSWERS,
    FORM,
    FRONT,
    KEY,
    REPORT,
    UNKNOWN,
    connected,
    provider,
    wait,
)
from .test_studies import NEWS, _answers, _latest, _news
from .test_valuation import OIL
from .test_web import _login, client  # noqa: F401

SITE = "cameco.com"
STUDY, REPORT_PDF = f"https://www.{SITE}/estudio", f"https://www.{SITE}/cuentas.pdf"
QUOTE = "Las reservas son de 120 millones de toneladas."
ORDER = {"clave": "cameco", "precio": "5", "divisa": "CAD", "buscar": "1", "enviar": "1"}
LISTED = f"""He encontrado esto:
DOC | {STUDY} | 2026-11-03 | Estudio de viabilidad
DOC | {REPORT_PDF} | sin fecha | Cuentas
DOC | https://foro.example/rumor | 2026-11-03 | Rumor
FALTA | Contrato de ácido"""


@pytest.fixture
def claude(connected, provider, monkeypatch):  # noqa: F811
    monkeypatch.setenv("AI_PROVIDER", "anthropic")
    provider.company = _agent(UNKNOWN)
    provider.brief = _agent(FRONT)


def _reply(blocks, reason="end_turn", **usage):
    return httpx.Response(200, json={
        "stop_reason": reason, "content": blocks,
        "usage": {"input_tokens": 1000, "output_tokens": 100, **usage},
    })


def _text(text, citations=None):
    return {"type": "text", "text": text, "citations": citations}


def _agent(answer):
    return _reply([_text(json.dumps(answer))])


def _page(quote=QUOTE, body=QUOTE + " Más texto."):
    return _reply([
        {"type": "server_tool_use", "id": "1", "name": "web_fetch", "input": {"url": STUDY}},
        {"type": "web_fetch_tool_result", "tool_use_id": "1", "content": {
            "type": "web_fetch_result", "url": STUDY, "content": {
                "type": "document", "source": {"type": "text", "data": body}}}},
        _text("Resumen del modelo que no se guarda.", [
            {"type": "char_location", "cited_text": quote, "start_char_index": 0}]),
    ])


def _pdf():
    return _reply([_text("Caja.", [
        {"type": "page_location", "cited_text": "Cash of 90 million", "start_page_number": 7}])])


def _found(text=LISTED):
    return _reply([_text(text)], server_tool_use={"web_search_requests": 3})


TEAM = [_agent(ANSWERS[r.key]) for r in agents.ROLES]
OIL_SCENARIO = {
    k: [float(n) for n in v.split(";")] if k in valuation.LISTS else float(v)
    for k, v in OIL.items() if k not in ("share_price", "fx")
} | {"spread": 40.0, "exercise": 0.0, **{k: [0.0] for pair in valuation.HEDGES for k in pair}}
PRODUCES = {"estado": "produce", "detalle": "Vende gas.", "cifras": []}
NO_PLAN = {
    "rate": [], "drilling": [], "cost": [], "probabilidad": 0.0, "multiplo": 0.0, "motivo": "",
    "cifras": [],
}
OIL_TEAM = [
    _agent({
        **{k: v for k, v in ANSWERS[r.key].items() if k != "metal"}, "plan": NO_PLAN,
        **dict.fromkeys(agents.SCENARIOS, OIL_SCENARIO),
    })
    if r.key == "valoracion" else _agent(
        {**REPORT, "prospecciones": [], "produccion": PRODUCES} if r.key == "geologia"
        else ANSWERS[r.key])
    for r in agents.ROLES
]


def test_one_click_gathers_and_analyses(client, session, provider, claude, wait):  # noqa: F811
    _login(client)
    provider.answers = [_found(), _page(), _pdf(), *TEAM]
    page = client.post("/analisis", data=ORDER).text
    a = _latest(session)
    assert a.status == agents.DONE and a.error is None
    study, accounts = agents.sources_of(session, a)
    assert (study.body, study.url, study.dated) == (QUOTE, STUDY, date(2026, 11, 3))
    assert accounts.body == "[Página 7] Cash of 90 million" and accounts.dated is None
    assert "Contrato de ácido" in page and "2 documentos leídos" in page
    assert "Resumen del modelo" not in page
    # Los agentes trabajan sin herramientas y solo con las citas.
    for call in provider.sent[3:]:
        assert "tools" not in call["body"] and QUOTE in json.dumps(
            call["body"], ensure_ascii=False)
    # El coste cuenta las búsquedas, a 0,01 USD.
    assert a.cost > Decimal("0.03")


def test_agents_share_what_the_provider_keeps_in_cache(  # noqa: F811
    client, session, provider, claude, wait  # noqa: F811
):
    _login(client)
    bad = _reply([_text("No puedo.")])
    provider.answers = [_found(), _page(), _pdf(), TEAM[0], bad, *TEAM[1:]]
    client.post("/analisis", data=ORDER)
    assert _latest(session).status == agents.DONE
    search, *reads = [c["body"] for c in provider.sent[:3]]
    assert "cache_control" in search and not any("cache_control" in r for r in reads)
    team = [c["body"] for c in provider.sent[3:]] + [provider.companies[0]["body"]]
    # Cambiar el esquema borra la caché: solo se impone al repetir una respuesta que no valía.
    assert [n for n, b in enumerate(team) if "output_config" in b] == [2]
    assert len({json.dumps(b["system"]) for b in team}) == 1
    # Todos menos el primero reciben delante las mismas cifras, y los dos últimos, lo demás.
    asked = [b["messages"][0]["content"] for b in team[1:]]
    assert len({a[0]["text"] for a in asked}) == 1 and all(a[0]["cache_control"] for a in asked)
    critic, auditor = asked[-3], asked[-2]
    assert critic[:2] == auditor[:2] and len(critic) == len(auditor) == 3
    assert "Es cara." in auditor[2]["text"] and "Es cara." not in critic[2]["text"]


def test_it_only_browses_official_sites(client, session, provider, claude, wait):  # noqa: F811
    _login(client)
    provider.answers = [_found(), _page(), _pdf(), *TEAM]
    client.post("/analisis", data=ORDER)
    assert {c["url"] for c in provider.sent} == {"https://ia.example/v1/messages"}
    for call in provider.sent[:3]:
        body = call["body"]
        assert body["model"] == ai.SEARCH_MODEL
        for tool in body["tools"]:
            # Al leer se añaden los alojamientos de archivos; al buscar, no.
            extra = [] if call is provider.sent[0] else list(gather.FILES)
            assert tool["allowed_domains"] == [SITE, "sec.gov", *extra]
            assert tool["allowed_callers"] == ["direct"]
        text = json.dumps(body, ensure_ascii=False)
        assert "foro.example" not in text and KEY not in text
        assert "ana@example.com" not in text and '"5"' not in text


def test_invented_quotes_are_not_kept(client, session, provider, claude, wait):  # noqa: F811
    _login(client)
    only = f"DOC | {STUDY} | 2026-11-03 | Estudio"
    provider.answers = [_found(only), _page(quote="Las reservas son de 999 millones.")]
    page = client.post("/analisis", data=ORDER).text
    assert "no se pudo leer ninguno" in page and len(provider.sent) == 2
    assert "no dio ningún fragmento" in page
    assert session.scalars(select(AnalysisSource)).all() == []


def test_it_continues_without_repeating(client, session, provider, claude, wait):  # noqa: F811
    _login(client)
    provider.answers = [_found(), _page(), httpx.Response(401)]
    assert "rechazó la clave" in client.post("/analisis", data=ORDER).text
    a = _latest(session)
    assert len(agents.sources_of(session, a)) == 1
    provider.answers = [_pdf(), *TEAM]
    client.post(f"/analisis/{a.id}/enviar")
    session.expire_all()
    assert a.status == agents.DONE and len(agents.sources_of(session, a)) == 2


def test_paused_turns_are_resumed(provider):  # noqa: F811
    s = ai.Settings("anthropic", "https://ia.example", "m", Decimal(1), Decimal(5), Decimal(5))
    first = [{"type": "server_tool_use", "id": "1", "name": "web_search", "input": {}}]
    provider.answers = [_reply(first, "pause_turn"), _found("hecho")]
    out = ai.browse(s, "a", "b", [SITE], 2, 1)
    assert out.text == "hecho" and out.tokens_in == 2000
    assert provider.sent[1]["body"]["messages"][1] == {"role": "assistant", "content": first}


def test_refused_searches_are_explained(provider):  # noqa: F811
    s = ai.Settings("anthropic", "https://ia.example", "m", Decimal(1), Decimal(5), Decimal(5))
    provider.answers = [httpx.Response(400, text=KEY)]
    with pytest.raises(ai.AIError, match="búsqueda web") as error:
        ai.browse(s, "a", "b", [SITE], 2, 1)
    assert KEY not in str(error.value)


def test_reading_stops_before_the_limit(
    client, session, provider, claude, wait, monkeypatch,  # noqa: F811
):
    monkeypatch.setenv("AI_MAX_USD", "3")  # leer un documento enorme podría costar 2,66
    _login(client)
    provider.answers = [_found()]
    page = client.post("/analisis", data=ORDER).text
    assert len(provider.sent) == 1 and "para no pasar del gasto máximo" in page


def _blocked(code="url_not_allowed"):
    return _reply([{"type": "web_fetch_tool_result", "tool_use_id": "1", "content": {
        "type": "web_fetch_tool_result_error", "error_code": code}}])


def test_a_failed_search_says_why_and_can_be_repeated(
    client, session, provider, claude, wait,  # noqa: F811
):
    _login(client)
    provider.answers = [_found(), _blocked(), _blocked("content_too_large")]
    page = client.post("/analisis", data=ORDER).text
    for text in ("no se pudo leer ninguno", "guarda el archivo en otro dominio",
                 "demasiado grande", "foro.example", "fuera de la web oficial",
                 "Contrato de ácido", "Buscar otra vez"):
        assert text in page
    assert "Continuar" not in page  # daría el mismo error
    a = _latest(session)
    spent = a.cost
    provider.answers = [_found(), _page(), _pdf(), *TEAM]
    client.post(f"/analisis/{a.id}/buscar")
    session.expire_all()
    assert a.status == agents.DONE and a.cost > spent
    # Con documentos leídos ya no se repite.
    client.post(f"/analisis/{a.id}/buscar")
    assert provider.answers == []


def test_files_hosted_elsewhere_need_a_link_from_the_official_site():
    linked = "https://empresa.squarespace.com/s/informe.pdf"
    text = f"DOC | {linked} | x | Informe\nDOC | https://otra.squarespace.com/a | x | Ajeno"
    found, rejected, _ = gather.read_list(text, [SITE], set(), f"[Informe]({linked})")
    assert [d["url"] for d in found] == [linked]
    assert [d["titulo"] for d in rejected] == ["Ajeno"]


def test_it_stops_before_reading_when_it_is_not_a_miner(
    client, session, provider, claude, wait,  # noqa: F811
):
    _login(client)
    form = {**ORDER, "clave": "", "compania": "Eléctrica Ficticia", "web": SITE}
    provider.answers = [_found("SECTOR | otro\n" + LISTED)]
    page = client.post("/analisis", data=form).text
    assert "No parece una compañía minera" in page and len(provider.sent) == 1
    assert "Continuar" in page and "Todavía sin leer" in page
    a = _latest(session)
    provider.answers = [_page(), _pdf(), *TEAM]
    client.post(f"/analisis/{a.id}/enviar")
    session.expire_all()
    assert a.status == agents.DONE
    # Una minera sigue sin parar.
    provider.answers = [_found("SECTOR | minería\n" + LISTED), _page(), _pdf(), *TEAM]
    client.post("/analisis", data=form)
    assert _latest(session).status == agents.DONE


def test_an_oil_company_has_its_own_team_and_accounts(
    client, session, provider, claude, wait,  # noqa: F811
):
    _login(client)
    form = {**ORDER, "clave": "", "compania": "Petrolera Ficticia", "web": SITE}
    provider.answers = [_found("SECTOR | Petróleo y gas\n" + LISTED), _page(), _pdf(), *OIL_TEAM]
    provider.brief = _agent(FRONT)
    page = client.post("/analisis", data=form).text
    a = _latest(session)
    assert a.status == agents.DONE and agents.is_oil(a.steps)
    sent = [json.dumps(c["body"], ensure_ascii=False) for c in provider.sent]
    assert "reservas probadas" in sent[1] and "ingeniero de yacimientos" in sent[4]
    assert "compañía de petróleo y gas" in sent[4] and "minera" not in "".join(sent[3:])
    assert "de una petrolera" in str(provider.briefs[0]["body"])
    assert "Los yacimientos y las reservas" in page and "Precio por barril equivalente" in page
    assert "Coste de abandonar los pozos" in page and "Precio del metal" not in page
    assert "Años de producción" in page
    moved = client.get(f"/analisis/{a.id}/curva?metal=60&impuesto=0")
    assert moved.status_code == 200 and "barril equivalente" in moved.text
    typed = client.get(f"/analisis/{a.id}?decline=90").text
    assert "Volver a lo propuesto" in typed
    # La actualización sigue siendo de una petrolera.
    client.post(f"/analisis/{a.id}/actualizar", data={"precio": "6", "buscar": "1"})
    assert agents.is_oil(_latest(session).steps)


def test_documents_say_the_business_when_the_search_does_not():
    def fuels(body, **changes):
        a = Analysis(company="X", company_key="", steps={}, **changes)
        return gather.fuels(a, [AnalysisSource(title="", url="", body=body, carried=False)])

    assert fuels("Production of 20,000 boe/d from 40 wells. Costs of 14 per boe, 60 per bbl. " * 3)
    assert not fuels("The mine processed ore at 2 g/t and sold 90 koz of gold, 12 wells. " * 3)
    assert not fuels("Nada que ver.")
    # De las del catálogo ya se sabe.
    a = Analysis(company="Suncor", company_key="suncor-energy", steps={})
    assert gather.fuels(a, [])
    assert not gather.fuels(Analysis(company="X", company_key="hudbay-minerals", steps={}), [])


def test_update_looks_only_for_news(client, session, provider, claude, wait):  # noqa: F811
    _login(client)
    provider.answers = [_found(f"DOC | {STUDY} | 2026-11-03 | Estudio"), _page(), *TEAM]
    client.post("/analisis", data=ORDER)
    first = _latest(session)
    page = client.post(f"/analisis/{first.id}/actualizar", data={"precio": "6", "buscar": "1"}).text
    a = _latest(session)
    assert a.id != first.id and "Se buscará" in page and len(provider.sent) == 9
    # Sin novedades no se gasta en los agentes.
    provider.answers = [_found("Nada nuevo.")]
    assert "No se han encontrado documentos nuevos" in client.post(f"/analisis/{a.id}/enviar").text
    asked = json.dumps(provider.sent[-1]["body"], ensure_ascii=False)
    assert first.created_at.date().isoformat() in asked and STUDY in asked
    # Con novedades sigue el camino normal.
    client.post(f"/analisis/{a.id}/borrar")
    client.post(f"/analisis/{first.id}/actualizar", data={"precio": "6", "buscar": "1"})
    a = _latest(session)
    news = f"https://www.{SITE}/novedad"
    provider.answers = [
        _found(f"DOC | {news} | 2026-12-20 | Novedad"), _page(NEWS, NEWS),
        *(_reply([_text(x)]) for x in _answers(_news(), ANSWERS["geologia"], ANSWERS["finanzas"],
                                               ANSWERS["riesgos"])),
    ]
    client.post(f"/analisis/{a.id}/enviar")
    session.expire_all()
    assert a.status == agents.DONE and a.steps["datos"]["sustituidas"]


def test_other_companies_need_their_official_site(client, session, claude, wait):  # noqa: F811
    _login(client)
    form = {**ORDER, "clave": "", "compania": "Minera Ficticia"}
    for site in ("", "sedarplus.ca", "https://www.asx.com.au/x", "localhost", "10.0.0.1"):
        page = client.post("/analisis", data={**form, "web": site}).text
        assert "Escribe la web oficial" in page
    assert _latest(session) is None
    client.post("/analisis", data={**form, "web": "https://www.ficticia.com.au/ir", "enviar": ""})
    assert _latest(session).steps["encargo"]["sitios"] == ["ficticia.com.au"]


@pytest.mark.parametrize("url, good", [
    ("https://www.cameco.com/a.pdf", True), ("https://sec.gov/x", True),
    ("http://www.cameco.com/a", False), ("https://cameco.com.malo.example/a", False),
    ("https://malocameco.com/a", False), ("https://u:p@cameco.com/a", False),
    ("https://www.cameco.com/" + "a" * 250, False), ("https://[mal", False),
])
def test_addresses_are_checked(url, good):
    assert gather.allowed(url, [SITE, "sec.gov"]) is good


def test_every_company_has_its_site():
    for company in companies.catalog().values():
        assert company.sites, company.key
        assert not set(company.sites) & companies.NO_ROBOTS


@pytest.mark.parametrize("model, expected", [
    ("", ai.SEARCH_MODEL), ("no", None), ("modelo-1", "modelo-1"),
])
def test_search_model(claude, monkeypatch, user, model, expected):
    monkeypatch.setenv("AI_SEARCH_MODEL", model)
    found = ai.searcher(ai.settings_for(user))
    assert (found.model if found else None) == expected


def test_other_providers_do_not_search(connected, user):  # noqa: F811
    assert ai.searcher(ai.settings_for(user)) is None


# --- Buscador y portada ---


def test_finder(client, session, connected):  # noqa: F811
    _login(client)
    page = client.get("/analisis").text
    assert 'role="combobox"' in page and '"cameco"' in page and 'name="precio"' not in page
    assert "/analisis?clave=cameco" in client.get("/analisis?buscar=CCO").text
    assert "/analisis?clave=cameco" in client.get("/analisis?buscar=came").text
    assert "no está en el catálogo" in client.get("/analisis?buscar=zzzz").text


def test_summary_orders_the_highlights():
    claim = {"tipo": "hecho", "cifras": ["C1"], "sin_respaldo": False}
    report = {"afirmaciones": [{**claim, "texto": "Bueno", "efecto": "a favor"},
                               {**claim, "texto": "Malo", "efecto": "en contra"},
                               {**claim, "texto": "Antiguo"}],
              "cambiaria_de_opinion": ["Señal"]}
    a = Analysis(share_price=Decimal(5), fx=Decimal("1.28"), steps={
        **{k: report for k in ("geologia", "finanzas", "riesgos")},
        "datos": {"faltan": ["Dato"]}, "fuentes": {"faltan": ["Dato", "Otro"]},
        "valoracion": ANSWERS["valoracion"],
        "contrario": {**ANSWERS["contrario"], "golpes": [{"titulo": "Golpe", "cifras": []}]},
    })
    top = studies.summary(a)
    assert [p.title for p in top.bad][:2] == ["Golpe", "Malo"]
    assert top.good[0].title == "Bueno" and "Antiguo" not in str(top)
    assert [p.title for p in top.missing] == ["Dato", "Otro"] and top.watch[0].title == "Señal"
    assert top.gap > 1 and top.scale["precio"] < top.scale["base"]
    assert studies.summary(Analysis(steps={})) is None


def test_highlights_do_not_depend_on_colour(client):  # noqa: F811
    _login(client)
    page = client.get("/analisis/ejemplo").text
    for name in ("A favor", "En contra", "Lo que falta por saber"):
        assert f"<h2>{name}</h2>" in page
    # Cada signo tiene su dibujo, no solo su color.
    drawings = dict(re.findall(r'r-mark (\w+)".*?/>(<path[^>]*>)', page))
    assert {"pro", "con", "eye", "gap"} <= set(drawings)
    assert len(set(drawings.values())) == len(drawings)
    assert FORM["compania"] not in page
