"""Formas de escribir una compañía en el buscador."""

import pytest

from cartera import companies, studies

from .test_agents import FORM, connected  # noqa: F401
from .test_web import _login, client  # noqa: F401


@pytest.fixture
def items():
    return [
        {"k": c.key, "n": c.name, "t": sorted({t for _, t in c.listings}), "o": False}
        for c in companies.catalog().values()
    ]


@pytest.mark.parametrize("text, key", [
    ("aem.to", "agnico-eagle-mines"), ("NYSE: AEM", "agnico-eagle-mines"),
    ("A1M.AX", "aic-mines"), ("Agnicó", "agnico-eagle-mines"), ("silver abra", None),
    ("brasilver", "abrasilver-resource"), ("abra silver", "abrasilver-resource"),
    ("EAGLE agnico", "agnico-eagle-mines"), ("Alamos Gold Inc.", "alamos-gold"),
])
def test_ways_of_writing_a_company(items, text, key):
    found = [x["k"] for x in studies.find(items, text)]
    assert (found[:1] or [None])[0] == key


def test_exact_symbol_goes_first(items):
    assert studies.find(items, "ARA")[0]["k"] == "aclara-resources"


@pytest.mark.parametrize("text, key", [
    ("agnicco eagel", None), ("agnicco", "agnico-eagle-mines"),
    ("Abrasylver", "abrasilver-resource"), ("Alamos Gold Inc", "alamos-gold"),
])
def test_similar_names(items, text, key):
    found = [x["k"] for x in studies.close(items, text)]
    assert key in found if key else not found


def test_generic_words_suggest_nothing(items):
    assert studies.close(items, "gold mining corp") == [] == studies.close(items, "¿?")


def test_already_analysed_ones_are_offered(client, connected):  # noqa: F811
    _login(client)
    client.post("/analisis", data={**FORM, "compania": "Minera Ficticia"})
    assert "/analisis?compania=Minera+Ficticia" in client.get("/analisis?buscar=fictic").text
