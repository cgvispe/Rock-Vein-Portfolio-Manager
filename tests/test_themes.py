"""Los colores que elige cada persona y las piezas comunes de todas las pantallas."""

import re
from pathlib import Path

import pytest

from cartera import web

from .test_web import _login, client  # noqa: F401

STATIC = Path(web.__file__).parent / "static"


def _theme(text: str) -> str:
    return re.search(r'<html[^>]*data-tema="([^"]*)"', text)[1]


@pytest.mark.parametrize("name", web.THEMES)
def test_theme_is_kept_and_returns_to_the_same_page(client, user, name):  # noqa: F811
    _login(client)
    assert _theme(client.get("/").text) == "oscuro"
    back = client.post(
        "/tema", data={"tema": name}, follow_redirects=False,
        headers={"referer": "http://testserver/operaciones?pagina=1"},
    )
    assert back.headers["location"] == "/operaciones?pagina=1"
    page = client.get("/ajustes").text
    assert _theme(page) == name
    # Sigue al salir: es del navegador, no de la cuenta.
    client.post("/salir")
    _login(client)
    assert _theme(client.get("/").text) == name


def test_unknown_themes_are_refused(client, user):  # noqa: F811
    _login(client)
    assert client.post("/tema", data={"tema": '"><script>'}).status_code == 400
    client.cookies.set("tema", '"><script>')
    assert _theme(client.get("/").text) == "oscuro"


def test_every_theme_has_its_colours():
    css = (STATIC / "app.css").read_text(encoding="utf-8")
    for name in set(web.THEMES) - {"oscuro"}:
        assert f"[data-tema={name}]" in css


def test_what_cannot_be_undone_asks_first():
    """Cada formulario que borra o anula lleva su aviso, salvo los que ya piden la contraseña."""
    for path in (STATIC.parent / "templates").glob("*.html"):
        for form in re.findall(r"<form.*?</form>", path.read_text(encoding="utf-8"), re.S):
            if re.search(r'action="[^"]*/(borrar|anular)"', form) and "password" not in form:
                assert "data-confirma=" in form, (path.name, form[:120])
