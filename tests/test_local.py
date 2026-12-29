"""La cuenta y el invitado en el propio ordenador."""

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from cartera import auth, connections, local, web
from cartera.models import Account, Entry, User

from .test_web import ORIGIN

NEW = {"email": "Dueno@example.com", "password": "una-clave-bien-larga",
       "again": "una-clave-bien-larga"}


@pytest.fixture
def app(session, monkeypatch):
    monkeypatch.setenv("OWN_COMPUTER", "1")
    web._failures.clear()
    with TestClient(web.create_app(), headers=ORIGIN) as c:
        yield c


def test_first_screen_creates_the_only_account(app, session):
    assert 'action="/cuenta"' in app.get("/entrar").text
    assert app.post("/cuenta", data=NEW).url.path == "/"
    assert session.scalars(select(User.email)).all() == ["dueno@example.com"]
    app.post("/salir")
    assert 'action="/cuenta"' not in app.get("/entrar").text
    other = app.post("/cuenta", data=NEW | {"email": "otra@example.com"})
    assert other.url.path == "/entrar" and "Ya hay una cuenta" in other.text
    assert session.scalar(select(func.count(User.id))) == 1
    assert app.post("/entrar", data=NEW).url.path == "/"


@pytest.mark.parametrize("wrong", [
    {"again": "otra-clave-bien-larga"}, {"password": "corta", "again": "corta"},
    {"email": "sin-arroba"}, {"email": local.GUEST},
])
def test_a_wrong_account_is_not_created(app, session, wrong):
    assert app.post("/cuenta", data=NEW | wrong).url.path == "/entrar"
    assert session.scalars(select(User)).all() == []


def test_guest_sees_an_invented_portfolio(app, session):
    home = app.post("/invitado")
    assert home.url.path == "/" and "Estás de invitado" in home.text
    entries = session.scalar(select(func.count(Entry.id)))
    assert entries
    app.post("/salir")
    # No cuenta como dueño, y volver a entrar no duplica nada.
    assert 'action="/cuenta"' in app.get("/entrar").text
    app.post("/invitado")
    assert session.scalar(select(func.count(Entry.id))) == entries


def test_the_owner_administers_the_keys_even_after_a_guest(app, session):
    app.post("/invitado")
    app.post("/salir")
    app.post("/cuenta", data=NEW)
    users = {u.email: u for u in session.scalars(select(User))}
    assert connections.manages(session, users["dueno@example.com"])
    assert not connections.manages(session, users[local.GUEST])
    assert app.get("/ajustes").url.path == "/ajustes"


def test_guest_has_no_known_password(app):
    app.post("/invitado")
    app.post("/salir")
    for password in ("roca-de-prueba", ""):
        reply = app.post("/entrar", data={"email": local.GUEST, "password": password})
        assert reply.url.path != "/"


def test_guest_cannot_change_anything_nor_open_settings(app):
    """Las claves son de toda la instalación: un invitado no puede verlas, cambiarlas ni usarlas."""
    app.post("/invitado")
    free = local.ALLOWED | {"/entrar", "/salir", "/cuenta", "/invitado"}
    tried = 0
    for route in web.create_app().routes:
        path = getattr(route, "path", "")
        methods = getattr(route, "methods", None) or set()
        if path in free or not (methods - {"GET", "HEAD"} or path.startswith("/ajustes")):
            continue
        for method in methods - {"HEAD"}:
            url = path
            for name in getattr(route, "param_convertors", {}):
                url = url.replace("{" + name + "}", "1")
            reply = app.request(method, url, follow_redirects=False)
            assert (reply.status_code, reply.headers.get("location")) == (303, "/"), path
            tried += 1
    assert tried > 40


def test_guest_does_not_see_the_owner(app, session):
    app.post("/cuenta", data=NEW)
    owner = session.scalar(select(User.id).where(User.email != local.GUEST))
    session.add(Account(user_id=owner, name="Cuenta del dueño", kind="manual"))
    session.commit()
    app.post("/salir")
    app.post("/invitado")
    for path in ("/", "/operaciones", "/importar", "/cuadre"):
        assert "Cuenta del dueño" not in app.get(path).text


@pytest.mark.parametrize("env", [{}, {"OWN_COMPUTER": "1", "INSECURE_HTTP": "0"}])
def test_a_server_has_neither(session, monkeypatch, env):
    monkeypatch.delenv("OWN_COMPUTER", raising=False)
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    with TestClient(web.create_app(), headers=ORIGIN) as c:
        assert c.post("/cuenta", data=NEW).status_code == 404
        assert c.post("/invitado").status_code == 404
        door = c.get("/entrar").text
        assert 'action="/cuenta"' not in door and 'action="/invitado"' not in door
    assert session.scalars(select(User)).all() == []


def test_docker_only_listens_on_this_computer():
    """Con `OWN_COMPUTER`, la primera cuenta es de quien llega antes: nadie más debe llegar."""
    compose = (Path(__file__).parent.parent / "compose.yaml").read_text(encoding="utf-8")
    assert 'OWN_COMPUTER: "1"' in compose
    ports = re.findall(r'^ +- "([\d.:]+)"$', compose, re.M)
    assert ports == ["127.0.0.1:8000:8000"]


def test_an_existing_installation_keeps_its_account(session, monkeypatch):
    """Al actualizar, la cuenta de antes sigue entrando igual y administra las claves."""
    owner = User(email="antes@example.com", password_hash=auth.hash_password(NEW["password"]))
    session.add(owner)
    session.commit()
    before = owner.password_hash
    monkeypatch.setenv("OWN_COMPUTER", "1")
    with TestClient(web.create_app(), headers=ORIGIN) as c:
        door = c.get("/entrar").text
        assert 'action="/entrar"' in door and 'action="/cuenta"' not in door
        c.post("/invitado")
        c.post("/salir")
        entered = c.post("/entrar", data=NEW | {"email": owner.email})
        assert entered.url.path == "/" and "Estás de invitado" not in entered.text
    session.refresh(owner)
    assert owner.password_hash == before and connections.manages(session, owner)
