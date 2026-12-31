"""Las claves guardadas en Ajustes: mandan sobre `.env`, no se enseñan y solo las toca su dueño."""

import json
import stat
from decimal import Decimal

import httpx
import pytest

from cartera import ai, connections, keys, prices, quotes, refresh, sec, wires
from cartera.models import User

from .conftest import PASSWORD
from .test_web import _login, client  # noqa: F401

SECRET = "sk-secreta-123"
AI = {
    "AI_PROVIDER": "anthropic", "AI_KEY": SECRET, "AI_MODEL": "modelo-1",
    "AI_URL": "https://ia.example", "AI_PRICE_INPUT": "4", "AI_PRICE_OUTPUT": "20",
}


@pytest.fixture
def store(monkeypatch, tmp_path):
    path = tmp_path / "claves.json"
    monkeypatch.setenv("SETTINGS_FILE", str(path))
    for service in connections.SERVICES.values():
        for name in service.names:
            monkeypatch.delenv(name, raising=False)
    return path


def _save(client, service, password=PASSWORD, **data):  # noqa: F811
    return client.post(f"/ajustes/claves/{service}", data={"password": password, **data})


def test_saved_key_works_at_once_and_is_never_shown(store, client, user, caplog):  # noqa: F811
    _login(client)
    page = _save(client, "ia", **AI).text
    assert "Ya se usa, sin reiniciar" in page and "Encendida" in page
    settings = ai.settings_for(user)
    assert settings.key == SECRET and settings.price_in == 4
    page += client.get("/ajustes").text + client.get("/analisis").text
    assert SECRET not in page + caplog.text and "Guardada. Escribe otra" in page
    assert stat.S_IMODE(store.stat().st_mode) == 0o600
    assert [p.name for p in store.parent.iterdir()] == ["claves.json"]


def test_blank_key_is_kept_and_can_be_deleted(store, client, user):  # noqa: F811
    _login(client)
    _save(client, "ia", **AI)
    _save(client, "ia", **{**AI, "AI_KEY": "", "AI_MODEL": "modelo-2"})
    assert (ai.settings_for(user).key, ai.settings_for(user).model) == (SECRET, "modelo-2")
    _save(client, "ia", borrar_AI_KEY="1")
    assert ai.settings_for(user) is None and SECRET not in store.read_text()


def test_saved_wins_over_env_until_forgotten(store, client, user, monkeypatch):  # noqa: F811
    monkeypatch.setenv("FINNHUB_KEY", "de-env")
    monkeypatch.setenv("AI_USER_EMAIL", "otra@example.com")
    assert prices.off(user) == "correo"
    _login(client)
    _save(client, "finnhub")  # en blanco: se queda la de .env, ya a nombre de quien entra
    assert prices.off(user) is None and keys.saved()["FINNHUB_KEY"] == "de-env"
    _save(client, "finnhub", borrar_FINNHUB_KEY="1")
    assert not prices.configured()
    _save(client, "finnhub", accion="olvidar")
    assert keys.get("FINNHUB_KEY") == "de-env" and keys.saved() == {}


def test_other_services(store, client, user):  # noqa: F811
    _login(client)
    assert "Hacen falta las dos cosas" in _save(client, "ibkr", FLEX_TOKEN=SECRET).text
    assert "solo lleva cifras" in _save(client, "ibkr", FLEX_TOKEN=SECRET, FLEX_QUERY_ID="x").text
    _save(client, "ibkr", FLEX_TOKEN=SECRET, FLEX_QUERY_ID="123")
    _save(client, "eodhd", EODHD_KEY="otra")
    assert "debe ser un correo" in _save(client, "sec", SEC_CONTACT="nada").text
    _save(client, "sec", SEC_CONTACT="contacto@example.com")
    assert refresh.configured_for(user) and quotes.configured()
    assert sec.contact() == "contacto@example.com"


@pytest.mark.parametrize("change, message", [
    ({"password": "otra-contraseña"}, "contraseña no es correcta"),
    ({"AI_URL": "https://malo.example", "AI_KEY": ""}, "la guardada no se envía a otro sitio"),
    ({"AI_KEY": "con espacio"}, "tiene espacios"),
    ({"AI_KEY": "salto\nx"}, "no parece un valor correcto"),
    ({"AI_PRICE_INPUT": "caro"}, "AI_PRICE_INPUT debe ser un número"),
    ({"AI_SEARCH_MODEL": "raro"}, "AI_SEARCH_PRICE_INPUT debe ser un número"),
])
def test_bad_changes_save_nothing(store, client, change, message):  # noqa: F811
    _login(client)
    _save(client, "ia", **AI)
    before = store.read_text()
    page = _save(client, "ia", **{**AI, "AI_MODEL": "escrito", "AI_KEY": "nueva-clave", **change})
    assert message in page.text and store.read_text() == before
    # No se pierde lo escrito, salvo las claves, que no vuelven a la pantalla.
    assert 'value="escrito"' in page.text
    assert "nueva-clave" not in page.text and SECRET not in page.text


def test_password_attempts_are_limited(store, client):  # noqa: F811
    _login(client)
    for _ in range(10):
        _save(client, "sec", password="mal", SEC_CONTACT="a@example.com")
    assert "Demasiados intentos" in _save(client, "sec", SEC_CONTACT="a@example.com").text
    assert not store.exists()


def test_only_the_first_account_manages_keys(store, client, session, user):  # noqa: F811
    session.add(User(email="b@example.com", password_hash=user.password_hash))
    session.commit()
    _login(client)
    _save(client, "ia", **AI)
    _login(client, "b@example.com")
    page = client.get("/ajustes").text
    assert "Conexiones y claves" not in page and "modelo-1" not in page
    assert _save(client, "ia", **AI).status_code == 404
    assert "Se corrige en Ajustes" not in client.get("/analisis").text


def test_eodhd_coverage_is_shown_to_the_owner(store, client, session, user, monkeypatch):  # noqa: F811
    monkeypatch.setattr(quotes, "_checked", None)
    monkeypatch.setattr(quotes, "last", lambda symbol, today: quotes.Quote(
        problem="" if symbol.code == "CT" else "EODHD no tiene este valor.",
        close=Decimal("12.5") if symbol.code == "CT" else None, day=today, currency="CAD",
    ))
    _login(client)
    assert client.post("/ajustes/eodhd/comprobar").status_code == 404  # sin clave
    assert client.post("/ajustes/eodhd/canada").status_code == 404
    _save(client, "eodhd", EODHD_KEY=SECRET)
    page = client.post("/ajustes/eodhd/comprobar").text
    assert "La cubre" in page and "12,50 CAD" in page and "no tiene este valor" in page
    monkeypatch.setattr(quotes, "_tried", None)
    monkeypatch.setattr(quotes.httpx, "get", lambda url, **kw: httpx.Response(200, json=[{
        "code": "AEM.TO", "timestamp": 1_800_000_000, "close": 220, "previousClose": 200,
        "volume": 5000,
    }]))
    page = client.post("/ajustes/eodhd/canada").text
    assert "220,00 CAD" in page and "10,0 %" in page and "EODHD no da su precio" in page
    assert SECRET not in page
    session.add(User(email="b@example.com", password_hash=user.password_hash))
    session.commit()
    _login(client, "b@example.com")
    assert client.post("/ajustes/eodhd/comprobar").status_code == 404
    assert client.post("/ajustes/eodhd/canada").status_code == 404


def test_other_email_is_explained(store, client, user, monkeypatch):  # noqa: F811
    for name, value in {**AI, "AI_USER_EMAIL": "otra@example.com"}.items():
        monkeypatch.setenv(name, value)
    _login(client)
    assert "con un correo distinto" in client.get("/analisis").text
    page = client.get("/ajustes").text
    assert "con un correo distinto" in page and "otra@example.com" not in page
    _save(client, "ia", **{**AI, "AI_KEY": ""})
    assert ai.settings_for(user).key == SECRET


def test_damaged_file_is_not_overwritten(store, client):  # noqa: F811
    store.write_text("{roto")
    _login(client)
    assert "No se puede leer el archivo" in client.get("/ajustes").text
    _save(client, "sec", SEC_CONTACT="a@example.com")
    assert store.read_text() == "{roto"


def test_read_only_without_a_file(client, monkeypatch):  # noqa: F811
    monkeypatch.delenv("SETTINGS_FILE", raising=False)
    _login(client)
    assert "no permite guardar claves" in client.get("/ajustes").text
    assert "no permite guardar claves" in _save(client, "sec", SEC_CONTACT="a@example.com").text


def test_unknown_names_are_not_saved(store, client):  # noqa: F811
    _login(client)
    _save(client, "sec", SEC_CONTACT="a@example.com", DATABASE_URL="otra", FLEX_TOKEN="x")
    assert set(json.loads(store.read_text())) == {"SEC_CONTACT"}
    assert _save(client, "nada").status_code == 404


def test_the_news_feeds_can_be_switched_off_and_on_again(store, client, user):  # noqa: F811
    _login(client)
    assert wires.configured()
    _save(client, "canales", NEWS_FEEDS="no")
    assert not wires.configured()
    _save(client, "canales", NEWS_FEEDS="")
    assert wires.configured()
