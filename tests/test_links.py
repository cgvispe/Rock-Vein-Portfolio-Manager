"""Enlaces oficiales: solo los que tocan, y sin que la aplicación los abra."""

import ast
from pathlib import Path

from sqlalchemy import select

from cartera import links
from cartera.models import Instrument, Watch

from .conftest import FLEX
from .test_web import _login, client  # noqa: F401


def _names(*markets):
    return [x.name for x in links.official("Ficticia", [(m, "ABC") for m in markets])]


def test_links_depend_on_the_market():
    assert _names("CA", "US") == ["SEDAR+", "SEDI"]
    assert _names("AU") == ["ASX"] and _names("GB") == ["RNS"]
    assert _names("US") == _names() == []
    assert links.official("x", [("AU", "A/B?")])[0].url.endswith("announcements.a%2Fb%3F")


def test_ceo_only_for_canada():
    assert [x.url for x in links.ceo([("US", "ABCD"), ("CA", "ABC")])] == ["https://ceo.ca/abc"]
    assert links.ceo([("CA", "A/B?")])[0].url == "https://ceo.ca/a%2Fb%3F"
    assert links.ceo([("US", "ABC"), ("AU", "ABC")]) == []


def test_x_searches_the_symbol():
    assert links.x("Ficticia", [("CA", "abc"), ("US", "XYZ")]).url == (
        "https://x.com/search?q=%24ABC&f=live")
    assert "q=%24ABC.B&" in links.x("Ficticia", [("CA", "ABC.B")]).url
    # Un símbolo con cifras no se reconoce en X.
    assert links.x("29 Ficticia", [("AU", "29F")]).url.split("?")[1] == (
        "q=%2229%20Ficticia%22&f=live")


def test_links_module_cannot_connect():
    tree = ast.parse(Path(links.__file__).read_text())
    imported = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    assert imported == {"collections.abc", "dataclasses", "urllib.parse"}
    assert [a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names] == ["re"]


def test_links_on_the_company_pages(client, session):  # noqa: F811
    _login(client)
    client.post("/seguimiento", data={"clave": "antofagasta"})
    page = client.get(f"/seguimiento/{session.scalars(select(Watch.id)).one()}").text
    assert "Busca «ANTO»" in page and "sedi.ca" not in page and "ceo.ca" not in page
    assert 'rel="noopener noreferrer">RNS' in page
    client.post("/importar/flex", files={"archivo": ("i.xml", FLEX)})
    inst = session.scalars(select(Instrument).where(Instrument.symbol == "ORO.F")).one()
    page = client.get(f"/compania/{inst.id}").text  # fuera del catálogo
    assert "sedarplus.ca" in page and "https://ceo.ca/" in page
    assert "https://x.com/search?q=%24ORO.F&amp;f=live" in page
