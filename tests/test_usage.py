"""El consumo de la IA: cada petición queda anotada en su paso y cada persona ve solo el suyo."""

from datetime import UTC, datetime
from decimal import Decimal

import httpx
from sqlalchemy import func, select

from cartera import ai, usage
from cartera.models import AiCall, Analysis, User

from .test_agents import _create, connected, provider, wait  # noqa: F401
from .test_web import _login, client  # noqa: F401


def test_every_step_adds_up(client, session, connected, provider, wait):  # noqa: F811
    analysis, _ = _create(client, session, enviar="1")
    calls = session.scalars(select(AiCall).order_by(AiCall.id)).all()
    assert [c.step for c in calls] == [
        "datos", "geologia", "finanzas", "riesgos", "compania", "valoracion", "contrario",
        "auditor", usage.FRONT]
    assert sum(c.cost for c in calls) == analysis.cost > 0
    assert sum(c.tokens_in for c in calls) == analysis.tokens_in
    assert sum(c.tokens_out for c in calls) == analysis.tokens_out
    page = client.get("/ajustes").text
    assert "Minera Ficticia" in page and "Valoración" in page and "No es la factura" in page


def test_deleting_an_analysis_keeps_only_the_figures(  # noqa: F811
    client, session, connected, provider, wait,  # noqa: F811
):
    analysis, _ = _create(client, session, enviar="1")
    cost = analysis.cost
    client.post(f"/analisis/{analysis.id}/borrar")
    session.expire_all()
    assert session.scalar(select(func.sum(AiCall.cost))) == cost
    assert "Minera Ficticia" not in client.get("/ajustes?consumo=todo").text


def test_cut_request_is_marked(client, session, connected, provider, wait):  # noqa: F811
    provider.answers = [httpx.ReadTimeout("x")]
    analysis, _ = _create(client, session, enviar="1")
    call = session.scalars(select(AiCall)).one()
    assert call.uncertain and call.tokens_in == 0 and call.cost == analysis.cost
    assert "Peticiones que se cortaron: 1" in client.get("/ajustes").text


def test_cache_is_told_apart(provider):  # noqa: F811
    provider.answers = [httpx.Response(200, json={
        "stop_reason": "end_turn", "content": [{"type": "text", "text": "{}"}],
        "usage": {"input_tokens": 1, "cache_creation_input_tokens": 20,
                  "cache_read_input_tokens": 300, "output_tokens": 5},
    })]
    settings = ai.Settings(
        "anthropic", "https://ia.example", "m", Decimal(1), Decimal(5), Decimal(5), "k"
    )
    reply = ai.ask(settings, "s", "p", {})
    assert (reply.tokens_in, reply.cache_write, reply.cache_read) == (321, 20, 300)


def test_periods_and_owners(client, session, user):  # noqa: F811
    other = User(email="b@example.com", password_hash="x")
    study = Analysis(
        user_id=user.id, company="Antigua", share_price=1, currency="CAD", fx=1, status="done",
        provider="", model="", steps={},
    )
    session.add_all([other, study])
    session.flush()
    old = datetime(2020, 1, 1, tzinfo=UTC)
    session.add_all([
        AiCall(user_id=user.id, analysis_id=study.id, step=usage.OLD, provider="", model="",
               tokens_in=1234, cost=2, created_at=old),
        AiCall(user_id=user.id, step=usage.NOTE, provider="p", model="m", tokens_in=7, cost=1),
        AiCall(user_id=other.id, step=usage.NOTE, provider="p", model="ajeno", cost=9),
    ])
    session.commit()
    _login(client)
    month, every = client.get("/ajustes").text, client.get("/ajustes?consumo=todo").text
    assert "1,00 USD" in month and "Antigua" not in month and "Notas de prensa" in month
    assert "3,00 USD" in every and "Antigua" in every and "1.234" in every
    assert "Sin reparto por pasos" in every and "ajeno" not in month + every
