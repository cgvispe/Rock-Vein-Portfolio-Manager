"""Por qué rechaza una petición el proveedor, sin enseñar lo que cita su respuesta."""

from decimal import Decimal

import httpx
import pytest

from cartera import ai

from .test_agents import KEY

SECRET = f"{KEY} 1.234.567 acciones"


def _refusal(message, kind="invalid_request_error", status=400, **more):
    return httpx.Response(status, json={
        "type": "error", "error": {"type": kind, "message": f"{message} {SECRET}", **more}})


@pytest.fixture
def ask(monkeypatch):
    sent = []

    def run(*answers, prompt="b", **more):
        left = list(answers)
        monkeypatch.setattr(ai, "_pause", lambda seconds: None)
        monkeypatch.setattr(ai.httpx, "post", lambda url, headers, json, timeout: (
            sent.append(json), left.pop(0))[1])
        s = ai.Settings("anthropic", "https://ia.example", "m", *map(Decimal, (1, 5, 5)), KEY)
        return ai.ask(s, "a", prompt, {"type": "object"}, **more)

    run.sent = sent
    return run


@pytest.mark.parametrize("answer, words", [
    (_refusal("Your credit balance is too low to access the Anthropic API."), "no tiene saldo"),
    (_refusal("Payment", "billing_error", 402), "no tiene saldo"),
    (_refusal("You exceeded your quota", "x", 429, code="insufficient_quota"), "no tiene saldo"),
    (_refusal("You have reached your specified API usage limits."), "límite de gasto"),
    (_refusal("You have reached your specified workspace API usage limits."), "espacio de trabajo"),
    (_refusal("Stop", "rate_limit_error", 429,
              details={"error_code": "enforced_spend_limit_reached"}), "límite de gasto"),
    (_refusal("prompt is too long: 1200000 tokens > 1000000 maximum"), "demasiado largos"),
    (_refusal("model: m"), "modelo elegido"),
    (_refusal("Something else"), "no reconoce el motivo"),  # su mensaje trae la clave
    (httpx.Response(400, text=SECRET), "no reconoce el motivo"),
    (httpx.Response(400, json=[SECRET]), "no reconoce el motivo"),
])
def test_the_reason_is_told_without_quoting(ask, answer, words):
    with pytest.raises(ai.AIError, match=words) as error:
        ask(answer)
    assert KEY not in str(error.value) and "acciones" not in str(error.value)
    assert len(ask.sent) == 1  # sin saldo no se insiste


OK = httpx.Response(200, json={
    "stop_reason": "end_turn", "content": [{"type": "text", "text": "{}"}],
    "usage": {"input_tokens": 10, "output_tokens": 5}})


def test_an_unknown_reason_is_shown_unless_it_quotes(ask):
    def why(message, **more):
        with pytest.raises(ai.AIError) as error:
            ask(httpx.Response(400, json={"error": {"message": message}}), **more)
        return str(error.value)

    assert "dice: max_tokens: too large" in why("max_tokens: too large")
    assert why("Bad value 'la caja es de 90'").endswith("Bad value […]")
    long = "La compañía tiene noventa millones"
    assert "no reconoce" in why(f"Cannot read {long}", prompt=f"Texto. {long}.")
    assert "no reconoce" in why("Write to ana@example.com")


@pytest.mark.parametrize("message", [
    "The compiled grammar is too large, which would cause performance issues.",
    "output_config.format.schema: Schema is too complex for compilation.",
])
def test_a_format_too_large_is_asked_in_writing(ask, message):
    assert ask(_refusal(message), OK).text == "{}"
    first, second = ask.sent
    assert "output_config" in first and "output_config" not in second
    assert "cumpla este esquema" in second["messages"][0]["content"]


def test_it_is_only_asked_once_more(ask):
    with pytest.raises(ai.AIError, match="modelo elegido"):
        ask(_refusal("Schema is too complex"), _refusal("model: m"))
    assert len(ask.sent) == 2


def test_the_format_goes_in_writing_so_that_the_cache_survives(ask):
    ask(OK, shared=["cifras"], strict=False)
    body = ask.sent[0]
    shared, own = body["messages"][0]["content"]
    assert "output_config" not in body and "cumpla este esquema" in own["text"]
    assert shared["text"] == "cifras" and shared["cache_control"] and "cache_control" not in own


@pytest.mark.parametrize("text", [
    '{"a": 1}', '```json\n{"a": 1}\n```', 'Aquí va:\n{"a": 1}\nListo.',
])
def test_only_the_json_is_read(text):
    assert ai.only_json(text) == '{"a": 1}'
