"""La ayuda: completa, igual en los dos idiomas y con los botones que hay de verdad."""

import re
from pathlib import Path

import pytest

from cartera import assistant, connections, handbook, i18n, tabs, web

from .test_web import _login, client  # noqa: F401

QUOTED = {"es": re.compile("«([^»]+)»"), "en": re.compile("“([^”]+)”")}


def _shape(language: str) -> list[tuple]:
    """Lo que no depende del idioma: apartados, títulos, elementos de lista y enlaces."""
    return [
        (s.key, s.path, re.findall(r"</?(?:h3|p|ul|ol|li|strong)>|href=\"[^\"]*\"", s.body))
        for s in handbook.sections(language)
    ]


def _labels() -> dict[str, set[str]]:
    """Cada texto de la aplicación con sus traducciones."""
    data, found = i18n.catalog("en").data, {}
    sections = [*data["plantillas"].values(), *(v for k, v in data.items() if k != "plantillas")]
    for section in sections:
        for source, target in section.items():
            found.setdefault(source, set()).add(target)
    return found


@pytest.fixture
def back_to_spanish():
    yield
    i18n.use(i18n.SOURCE)


@pytest.mark.parametrize("language", i18n.LANGUAGES)
def test_covers_every_screen_and_connection(language, back_to_spanish):
    """Una pantalla nueva sin explicar haría que el asistente dijera que no existe."""
    base = (Path(web.__file__).parent / "templates" / "base.html").read_text(encoding="utf-8")
    menu = set(re.findall(r'\("(/[a-z]*)", "', base)) | {"/alertas", "/ajustes", "/sesion"}
    menu |= {url for url, _ in tabs.TABS}
    assert menu == set(assistant.SCREENS)
    i18n.use(language)
    names = {s.path: str(s.title) for s in handbook.sections(language) if s.path}
    assert names == {path: i18n.tr(name) for path, name in assistant.SCREENS.items()}
    text = assistant.guide().lower()
    for service in connections.SERVICES.values():
        name = "SEC" if service.key == "sec" else str(i18n.tr(service.title))
        assert name.lower() in text, service.title


def test_both_languages_say_the_same():
    for spanish, english in zip(_shape("es"), _shape("en"), strict=True):
        assert spanish == english, f"El apartado «{spanish[0]}» no tiene la misma forma"


def test_quoted_buttons_exist_and_are_translated():
    labels = _labels()
    for spanish, english in zip(
        handbook.sections("es"), handbook.sections("en"), strict=True
    ):
        quoted = QUOTED["es"].findall(spanish.body)
        unknown = [x for x in quoted if x not in labels]
        assert not unknown, f"No están en la aplicación: {unknown}"
        there = QUOTED["en"].findall(english.body)
        missing = [x for x in quoted if not labels[x] & set(there)]
        assert not missing and len(there) == len(quoted), (spanish.key, missing, there)


def test_links_lead_to_a_screen():
    for language in i18n.LANGUAGES:
        for s in handbook.sections(language):
            assert set(re.findall(r'href="([^"]*)"', s.body)) <= set(assistant.SCREENS), s.key


def test_rendering_escapes_and_nests():
    source = "Uno\ndos <b>.\n\n- a\n  sigue\n  - b\n- **c** [x](/valores)\n\n1. d\n\nFin"
    assert handbook.render(source) == (
        "<p>Uno dos &lt;b&gt;.</p><ul><li>a sigue<ul><li>b</li></ul></li>"
        '<li><strong>c</strong> <a href="/valores">x</a></li></ul><ol><li>d</li></ol><p>Fin</p>'
    )


@pytest.mark.parametrize(("path", "key"), [
    ("/", "#cartera"), ("/compania/3", "#cartera"), ("/ficha/x", "#screener"),
    ("/analisis/ejemplo", "#analisis"), ("/otra", ""),
])
def test_help_opens_at_the_screen(path, key):
    assert web.help_at(path) == key.lstrip("#")


def test_the_page_follows_the_language(client):  # noqa: F811
    _login(client)
    assert 'href="/guia#mercado"' in client.get("/mercado").text
    page = client.get("/guia").text
    assert "Primeros pasos" in page and 'id="mercado"' in page and " style=" not in page
    client.post("/ajustes", data={"idioma": "en", "analisis": ""})
    page = client.get("/guia").text
    assert "Getting started" in page and "Search the help" in page and 'id="mercado"' in page
    assert "Primeros pasos" not in page
