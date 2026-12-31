"""El menú según lo configurado y las invitaciones a encender lo que falta."""

import re

import pytest

from cartera import connections, tabs
from cartera.models import User

from .test_keys import AI, _save, store  # noqa: F401
from .test_web import _login, client  # noqa: F401


def _labels(user: User) -> list[tuple[str, str]]:
    return [(t.label, t.state) for t in tabs.menu(user)]


def test_what_works_goes_first(store, monkeypatch, session, user):  # noqa: F811
    assert _labels(user) == [
        ("Cartera", ""), ("Screener", ""), ("Ideas", ""), ("Mercado", ""), ("Fiscalidad", ""),
        ("Seguimiento", tabs.LOCKED), ("Análisis", tabs.LOCKED),
    ]
    user.tax_country = "FR"
    monkeypatch.setenv("SEC_CONTACT", "a@example.com")
    assert _labels(user)[1] == ("Seguimiento", "")
    assert _labels(user)[-1] == ("Fiscalidad", tabs.SOON)


def test_order_is_the_usual_one_when_all_is_on(store, monkeypatch, user):  # noqa: F811
    monkeypatch.setattr(connections, "on", lambda key, user: True)
    assert [(t.url, t.label) for t in tabs.menu(user)] == list(tabs.TABS)


def test_every_connector_explains_itself():
    for s in connections.SERVICES.values():
        assert s.group in connections.GROUPS and s.feature and s.where and s.price and s.tag, s.key


def test_settings_show_connectors_by_group(store, client):  # noqa: F811
    _login(client)
    page = client.get("/ajustes?abrir=finnhub").text
    places = [page.index(f"<h3>{title}</h3>") for title, _ in connections.GROUPS.values()]
    assert places == sorted(places)
    assert page.index('id="finnhub"') < places[1] < page.index('id="ibkr"') < places[2]
    assert re.findall(r'id="(\w+)" open', page) == ["finnhub"]


SCREENS = {
    "/": "ibkr", "/seguimiento": "sec", "/screener": "eodhd", "/ideas": "finnhub",
    "/mercado": "finnhub", "/analisis": "ia",
}


@pytest.mark.parametrize(("url", "key"), SCREENS.items())
def test_screens_offer_the_missing_connector(store, client, url, key):  # noqa: F811
    _login(client)
    assert f'href="/ajustes?abrir={key}#{key}"' in client.get(url).text


def test_it_goes_away_once_it_is_on(store, client):  # noqa: F811
    _login(client)
    assert "(por activar)" in client.get("/").text
    _save(client, "ia", **AI)
    _save(client, "sec", SEC_CONTACT="a@example.com")
    assert "(por activar)" not in client.get("/").text
    assert "abrir=ia" not in client.get("/analisis").text


def test_other_accounts_do_not_learn_what_is_set(store, client, session, user):  # noqa: F811
    session.add(User(email="b@example.com", password_hash=user.password_hash))
    session.commit()

    def seen() -> list[str]:
        _login(client, "b@example.com")
        # «Mercado» lleva la hora en que se pide.
        return [re.sub(r'"ahora": ?\d+', "", client.get(url).text)
                for url in SCREENS if url != "/seguimiento"]

    before = seen()
    assert not any("/ajustes?abrir=" in page for page in before)
    assert "quien administra esta instalación" in before[-1]
    _login(client)
    _save(client, "ia", **AI)
    _save(client, "finnhub", FINNHUB_KEY="clave-inventada")
    assert seen() == before


def test_a_broker_without_keys_goes_to_its_page(store, client):  # noqa: F811
    _login(client)
    page = client.get("/ajustes").text
    assert 'href="/importar#degiro"' in page and "/ajustes/claves/degiro" not in page
    assert _save(client, "degiro").status_code == 404 and not store.exists()
