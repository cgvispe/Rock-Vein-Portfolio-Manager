"""Pedir el análisis de una compañía, guardarlo y actualizarlo, con un proveedor simulado."""

import json
from copy import deepcopy
from datetime import date, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select

from cartera import agents, sec, studies
from cartera.models import Analysis, AnalysisSource, Instrument, SecFiling

from .conftest import FLEX
from .test_agents import (  # noqa: F401
    ANSWERS,
    DOCUMENT,
    FORM,
    GEOLOGY,
    SCENARIO,
    Provider,
    _figure,
    _settings,
    connected,
    provider,
    wait,
)
from .test_web import _login, client  # noqa: F401

NEWS = "Drill results. Las reservas son ahora de 150 millones de toneladas."
NEW = {"precio": "6", "titulo1": "Novedad", "texto1": NEWS, "fecha1": "2026-12-20"}
OLD_OPINION = "Conclusión antigua que nadie debe ver."
OLD_VERDICT = "Veredicto antiguo que nadie debe ver."


def _note(session, number, key="cameco", body=NEWS, days=0):
    note = SecFiling(
        accession=f"0000000000-26-{number:06}", company_key=key, cik=1, form="6-K",
        filed_on=date.today() - timedelta(days=days), title=f"Nota {number}", body=body,
        cut=False, topics=[],
    )
    session.add(note)
    session.commit()
    return note


def _latest(session):
    session.expire_all()
    return session.scalars(select(Analysis).order_by(Analysis.id.desc())).first()


def _done(client, session, provider, **form):  # noqa: F811
    """Un primer análisis completo. Los especialistas y los que juzgan dejan frases reconocibles."""
    answers = {key: deepcopy(value) for key, value in ANSWERS.items()}
    for key in ("geologia", "finanzas", "riesgos"):
        answers[key]["conclusion"] = OLD_OPINION
        answers[key]["afirmaciones"] = []
    answers["geologia"]["afirmaciones"] = [
        {"tipo": "hecho", "texto": "x", "cifras": ["C1"], "efecto": "neutro"}]
    answers["contrario"]["razon"] = answers["auditor"]["resumen"] = OLD_VERDICT
    provider.answers = [json.dumps(answers[r.key]) for r in agents.ROLES]
    _login(client)
    client.post("/analisis", data={**FORM, **form})
    a = _latest(session)
    client.post(f"/analisis/{a.id}/enviar")
    session.expire_all()
    assert a.status == agents.DONE
    provider.sent.clear()
    return a


def _news(replaces="C1", affects=(), redo=""):
    return {
        "cifras": [{**_figure("150", "reservas son ahora de 150 millones", 2),
                    "sustituye": replaces}],
        "faltan": [], "afecta": list(affects), "rehacer": redo,
    }


def _revised(changes=(), **values):
    new = {**SCENARIO, **values}
    return {
        **ANSWERS["valoracion"], **dict.fromkeys(agents.SCENARIOS, new), "cambios": list(changes),
    }


def _answers(news, *reports, valuation=None):
    return [json.dumps(x) for x in (
        news, *reports, valuation or _revised(), ANSWERS["contrario"], ANSWERS["auditor"],
    )]


def _with_old_accounts(session, a):
    """Como quedó un análisis cuando el programa no sabía valorar una mina en producción."""
    a.steps = {**a.steps, "resultado": {
        name: {"error": "Duración de la obra: debe ser mayor que cero."}
        for name in agents.SCENARIOS
    }}
    session.commit()


@pytest.mark.parametrize("first, calls", [("valoracion", 3), ("contrario", 2)])
def test_last_agents_can_be_repeated(
    client, session, provider, connected, wait, first, calls,  # noqa: F811
):
    a = _done(client, session, provider)
    assert "Las cuentas han cambiado" not in client.get(f"/analisis/{a.id}").text
    _with_old_accounts(session, a)
    page = client.get(f"/analisis/{a.id}").text
    # Las cuentas nuevas salen gratis; las opiniones, solo si se piden.
    assert "Las cuentas han cambiado" in page and "10,24" in page and provider.sent == []
    provider.answers = [json.dumps(ANSWERS[k]) for k in studies.LAST[first]]
    page = client.post(f"/analisis/{a.id}/repetir", data={"desde": first}).text
    again = _latest(session)
    session.expire_all()
    assert again.id != a.id and again.status == agents.DONE and len(provider.sent) == calls
    assert again.steps["geologia"] == a.steps["geologia"] and again.updates == a.updates
    assert again.steps["resultado"]["base"]["valor_por_accion"] == "10.24"
    assert "Las cuentas han cambiado" not in page
    assert a.steps["contrario"]["razon"] == OLD_VERDICT  # el original se conserva
    # Quien repite no ve lo que opinó el anterior.
    assert not any(OLD_VERDICT in json.dumps(c["body"]) for c in provider.sent)


# --- Pedir el análisis de una compañía ---


def test_ask_from_a_company_in_the_portfolio(client, session, provider, connected):  # noqa: F811
    _login(client)
    client.post("/importar/flex", files={"archivo": ("i.xml", FLEX)})
    i = session.scalars(select(Instrument).where(Instrument.symbol == "ORO.F")).one()
    page = client.get(f"/compania/{i.id}").text
    assert f"/analisis?clave=valor%3A{i.id}" in page or f"/analisis?clave=valor:{i.id}" in page
    form = client.get(f"/analisis?clave=valor:{i.id}").text
    assert f'name="clave" value="valor:{i.id}"' in form and "Último precio guardado" in form
    client.post("/analisis", data={**FORM, "clave": f"valor:{i.id}"})
    a = _latest(session)
    assert a.company_key == f"valor:{i.id}" and a.company != FORM["compania"]
    assert f"/analisis/{a.id}" in client.get(f"/compania/{i.id}").text
    assert provider.sent == []


def test_ask_from_a_followed_company(client, session, connected):  # noqa: F811
    _login(client)
    client.post("/seguimiento", data={"nombre": "Libre", "simbolo": "LBR", "mercado": "AU"})
    subject = next(s for s in studies.own(session, session.scalars(
        select(studies.User)).one()) if s.name == "Libre")
    assert subject.currency == "AUD" and subject.key.startswith("libre:")
    assert "Libre" in client.get("/analisis").text
    assert 'name="divisa" value="AUD"' in client.get(f"/analisis?clave={subject.key}").text


def test_unknown_companies_are_refused(client, session, connected):  # noqa: F811
    _login(client)
    assert "No encuentro esa" in client.get("/analisis?clave=valor:999").text
    client.post("/analisis", data={**FORM, "clave": "valor:999"})
    assert _latest(session) is None


def test_downloaded_notes_are_used_as_documents(client, session, connected):  # noqa: F811
    note, other = _note(session, 1), _note(session, 2, key="hudbay")
    _login(client)
    page = client.get("/analisis?clave=cameco").text
    assert note.accession in page and other.accession not in page
    form = {**FORM, "clave": "cameco", "texto1": ""}
    client.post("/analisis", data={**form, "nota": [other.accession]})
    assert _latest(session) is None
    client.post("/analisis", data={**form, "nota": [note.accession]})
    source = session.scalars(select(AnalysisSource)).one()
    assert (source.body, source.url, source.dated) == (NEWS, sec.original(note), note.filed_on)


def test_the_hint_is_shown_before_sending(client, session, provider, connected):  # noqa: F811
    _login(client)
    assert "Da una pista" in client.get("/analisis?clave=cameco").text
    page = client.post("/analisis", data=FORM).text
    assert "Da una pista" in page and "podría deducir" in page and provider.sent == []


def test_a_local_model_gives_no_hint(client, session, connected, monkeypatch):  # noqa: F811
    monkeypatch.setenv("AI_PROVIDER", "compatible")
    monkeypatch.setenv("AI_URL", "http://localhost:11434")
    _login(client)
    assert "Da una pista" not in client.post("/analisis", data=FORM).text


# --- Actualizar ---


def test_update_sends_only_what_is_new(client, session, provider, connected, wait):  # noqa: F811
    first = _done(client, session, provider)
    page = client.post(f"/analisis/{first.id}/actualizar", data=NEW).text
    assert provider.sent == [] and "no se envía el texto" in page and "Rehacerlo entero" in page
    a = _latest(session)
    assert a.id != first.id and a.updates == 1 and a.full_on == first.created_at.date()
    geology = {**GEOLOGY, "conclusion": "Conclusión nueva."}
    change = {"supuesto": "cash", "motivo": "Ha vendido una mina.", "cifras": ["C2"]}
    provider.answers = _answers(_news(), geology, valuation=_revised([change], cash=30))
    page = client.post(f"/analisis/{a.id}/enviar").text
    session.expire_all()
    assert a.status == agents.DONE and a.error is None
    # Finanzas y riesgos se heredan; geología se repite porque citaba la cifra retirada.
    assert len(provider.sent) == 5
    assert a.steps["finanzas"]["heredado"] == first.created_at.date().isoformat()
    assert a.steps["geologia"]["conclusion"] == "Conclusión nueva."
    sent = [json.dumps(c["body"], ensure_ascii=False) for c in provider.sent]
    for body in sent:
        assert "inversión inicial es de 1.500 USD" not in body  # el documento antiguo
        assert "150 millones" in body and "ana@example.com" not in body
    assert "120" in sent[0]  # las cifras anteriores sí
    # Quien juzga o repite no ve lo que se concluyó antes.
    assert OLD_OPINION not in sent[0] + sent[1]
    assert "supuestos_anteriores" in sent[2] and "10.24" not in sent[2]
    assert not any(OLD_VERDICT in body for body in sent)
    # La cifra corregida sustituye a la anterior y conserva el rastro.
    facts = a.steps["datos"]
    assert [c["valor"] for c in facts["cifras"]] == ["150"]
    assert facts["sustituidas"][0]["antes"]["valor"] == "120" and facts["nuevas"] == ["C2"]
    assert "Ha vendido una mina." in page and "Qué ha cambiado" in page
    assert "Es el informe del" in page and "Historial de" in page
    whole = client.get(f"/analisis/{a.id}/informe?tipo=completo").text
    assert "Qué ha cambiado" in whole and "Es el informe del" in whole
    session.refresh(first)
    assert first.steps["resultado"]["base"]["valor_por_accion"] == "10.24"  # sigue guardado


def test_effects_add_up_to_the_difference(client, session, provider, connected, wait):  # noqa: F811
    first = _done(client, session, provider)
    client.post(f"/analisis/{first.id}/actualizar", data=NEW)
    a = _latest(session)
    provider.answers = _answers(_news(""), valuation=_revised(cash=30, tax=20, cost=[1.5]))
    page = client.post(f"/analisis/{a.id}/enviar").text
    session.expire_all()
    diff = studies.compare(a)
    before, after = diff.values["base"]
    assert len(diff.moves) >= 2
    assert sum(m.effect for m in diff.moves) == pytest.approx(after - before)
    assert any("sin explicar" in d for d in diff.doubts) and "Sin explicar" in page


def test_bad_quotes_do_not_replace_anything(client, session, provider, connected, wait):  # noqa: F811
    first = _done(client, session, provider)
    client.post(f"/analisis/{first.id}/actualizar", data=NEW)
    a = _latest(session)
    news = _news()
    news["cifras"][0]["cita"] = "reservas inventadas de 150 millones"
    provider.answers = _answers(news)
    client.post(f"/analisis/{a.id}/enviar")
    session.expire_all()
    assert a.status == agents.DONE and len(provider.sent) == 4
    assert [c["valor"] for c in a.steps["datos"]["cifras"]] == ["120"]
    assert len(a.steps["datos"]["bloqueadas"]) == 1


def test_it_stops_when_updating_is_not_enough(client, session, provider, connected, wait):  # noqa: F811
    first = _done(client, session, provider)
    client.post(f"/analisis/{first.id}/actualizar", data=NEW)
    a = _latest(session)
    rest = _answers(_news(redo="Hay un estudio nuevo."), GEOLOGY)
    provider.answers = rest[:1]
    page = client.post(f"/analisis/{a.id}/enviar").text
    assert "Hay un estudio nuevo." in page and "Prepararlo entero" in page
    assert len(provider.sent) == 1
    # Se puede seguir de todos modos, y queda avisado.
    provider.answers = rest[1:]
    assert "No te fíes sin más" in client.post(f"/analisis/{a.id}/enviar").text
    session.expire_all()
    assert a.status == agents.DONE and len(provider.sent) == 5


def test_an_update_can_become_a_complete_one(client, session, provider, connected, wait):  # noqa: F811
    first = _done(client, session, provider)
    client.post(f"/analisis/{first.id}/actualizar", data=NEW)
    a = _latest(session)
    client.post(f"/analisis/{a.id}/entero")
    session.expire_all()
    assert _latest(session).id == a.id and a.updates == 0 and a.full_on is None
    provider.answers = [json.dumps(ANSWERS[r.key]) for r in agents.ROLES]
    page = client.post(f"/analisis/{a.id}/enviar").text
    sent = [json.dumps(c["body"], ensure_ascii=False) for c in provider.sent]
    assert len(sent) == 7 and "Qué ha cambiado" in page
    assert all("120 millones" in x and "150 millones" in x for x in sent)
    assert not any(OLD_OPINION in x or "supuestos_anteriores" in x for x in sent)
    # Uno terminado no se toca: sale otro nuevo.
    client.post(f"/analisis/{a.id}/entero")
    assert _latest(session).id > a.id


@pytest.mark.parametrize("changes", [{"texto1": ""}, {"precio": "0"}, {"precio": ""}])
def test_an_update_needs_news(client, session, provider, connected, wait, changes):  # noqa: F811
    first = _done(client, session, provider)
    client.post(f"/analisis/{first.id}/actualizar", data={**NEW, **changes})
    assert _latest(session).id == first.id


def test_only_finished_ones_are_updated(client, session, connected):  # noqa: F811
    _login(client)
    client.post("/analisis", data=FORM)
    a = _latest(session)
    assert "terminado" in client.post(f"/analisis/{a.id}/actualizar", data=NEW).text
    assert _latest(session).id == a.id


def test_used_notes_are_not_offered_again(client, session, provider, connected, wait):  # noqa: F811
    old, new = _note(session, 1, days=9), _note(session, 2)
    a = _done(client, session, provider, clave="cameco", nota=old.accession)
    page = client.get(f"/analisis/{a.id}").text
    assert f'value="{old.accession}"' not in page and f'value="{new.accession}" checked' in page


def test_deleting_the_first_keeps_the_update(client, session, provider, connected, wait):  # noqa: F811
    first = _done(client, session, provider)
    client.post(f"/analisis/{first.id}/actualizar", data=NEW)
    a = _latest(session)
    client.post(f"/analisis/{first.id}/borrar")
    provider.answers = _answers(_news(), GEOLOGY)
    assert "Qué ha cambiado" in client.post(f"/analisis/{a.id}/enviar").text


def _sources(old, new, title="Nota"):
    return [
        AnalysisSource(title="Estudio", body="a" * old, carried=True),
        AnalysisSource(title=title, body="b" * new, carried=False),
    ]


@pytest.mark.parametrize("updates, age, sources, expected", [
    (1, 10, _sources(1000, 100), 0),
    (4, 10, _sources(1000, 100), 1),
    (1, 200, _sources(1000, 100), 1),
    (1, 10, _sources(1000, 700), 1),
    (1, 10, _sources(1000, 100, "Ficticia Files Feasibility Study"), 1),
])
def test_advice_to_start_again(updates, age, sources, expected):
    today = date(2026, 12, 27)
    a = Analysis(updates=updates, full_on=today - timedelta(days=age))
    assert len(studies.advice(a, sources, today)) == expected


def test_expected_costs():
    costs = studies.costs(_settings("anthropic"), _sources(100_000, 10_000), True, False)
    assert 0 < costs["low"] < costs["high"] < costs["full"]


def test_schemas_of_an_update_are_strict():
    for role in agents.ROLES:
        shape = agents.schema(agents.task(role, True)[0])
        assert set(shape["required"]) == set(shape["properties"])
        assert "$ref" not in json.dumps(shape)


def test_figures_keep_their_origin():
    base = {"fecha": "2026-01-01", "datos": {"cifras": [
        {"id": "C1", "valor": "1"}, {"id": "C7", "valor": "7", "heredada": "2025-01-01"},
    ]}, **{k: {"afirmaciones": []} for k in ("geologia", "finanzas", "riesgos")}}
    news = {"cifras": [{"valor": "2", "sustituye": "C1"}, {"valor": "3", "sustituye": "C1"}],
            "bloqueadas": [], "faltan": [], "afecta": ["riesgos"], "rehacer": " "}
    out = agents.merge_figures(news, base)
    assert [c["id"] for c in out["cifras"]] == ["C8", "C9", "C7"]
    assert out["cifras"][2]["heredada"] == "2025-01-01"
    assert len(out["sustituidas"]) == 1 and out["afecta"] == ["riesgos"] and out["rehacer"] == ""


def test_documents_keep_their_number():
    text = agents.system_text("X", _sources(5, 5))
    assert "Estudio" not in text and "aaaaa" not in text and "bbbbb" in text and "2" in text
    assert Decimal(studies.length(_sources(5, 7))) == 7 and DOCUMENT not in text
