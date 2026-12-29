"""Lista de seguimiento."""

from sqlalchemy import select

from cartera import companies, watch
from cartera.models import Instrument, Watch, Watchlist

from .conftest import FLEX
from .test_companies import HUDBAY
from .test_web import _login, client  # noqa: F401


def _names(text):
    return [p.company.name for p in watch.search(text, companies.Own({}, {}))]


def test_search_by_name_symbol_metal_and_country():
    assert _names("cameco") == ["Cameco"]
    assert "Cameco" in _names("cco") and "Cameco" in _names("uranio canada")
    assert "Hudbay Minerals" in _names("cobre perú")
    assert _names("") == [] and _names("zzz") == []


def test_follow_note_and_unfollow(client, session):  # noqa: F811
    _login(client)
    assert "aparecerán aquí" in client.get("/").text
    assert "Ahora sigues a Cameco" in client.post("/seguimiento", data={"clave": "cameco"}).text
    assert "Ya seguías" in client.post("/seguimiento", data={"clave": "cameco"}).text
    saved = session.scalars(select(Watch)).one()
    page = client.post(f"/seguimiento/{saved.id}/nota", data={"nota": "Ojo <b>"}).text
    assert "Ojo &lt;b&gt;" in page and "Cigar Lake" in page and "No la tienes" in page
    assert "Cameco" in client.get("/").text and "La sigues" in client.get(
        "/seguimiento?buscar=cameco").text
    client.post(f"/seguimiento/{saved.id}/quitar")
    session.expire_all()
    assert session.scalars(select(Watch)).all() == []


def test_follow_outside_the_catalog(client, session):  # noqa: F811
    _login(client)
    form = {"nombre": "Minera Ficticia", "simbolo": " abc-f ", "mercado": "AU"}
    assert "Ahora sigues a Minera Ficticia" in client.post("/seguimiento", data=form).text
    saved = session.scalars(select(Watch)).one()
    assert saved.company_key == "libre:AU:ABC.F"
    assert "no está en el catálogo" in client.get(f"/seguimiento/{saved.id}").text
    # Si el símbolo escrito a mano está en el catálogo, se usa su ficha.
    market, symbol = companies.catalog()["cameco"].listings[0]
    client.post("/seguimiento", data={"nombre": "x", "simbolo": symbol, "mercado": market})
    assert "cameco" in session.scalars(select(Watch.company_key)).all()
    assert "Faltan" in client.post("/seguimiento", data=form | {"nombre": " "}).text
    assert client.post("/seguimiento", data=form | {"mercado": "XX"}).status_code == 400
    assert client.post("/seguimiento", data={"clave": "inventada"}).status_code == 400


def test_followed_company_that_is_held(client, session):  # noqa: F811
    """Al comprarla pasa a su ficha de cartera y no se repite en el panel."""
    _login(client)
    client.post("/seguimiento", data={"clave": "hudbay-minerals"})
    assert "aparecerán aquí" not in client.get("/").text
    client.post("/importar/flex", files={"archivo": ("i.xml", HUDBAY)})
    assert "aparecerán aquí" in client.get("/").text
    assert "En cartera" in client.get("/seguimiento").text
    saved = session.scalars(select(Watch)).one()
    inst = session.scalars(select(Instrument).where(Instrument.symbol == "HBM")).one()
    found = client.get(f"/seguimiento/{saved.id}", follow_redirects=False)
    assert found.headers["location"] == f"/compania/{inst.id}"
    assert "Dejar de seguir" in client.get(f"/compania/{inst.id}").text


def test_follow_from_the_company_page(client, session):  # noqa: F811
    _login(client)
    client.post("/importar/flex", files={"archivo": ("i.xml", FLEX)})
    inst = session.scalars(select(Instrument).where(Instrument.symbol == "ORO.F")).one()
    page = client.post(f"/compania/{inst.id}/seguir").text
    assert "Ahora sigues" in page and "Dejar de seguir" in page
    client.post(f"/compania/{inst.id}/seguir")
    assert session.scalars(select(Watch)).one().company_key == f"valor:{inst.id}"
    # Sigue siendo la misma si luego se le asigna una compañía del catálogo.
    client.post(f"/valores/{inst.id}/compania", data={"compania": "cameco"})
    assert "Dejar de seguir" in client.get(f"/compania/{inst.id}").text


def _lists(session):
    """Las compañías de cada cartera de seguimiento."""
    session.expire_all()
    return {
        x.name: sorted(w.company_key for w in x.watches)
        for x in session.scalars(select(Watchlist).order_by(Watchlist.id))
    }


def test_several_lists(client, session):  # noqa: F811
    _login(client)
    client.post("/seguimiento", data={"clave": "cameco"})
    assert _lists(session) == {"Principal": ["cameco"]}
    page = client.post("/seguimiento/carteras", data={"nombre": "  Oro   <i> "}).text
    assert "Oro &lt;i&gt;" in page and "está vacía" in page
    for wrong in ("oro <I>", " "):
        client.post("/seguimiento/carteras", data={"nombre": wrong})
    main, gold = session.scalars(select(Watchlist.id).order_by(Watchlist.id)).all()

    # La misma compañía en dos carteras es una sola, con su nota.
    form = {"clave": "cameco", "cartera": gold}
    assert "está ahora en" in client.post("/seguimiento", data=form).text
    assert "ya estaba en" in client.post("/seguimiento", data=form).text
    client.post("/seguimiento", data={"clave": "hudbay-minerals", "cartera": gold})
    assert _lists(session) == {"Principal": ["cameco"], "Oro <i>": ["cameco", "hudbay-minerals"]}
    assert "Hudbay" not in client.get(f"/seguimiento?cartera={main}").text
    both = client.get("/seguimiento").text
    assert "Hudbay" in both and both.count('name="marcada"') == 2

    ids = dict(session.execute(select(Watch.company_key, Watch.id)).all())
    move = {"cartera": gold, "destino": main, "marcada": list(ids.values())}
    client.post("/seguimiento/marcadas", data=move | {"accion": "mover"})
    assert _lists(session) == {"Principal": ["cameco", "hudbay-minerals"], "Oro <i>": []}
    client.post("/seguimiento/marcadas", data=move | {"accion": "mover", "destino": gold})
    assert _lists(session)["Oro <i>"] == ["cameco", "hudbay-minerals"]
    assert _lists(session)["Principal"] == ["cameco", "hudbay-minerals"]
    page = client.post("/seguimiento/marcadas", data={"accion": "copiar", "destino": main}).text
    assert "Marca antes" in page
    assert client.post("/seguimiento/marcadas", data={"accion": "quitar"}).status_code == 400

    # Desde la ficha se eligen todas a la vez, y nunca ninguna.
    here = f"/seguimiento/{ids['cameco']}/carteras"
    assert "Elige al menos una" in client.post(here).text
    client.post(here, data={"cartera": [gold]})
    assert _lists(session)["Principal"] == ["hudbay-minerals"]
    # Quitarla de la única en la que está es dejar de seguirla.
    client.post("/seguimiento/marcadas", data={
        "accion": "quitar", "cartera": gold, "marcada": list(ids.values()),
    })
    assert _lists(session) == {"Principal": ["hudbay-minerals"], "Oro <i>": []}
    assert session.scalars(select(Watch.company_key)).all() == ["hudbay-minerals"]


def test_rename_and_delete_a_list(client, session):  # noqa: F811
    _login(client)
    client.post("/seguimiento", data={"clave": "cameco"})
    client.post("/seguimiento/carteras", data={"nombre": "Otra"})
    main, other = session.scalars(select(Watchlist.id).order_by(Watchlist.id)).all()
    rename = f"/seguimiento/carteras/{main}/nombre"
    assert "Ya tienes" in client.post(rename, data={"nombre": "OTRA"}).text
    client.post(rename, data={"nombre": "Uranio"})
    saved = session.scalars(select(Watch.id)).one()
    client.post(f"/seguimiento/{saved}/nota", data={"nota": "Ojo"})
    # Lo que solo estaba en la borrada se conserva, con su nota.
    client.post(f"/seguimiento/carteras/{main}/borrar")
    assert _lists(session) == {"Otra": ["cameco"]}
    assert session.scalars(select(Watch.note)).one() == "Ojo"
    assert "única" in client.post(f"/seguimiento/carteras/{other}/borrar").text
    client.post("/seguimiento/carteras", data={"nombre": "Nueva"})
    client.post(f"/seguimiento/carteras/{other}/borrar", data={"dejar": "true"})
    assert _lists(session) == {"Nueva": []} and not session.scalars(select(Watch)).all()


def test_a_held_company_is_not_followed_twice(client, session):  # noqa: F811
    """Un valor suyo seguido antes de asignarle una compañía del catálogo es esa compañía."""
    _login(client)
    client.post("/importar/flex", files={"archivo": ("i.xml", FLEX)})
    inst = session.scalars(select(Instrument).where(Instrument.symbol == "ORO.F")).one()
    client.post(f"/compania/{inst.id}/seguir")
    client.post(f"/valores/{inst.id}/compania", data={"compania": "cameco"})
    client.post("/seguimiento/carteras", data={"nombre": "Otra"})
    other = session.scalars(select(Watchlist.id).where(Watchlist.name == "Otra")).one()
    client.post("/seguimiento", data={"clave": "cameco", "cartera": other})
    key = f"valor:{inst.id}"
    assert _lists(session) == {"Principal": [key], "Otra": [key]}
