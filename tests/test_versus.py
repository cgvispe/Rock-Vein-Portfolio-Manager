"""Otras IA, el mismo análisis repetido con ellas y la comparación de sus resultados."""

import json
import re
from decimal import Decimal

import pytest
from sqlalchemy import select

from cartera import agents, ai, connections, studies, versus
from cartera.models import Analysis, AnalysisSource, User

from .test_agents import ANSWERS, KEY, connected, provider, wait  # noqa: F401
from .test_studies import NEW, OLD_OPINION, OLD_VERDICT, _done, _latest, _revised
from .test_web import _login, client  # noqa: F401

OTHER_KEY = "clave-de-la-segunda"
SECOND = {
    "AI2_PROVIDER": "openai", "AI2_URL": "https://otra.example", "AI2_MODEL": "gpt-6.2-sol",
    "AI2_KEY": OTHER_KEY, "AI2_USER_EMAIL": "ana@example.com", "AI2_PRICE_INPUT": "2",
    "AI2_PRICE_OUTPUT": "10",
}


@pytest.fixture
def second(monkeypatch, connected):  # noqa: F811
    for name, value in SECOND.items():
        monkeypatch.setenv(name, value)


def _ask(client, session, provider, a, slot="2", valuation=None):  # noqa: F811
    provider.answers = [json.dumps(
        valuation if valuation and r.key == "valoracion" else ANSWERS[r.key]
    ) for r in agents.ROLES]
    page = client.post(f"/analisis/{a.id}/otra-ia", data={"ia": slot}).text
    b = _latest(session)
    return b, page


@pytest.mark.parametrize("model, name", [
    ("claude-opus-5-6", "Claude Opus 5.6"), ("claude-haiku-5-5-20261001", "Claude Haiku 5.5"),
    ("gemini-3.1-pro-preview", "Gemini 3.1 Pro Preview"), ("gpt-6.2-sol", "GPT 6.2 Sol"),
    ("llama3:70b", "llama3:70b"),
])
def test_model_names(model, name):
    assert ai.model_name(model) == name


@pytest.mark.parametrize("name, shown", [
    ("GOLD EXAMPLE LTD", "Gold Example Ltd"), ("minera ficticia", "Minera Ficticia"),
    ("Minera del Sur", "Minera del Sur"), ("BHP", "BHP"), ("COBRE DEL NORTE", "Cobre del Norte"),
    ("ACME PLC", "Acme PLC"),
])
def test_names_are_readable(name, shown):
    assert versus.title(name) == shown


def test_the_main_key_only_goes_to_its_own_address(monkeypatch, second):
    user = User(email="ana@example.com")
    monkeypatch.delenv("AI2_KEY")
    assert ai.others(user) == {}  # otra dirección: hace falta su clave
    monkeypatch.setenv("AI2_URL", "https://ia.example")
    assert ai.others(user)["2"].key == KEY
    assert ai.others(User(email="luis@example.com")) == {}


def test_a_saved_key_does_not_follow_a_new_address(second):
    user = User(email="ana@example.com")
    typed = {k: v for k, v in SECOND.items() if k not in ("AI2_KEY", "AI2_USER_EMAIL")}
    service = connections.another("2")
    assert connections.change(service, typed, user)["AI2_KEY"] == OTHER_KEY
    with pytest.raises(connections.ConnectionProblem, match="cambiado la dirección"):
        connections.change(service, {**typed, "AI2_URL": "https://mala.example"}, user)


def test_another_ai_repeats_it_from_the_same_documents(
    client, session, provider, second, wait,  # noqa: F811
):
    a = _done(client, session, provider)
    a.steps = {**a.steps, "criterios": {"descuento": "12"}}
    session.commit()
    assert "GPT 6.2 Sol, unos" in client.get(f"/analisis/{a.id}").text
    b, page = _ask(client, session, provider, a)
    # Todavía no se ha enviado nada, y se dice a quién irá.
    assert provider.sent == [] and b.status == agents.DRAFT
    assert b.steps["criterios"] == {"descuento": "12"}  # los mismos ajustes
    assert "otra.example" in page and "gpt-6.2-sol" in page
    client.post(f"/analisis/{b.id}/enviar")
    session.expire_all()
    assert b.status == agents.DONE and b.model == "gpt-6.2-sol" and a.model == "modelo-1"
    assert (b.share_price, b.fx, b.currency) == (a.share_price, a.fx, a.currency)
    texts = [
        list(session.scalars(select(AnalysisSource.body).where(AnalysisSource.analysis_id == x.id)))
        for x in (a, b)
    ]
    assert texts[0] == texts[1]
    calls = [*provider.sent, *provider.briefs[1:]]
    assert all(c["url"].startswith("https://otra.example") for c in calls)
    assert all(OTHER_KEY in str(c["headers"]) for c in calls)
    # La segunda no ve lo que concluyó la primera ni quién lo pide.
    assert not any(x in str(c["body"]) for c in calls
                   for x in (OLD_OPINION, OLD_VERDICT, "ana@example.com"))


def test_an_analysis_does_not_change_ai_halfway(
    client, session, provider, second, wait, monkeypatch,  # noqa: F811
):
    a = _done(client, session, provider)
    b, _ = _ask(client, session, provider, a)
    monkeypatch.setenv("AI2_PROVIDER", "")
    client.post(f"/analisis/{b.id}/enviar")
    session.expire_all()
    assert provider.sent == [] and b.status == agents.DRAFT
    assert "no está conectada" in client.post(f"/analisis/{a.id}/otra-ia", data={"ia": "2"}).text


def test_compare(client, session, provider, second, wait):  # noqa: F811
    a = _done(client, session, provider)
    other = {k: v for k, v in _revised(tax=60, cash=1).items() if k != "cambios"}
    b, _ = _ask(client, session, provider, a, valuation=other)
    client.post(f"/analisis/{b.id}/enviar")
    session.expire_all()
    v = versus.build([a, b], {x.id: agents.sources_of(session, x) for x in (a, b)})
    assert v.notes == []  # mismos documentos, precio y día: solo cambia la IA
    first, other = v.entries
    assert first.base > other.base
    assert {r.name for r in v.rows} == {"Impuesto sobre el beneficio", "Caja menos deuda, hoy"}
    # Los efectos suman la diferencia, y el que más pesa va primero.
    effects = [r.effects[1] for r in v.rows]
    assert sum(effects) == pytest.approx(other.base - first.base)
    assert abs(effects[0]) >= abs(effects[1])
    provider.sent.clear()
    page = client.get(f"/analisis/comparar?a={a.id}").text  # con uno, elige el de la otra IA
    assert "modelo-1" in page and "GPT 6.2 Sol" in page and "Impuesto sobre el beneficio" in page
    listing = client.get("/analisis").text
    assert listing.count('role="columnheader">Compañía') == 1 and "GPT 6.2 Sol" in listing
    assert f"/analisis/comparar?a={b.id}" in listing
    # En inglés no queda nada en español, salvo lo que escribió la IA.
    client.post("/ajustes", data={"idioma": "en", "analisis": ""})
    page = client.get(f"/analisis/comparar?a={a.id}").text
    assert "Does not hold up" in page and "Does not hold up" in client.get("/analisis").text
    assert not re.search(r">(No resiste|Aprobado|Media)<", page)
    assert provider.sent == []


def test_an_old_analysis_is_repeated_without_todays_settings(
    client, session, provider, second, wait,  # noqa: F811
):
    a = _done(client, session, provider)
    a.steps = {k: v for k, v in a.steps.items() if k != "criterios"}  # antes de que existieran
    session.get_one(User, a.user_id).criteria = {"descuento": "12"}
    session.commit()
    b, page = _ask(client, session, provider, a)
    assert b.steps["criterios"] == {} and "Se hará sin ajustes propios" in page


def test_what_else_changes_is_said(client, session, provider, connected, wait):  # noqa: F811
    a = _done(client, session, provider)
    client.post(f"/analisis/{a.id}/entero")
    b = _latest(session)
    provider.answers = [json.dumps(ANSWERS[r.key]) for r in agents.ROLES]
    client.post(f"/analisis/{b.id}/enviar")
    session.expire_all()
    b.share_price = Decimal(9)
    b.steps = {**b.steps, "criterios": {"descuento": "12"}}
    session.commit()
    page = client.get(f"/analisis/comparar?a={b.id}&a={a.id}").text
    assert "No se hicieron con los mismos ajustes" in page
    assert "Todos son de la misma IA" in page and "cotización de partida no es la misma" in page


def test_the_last_agents_can_come_from_another_ai(
    client, session, provider, connected, wait, monkeypatch,  # noqa: F811
):
    a = _done(client, session, provider)
    monkeypatch.setenv("AI_MODEL", "modelo-2")
    provider.answers = [json.dumps(ANSWERS[k]) for k in studies.LAST["contrario"]]
    client.post(f"/analisis/{a.id}/repetir", data={"desde": "contrario"})
    b = _latest(session)
    assert versus.started_by(b) == "modelo-1" and versus.started_by(a) == ""
    page = client.get(f"/analisis/{b.id}").text
    assert "con los primeros agentes de modelo-1" in page


def test_an_update_keeps_its_ai(client, session, provider, second, wait):  # noqa: F811
    a = _done(client, session, provider)
    b, _ = _ask(client, session, provider, a)
    client.post(f"/analisis/{b.id}/enviar")
    client.post(f"/analisis/{b.id}/actualizar", data=NEW)
    c = _latest(session)
    assert c.id > b.id and c.steps["ia"] == "2"


def test_comparing_needs_two(client, session, provider, connected, wait):  # noqa: F811
    a = _done(client, session, provider)
    page = client.get(f"/analisis/comparar?a={a.id}").text
    assert "Hacen falta dos" in page and "/ajustes?abrir=nueva#nueva" in page
    _login(client)
    assert client.get("/analisis/comparar?a=999").status_code == 404
    assert session.scalars(select(Analysis)).one().id == a.id
