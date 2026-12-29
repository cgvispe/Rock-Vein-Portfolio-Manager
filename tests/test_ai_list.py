"""La lista de IA de Ajustes: añadir, cambiar y quitar sin confundir los análisis ya hechos."""

import json

import pytest

from cartera import agents, ai, assistant, connections
from cartera.models import Analysis

from .test_keys import AI, SECRET, _save, store  # noqa: F401
from .test_web import _login, client  # noqa: F401

OTHER = "sk-otra-456"


def _typed(slot: str, **change: str) -> dict[str, str]:
    values = {
        "PROVIDER": "openai", "KEY": OTHER, "MODEL": "gpt-6.2-sol", "URL": "https://otra.example",
        "PRICE_INPUT": "2", "PRICE_OUTPUT": "10", **change,
    }
    return {f"AI{slot}_{k}": v for k, v in values.items()}


def _past(session, user, slot: str) -> None:
    session.add(Analysis(
        user_id=user.id, company="X", company_key="x", currency="USD", status=agents.DRAFT,
        language="es", provider="", model="", steps={"ia": slot}, updates=0, share_price=1, fx=1,
    ))
    session.commit()


def test_add_change_and_remove(store, client, session, user):  # noqa: F811
    _login(client)
    _save(client, "ia", **AI)
    page = _save(client, "ia2", **_typed("2")).text
    assert "GPT 6.2 Sol" in page and "Quitar de la lista" in page
    _save(client, "ia3", **_typed("3", KEY="", URL=AI["AI_URL"], MODEL="modelo-9"))
    found = ai.others(user)
    assert list(found) == ["2", "3"] and found["3"].key == SECRET  # la de la principal
    page = client.get("/ajustes").text
    assert OTHER not in page and page.count("Quitar de la lista") == 2
    _save(client, "ia2", **_typed("2", KEY="", MODEL="gpt-6.2-luna"))
    assert (ai.others(user)["2"].key, ai.others(user)["2"].model) == (OTHER, "gpt-6.2-luna")

    page = _save(client, "ia2", accion="quitar").text
    assert "quitada de la lista" in page and page.count("Quitar de la lista") == 1
    assert list(ai.others(user)) == ["3"] and OTHER not in store.read_text()
    assert ai.settings_for(user).key == SECRET
    # Ese número no vuelve: un análisis hecho con la quitada no debe acabar en otra.
    assert _save(client, "ia2", **_typed("2")).status_code == 404
    assert connections.next_slot(session) == "4"


def test_the_ones_in_env_stay_until_removed(store, client, session, user, monkeypatch):  # noqa: F811
    for slot in ("2", "3"):
        for name, value in _typed(slot, USER_EMAIL=user.email).items():
            monkeypatch.setenv(name, value)
    assert list(ai.others(user)) == ["2", "3"]
    _login(client)
    _save(client, "ia3", accion="quitar")
    assert list(ai.others(user)) == ["2"]
    assert connections.next_slot(session) == "4"


def test_numbers_of_past_analyses_are_not_reused(store, session, user):  # noqa: F811
    assert connections.next_slot(session) == "2"
    _past(session, user, "5")  # se borraron las claves, pero queda el análisis
    assert connections.next_slot(session) == "6"


@pytest.mark.parametrize("key", ["ia1", "ia0", "ia3", "ia02", "ia²", "iaia2", "ia2222", "iax"])
def test_only_the_next_one_can_be_added(store, client, session, key):  # noqa: F811
    _login(client)
    assert _save(client, key, **_typed("2")).status_code == 404


def test_a_bad_new_one_is_not_saved(store, client, user):  # noqa: F811
    _login(client)
    assert "Elige un proveedor" in _save(client, "ia2", **_typed("2", PROVIDER="")).text
    page = _save(client, "ia2", **_typed("2", PRICE_INPUT="")).text
    assert "gpt-6.2-sol" in page and OTHER not in page  # lo escrito vuelve, menos la clave
    assert "contraseña no es correcta" in _save(client, "ia2", "mala", **_typed("2")).text
    assert ai.slots() == [] and not store.exists()


def test_the_list_has_an_end(store, client, session, user):  # noqa: F811
    store.write_text(json.dumps({
        k: v for n in range(2, 2 + connections.MOST_AIS) for k, v in _typed(str(n)).items()
    }))
    assert connections.next_slot(session) is None
    _login(client)
    assert "Añadir una IA" not in client.get("/ajustes").text


def test_the_assistant_refuses_the_keys_of_added_ones(store, session, user):  # noqa: F811
    store.write_text(json.dumps(_typed("7")))
    with pytest.raises(assistant.Refused, match="una clave"):
        assistant.check(session, user, assistant.Question(pregunta=f"¿Vale {OTHER}?"))


def test_every_service_has_its_mark(store, client, user):  # noqa: F811
    for service in connections.services():
        assert connections.mark(service) in connections.MARKS
    _login(client)
    assert 'data-mark="ibkr"' in client.get("/ajustes").text
    _save(client, "ia", **AI)
    assert 'data-mark="anthropic"' in client.get("/ajustes").text
