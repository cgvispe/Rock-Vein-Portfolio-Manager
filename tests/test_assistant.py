"""El asistente de ayuda: qué sale del equipo, qué no, y qué se hace con la respuesta."""

import json
from dataclasses import replace
from decimal import Decimal

import httpx
import pytest
from sqlalchemy import select

from cartera import agents, assistant, refresh, usage, web
from cartera.models import AiCall, Analysis

from .conftest import FLEX
from .test_agents import KEY, connected, provider  # noqa: F401
from .test_versus import second  # noqa: F401
from .test_web import _login, client  # noqa: F401

EXAMPLE = "/analisis/ejemplo"


def _answer(text="Pulsa «Actualizar».", screens=("/",)):
    return json.dumps({"respuesta": text, "pantallas": list(screens)})


def _ask(client, text="¿Cómo actualizo?", **more):  # noqa: F811
    return client.post("/ayuda", json={"pregunta": text, "pantalla": "/", "ia": "1", **more})


def _sent(provider, i=-1):  # noqa: F811
    return json.dumps(provider.sent[i]["body"], ensure_ascii=False)


def test_needs_login_and_same_origin(client):  # noqa: F811
    assert client.get("/ayuda", follow_redirects=False).headers["location"] == "/entrar"
    assert _ask(client).url.path == "/entrar"
    _login(client)
    refused = client.post("/ayuda", json={"pregunta": "x"}, headers={"origin": "https://malo.example"})
    assert refused.status_code == 403


def test_off_without_connection(client, provider):  # noqa: F811
    _login(client)
    assert client.get("/ayuda").json() == {"activa": False, "problema": ""}
    assert _ask(client).status_code == 400
    assert provider.sent == []


def test_opening_the_panel_sends_nothing(client, provider, connected):  # noqa: F811
    _login(client)
    state = client.get("/ayuda", params={"pantalla": EXAMPLE}).json()
    assert [(x["ia"], x["servidor"]) for x in state["ias"]] == [("1", "ia.example")]
    assert state["compania"]
    assert provider.sent == []


def test_portfolio_never_leaves(client, session, provider, connected):  # noqa: F811
    _login(client)
    client.post("/importar/flex", files={"archivo": ("i.xml", FLEX)})
    provider.answers = [_answer(), _answer()]
    inst = session.scalars(select(web.Instrument)).first()
    _ask(client, pantalla=f"/compania/{inst.id}", incluir=True)
    _ask(client, pantalla="/ficha/cameco", incluir=True)
    for i in range(2):
        sent = _sent(provider, i)
        # Lo fijo es público: orden y guía. Lo demás es la pregunta y el nombre de la pantalla.
        assert provider.sent[i]["body"]["instructions"] == assistant.build(
            assistant.Question(pregunta=""), None).system
        assert provider.sent[i]["body"]["input"] == (
            f"Pantalla abierta: {('Cartera', 'Screener')[i]}\n\nPregunta: ¿Cómo actualizo?")
        assert inst.symbol not in sent and "ana@example.com" not in sent and KEY not in sent
    assert provider.sent[0]["body"]["store"] is False


def test_analysis_goes_only_if_included(client, session, provider, connected):  # noqa: F811
    _login(client)
    provider.answers = [_answer()]
    name = client.get("/ayuda", params={"pantalla": EXAMPLE}).json()["compania"]
    first = _ask(client, pantalla=EXAMPLE, incluir=False).json()
    assert name not in _sent(provider) and first["dudas"] == []
    # El proveedor de mentira aparta lo que lleva una portada, como la de este análisis.
    provider.brief = _answer("Vale 987654 porque sí.")
    found = _ask(client, pantalla=EXAMPLE, incluir=True).json()
    assert name in provider.briefs[0]["body"]["instructions"]
    assert found["dudas"] == ["987654"]
    # Una cifra inventada no pasa a ser buena por repetirla.
    again = _ask(client, pantalla=EXAMPLE, incluir=True, antes=[
        {"pregunta": "¿Cuánto?", "respuesta": found["respuesta"]}]).json()
    assert again["dudas"] == ["987654"]
    assert found["respuesta"] in provider.briefs[1]["body"]["input"]


def test_only_the_numbers_of_the_criteria_leave():
    a = Analysis(company="Ficticia", currency="USD", share_price=Decimal(1),
                 fx=Decimal(1), steps={
        "criterios": {"descuento": "9", "prudencia": "alta", "instrucciones": "Mi nota privada"}})
    seen = assistant.study(a, [])
    assert seen["supuestos_fijados_por_la_persona"] == {"rentabilidad_exigida_%": "9"}
    assert "Mi nota privada" not in json.dumps(seen, ensure_ascii=False)


def test_unfinished_analysis_is_not_offered(client, session, user, connected):  # noqa: F811
    a = Analysis(
        user_id=user.id, company="A medias", share_price=1, currency="CAD", fx=1,
        status=agents.DRAFT, provider="", model="", steps={},
    )
    session.add(a)
    session.commit()
    _login(client)
    state = client.get("/ayuda", params={"pantalla": f"/analisis/{a.id}"}).json()
    assert state["activa"] and state["compania"] is None


@pytest.mark.parametrize("text", [
    "Mi correo es Ana@Example.com", f"No funciona {KEY}", "Mi cuenta es U0000001",
])
def test_private_data_typed_by_mistake_is_stopped(
    client, session, user, provider, connected, text,  # noqa: F811
):
    session.add(web.Account(user_id=user.id, name="IB", kind="ibkr", external_ref="U0000001"))
    session.commit()
    _login(client)
    response = _ask(client, text)
    assert response.status_code == 400 and "No se ha enviado" in response.json()["error"]
    assert _ask(client, antes=[{"pregunta": text, "respuesta": ""}]).status_code == 400
    assert provider.sent == []
    assert text not in response.text


def test_only_known_screens_are_linked(client, session, provider, connected):  # noqa: F811
    _login(client)
    provider.answers = [_answer(screens=("https://malo.example", "/ajustes", "/", "/salir"))]
    found = _ask(client).json()
    assert found["pantallas"] == [{"ir": "/ajustes", "nombre": "Ajustes"}]
    call = session.scalars(select(AiCall)).one()
    assert call.step == usage.HELP and call.tokens_in == 1000 and call.analysis_id is None
    assert "Preguntas al asistente" in client.get("/ajustes").text


def test_limits(client, session, provider, connected, monkeypatch):  # noqa: F811
    _login(client)
    assert _ask(client, "  ").status_code == 400
    assert _ask(client, "x" * 1001).status_code == 422
    turn = {"pregunta": "a", "respuesta": "b"}
    assert _ask(client, antes=[turn] * 5).status_code == 422
    lock = refresh.acquire(assistant.LOCK)
    assert "otra pregunta" in _ask(client).json()["error"]
    refresh.release(lock, assistant.LOCK)
    monkeypatch.setenv("AI_MAX_USD", "0.001")
    assert "AI_MAX_USD" in _ask(client).json()["error"]
    assert provider.sent == []


def test_bad_answers_are_charged_and_explained(
    client, session, provider, connected,  # noqa: F811
):
    _login(client)
    provider.answers = ["no es JSON", httpx.ReadTimeout("x"), httpx.Response(401, text="x")]
    assert "respuesta válida" in _ask(client).json()["error"]
    assert _ask(client).status_code == 400
    assert "clave" in _ask(client).json()["error"]
    calls = session.scalars(select(AiCall).order_by(AiCall.id)).all()
    assert [c.uncertain for c in calls] == [False, True]


def test_uses_the_reading_model_with_claude(monkeypatch, user, connected):  # noqa: F811
    monkeypatch.setenv("AI_PROVIDER", "anthropic")
    first = web.ai.settings_for(user)
    found = assistant.choices(first, {"2": replace(first, model=web.ai.SEARCH_MODEL)})
    assert [(k, s.model) for k, s in found.items()] == [
        ("lectura", web.ai.SEARCH_MODEL), ("1", "modelo-1")]  # sin repetir el mismo modelo
    assert {s.output for s in found.values()} == {assistant.MAX_OUTPUT}
    # Un modelo de lectura sin precio no deja la aplicación sin páginas.
    monkeypatch.setenv("AI_SEARCH_MODEL", "otro-sin-precio")
    assert list(assistant.choices(first, {})) == ["1"]


def test_the_question_goes_only_to_the_chosen_ai(client, provider, second):  # noqa: F811
    _login(client)
    assert [x["ia"] for x in client.get("/ayuda").json()["ias"]] == ["1", "2"]
    provider.answers = [_answer()]
    assert _ask(client, ia="2").json()["modelo"] == "GPT 6.2 Sol"
    assert provider.sent[0]["url"].startswith("https://otra.example/")
    assert provider.sent[0]["body"]["model"] == "gpt-6.2-sol"
    # Si la elegida se quita, no se manda a otra sin decirlo.
    for gone in ("3", ""):
        assert "no está conectada" in _ask(client, ia=gone).json()["error"]
    assert len(provider.sent) == 1


def test_a_second_ai_is_enough_to_wake_the_rock(client, monkeypatch, second):  # noqa: F811
    _login(client)
    assert 'class="ask-open"' in client.get("/mercado").text
    monkeypatch.setenv("AI_PROVIDER", "")
    assert [x["ia"] for x in client.get("/ayuda").json()["ias"]] == ["2"]
    assert 'class="ask-open"' in client.get("/mercado").text
    monkeypatch.setenv("AI2_PROVIDER", "")
    assert 'class="ask-open off"' in client.get("/mercado").text


def test_the_guide_follows_the_language_of_the_screens(client, provider, connected):  # noqa: F811
    _login(client)
    provider.answers = [_answer(), _answer()]
    _ask(client)
    client.post("/ajustes", data={"idioma": "en", "analisis": ""})
    _ask(client)
    assert "## Cartera (/)" in _sent(provider, 0) and "## Portfolio (/)" in _sent(provider, 1)
