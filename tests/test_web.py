import re
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from cartera import ai, auth, web
from cartera.models import (
    Account,
    Alert,
    AlertRule,
    Analysis,
    AnalysisSource,
    Entry,
    IdeaSearch,
    Instrument,
    NoteReview,
    Screen,
    SecFiling,
    SourceCopy,
    StudyNote,
    User,
    Video,
    VideoImage,
    Watch,
    Watchlist,
)

from .conftest import FLEX, PASSWORD

ORIGIN = {"origin": "http://testserver"}


@pytest.fixture
def client(user):
    web._failures.clear()
    with TestClient(web.create_app(), headers=ORIGIN) as c:
        yield c


def _login(client, email="ana@example.com", password=PASSWORD):
    return client.post("/entrar", data={"email": email, "password": password})


@pytest.mark.parametrize(
    "path", ["/", "/operaciones", "/importar", "/cuadre", "/valores", "/fiscalidad", "/analisis",
             "/mercado", "/sesion", "/seguimiento", "/ideas", "/alertas", "/guia",
             "/analisis/ejemplo", "/analisis/ejemplo/informe", "/ajustes"]
)
def test_private_pages(client, path):
    to = "/bienvenida" if path == "/" else "/entrar"
    assert client.get(path, follow_redirects=False).headers["location"] == to
    _login(client)
    assert client.get(path, follow_redirects=False).status_code == 200


def test_the_welcome_page_reads_no_data(client, monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("la presentación no necesita la base de datos")

    monkeypatch.setattr("sqlalchemy.orm.Session.execute", refuse)
    monkeypatch.setattr("sqlalchemy.orm.Session.get", refuse)
    page = client.get("/bienvenida")
    assert page.status_code == 200 and 'href="/entrar"' in page.text
    # La política de contenido bloquea los estilos en línea sin avisar.
    assert " style=" not in page.text + client.get("/entrar").text


def test_wrong_password_and_lockout(client):
    for _ in range(10):
        assert "incorrectos" in _login(client, password="mala").text
    assert "Demasiados intentos" in _login(client).text


def test_other_origin_is_refused(client):
    _login(client)
    for origin in ("https://malo.example", ""):
        assert client.post("/cuentas", data={"nombre": "X"}, headers={"origin": origin}) \
            .status_code == 403


def test_flex_upload_and_classification(client, session):
    _login(client)
    page = client.post("/importar/flex", files={"archivo": ("i.xml", FLEX)})
    assert "9 apuntes nuevos" in page.text
    assert "Los 2 valores cuadran" in page.text
    inst = session.scalars(select(Instrument).where(Instrument.symbol == "ORO.F")).one()
    client.post(f"/valores/{inst.id}", data={"metal": "Oro", "country": "Canadá"})
    client.post("/importar/flex", files={"archivo": ("i.xml", FLEX)})
    session.refresh(inst)
    assert (inst.metal, inst.country) == ("Oro", "Canadá")


def test_bad_upload_saves_nothing(client, session):
    _login(client)
    bad = FLEX.replace(b'transactionID="701"', b"")
    assert "transactionID" in client.post("/importar/flex", files={"archivo": ("i", bad)}).text
    assert session.scalars(select(Entry)).all() == []


def test_void_keeps_history(client, session):
    _login(client)
    client.post("/cuentas", data={"nombre": "Banco"})
    account = session.scalars(select(Account)).one()
    row = {"cuenta": account.id, "fecha": "2026-02-01", "tipo": "compra", "simbolo": "ABC",
           "divisa": "EUR", "cantidad": "10", "precio": "2"}
    assert "Operación guardada" in client.post("/operaciones", data=row).text
    entry = session.scalars(select(Entry)).one()
    assert "Anulada" in client.post(f"/operaciones/{entry.id}/anular").text
    assert "ABC" not in client.get("/").text


AI = ai.Settings(
    "openai", "https://ia.example", "modelo", Decimal(1), Decimal(5), Decimal(5), "clave",
)


def test_users_cannot_touch_each_other(client, session, monkeypatch):
    _login(client)
    client.post("/importar/flex", files={"archivo": ("i.xml", FLEX)})
    entry = session.scalars(select(Entry)).first()
    inst = session.scalars(select(Instrument)).first()
    account = session.scalars(select(Account)).one()
    analysis = Analysis(
        user_id=account.user_id, company="Privada", share_price=1, currency="CAD", fx=1,
        status="draft", provider="", model="", steps={},
    )
    session.add(analysis)
    session.flush()
    copy = SourceCopy(id="a" * 32, kind="pdf", body=b"%PDF-privado")
    paper = AnalysisSource(analysis_id=analysis.id, title="Leído", body="x", copy_id=copy.id)
    session.add_all([copy, paper])
    watch = Watch(user_id=account.user_id, company_key="cameco", name="Seguida")
    watchlist = Watchlist(user_id=account.user_id, name="Cartera privada", watches=[watch])
    video = Video(
        user_id=account.user_id, company_key="cameco", youtube_id="a" * 11, title="Vídeo privado",
        channel="", favorite=True, newest=0, fetched_at=datetime.now(UTC),
    )
    session.add_all([watch, watchlist, video])
    session.flush()
    session.add(VideoImage(video_id=video.id, body=b"privada", fetched_at=datetime.now(UTC)))
    note = SecFiling(
        accession="0000000000-26-000001", company_key="cameco", cik=1, form="6-K",
        filed_on=date(2026, 12, 1), title="", body="", cut=False, topics=[],
    )
    session.add(note)
    session.flush()
    review = NoteReview(
        user_id=account.user_id, accession=note.accession, provider="", model="", cost=0,
        result={"titular": "Lectura privada", "importancia": "baja"},
    )
    session.add(review)
    search = IdeaSearch(
        user_id=account.user_id, day=date(2026, 12, 1), rules=1,
        filters={"metal": "", "market": ""}, ideas=[], apart=[], scores={}, coverage={},
    )
    session.add(search)
    screen = Screen(user_id=account.user_id, name="Mi búsqueda", query="metal=Oro", seen=[])
    session.add(screen)
    rule = AlertRule(user_id=account.user_id, kind="nota", since=date(2026, 12, 1))
    session.add(rule)
    session.flush()
    alert = Alert(
        user_id=account.user_id, rule_id=rule.id, kind="nota", mark="x", day=date(2026, 12, 1),
        facts={"name": "Aviso privado", "title": "", "topic": "", "link": ""},
    )
    session.add(alert)
    session.add(User(email="b@example.com", password_hash=auth.hash_password(PASSWORD)))
    session.commit()
    client.post("/salir")
    _login(client, "b@example.com")
    assert "ORO.F" not in client.get("/").text + client.get("/operaciones").text
    assert client.post(f"/operaciones/{entry.id}/anular").status_code == 404
    for action in ("revisar", "anular"):
        marked = {"accion": action, "marcada": entry.id}
        assert client.post("/operaciones/marcadas", data=marked).status_code == 404
    session.refresh(entry)
    assert entry.voided_at is None
    assert "Mi búsqueda" not in client.get("/screener").text
    assert client.post(f"/screener/{screen.id}/vista").status_code == 404
    assert client.post(f"/screener/{screen.id}/borrar").status_code == 404
    assert client.post(f"/valores/{inst.id}", data={}).status_code == 404
    assert client.get(f"/compania/{inst.id}").status_code == 404
    assert client.post(f"/cuadre/{account.id}/{inst.id}", data={}).status_code == 404
    project = f"/valores/{inst.id}/proyecto"
    form = {"nombre": "X", "metales": "Oro", "pais": "X", "fase": "Exploración"}
    assert client.get(project).status_code == 404
    assert client.post(project, data=form).status_code == 404
    assert client.post(f"{project}/ocultar", data={"clave": "x"}).status_code == 404
    assert client.post(f"{project}/restaurar", data={"clave": "x"}).status_code == 404
    assert client.post(f"/valores/{inst.id}/compania", data={}).status_code == 404
    typed = {"proyecto": "mcarthur-river-y-key-lake", "coordenadas": "57.76, -105.05"}
    for key in ("cameco", f"valor:{inst.id}"):
        assert client.get(f"/ubicaciones?compania={key}").status_code == 404
        assert client.post("/ubicaciones", data={"compania": key} | typed).status_code == 404
        assert client.post("/ubicaciones/buscar", data={"compania": key}).status_code == 404
        fact = {"compania": key, "proyecto": "mcarthur-river-y-key-lake", "dato": "tipo"}
        assert client.post("/ubicaciones/dato", data=fact).status_code == 404
    assert client.post(
        f"/valores/{inst.id}/precio", data={"fecha": "2026-01-01", "precio": "1"}
    ).status_code == 404
    assert client.post(f"/compania/{inst.id}/seguir").status_code == 404
    assert "Cameco" not in client.get("/").text + client.get("/seguimiento").text
    assert client.get(f"/seguimiento/{watch.id}").status_code == 404
    assert client.post(f"/seguimiento/{watch.id}/nota", data={"nota": "x"}).status_code == 404
    assert client.post(f"/seguimiento/{watch.id}/quitar").status_code == 404
    monkeypatch.setenv("YOUTUBE_KEY", "x")
    for path in (f"/seguimiento/{watch.id}/videos", f"/compania/{inst.id}/videos"):
        assert client.post(path, data={"texto": "x"}).status_code == 404
    assert client.post(f"/videos/{video.id}/favorito").status_code == 404
    assert client.get(f"/videos/{video.id}/miniatura").status_code == 404
    session.refresh(video)
    assert video.favorite
    client.post("/seguimiento", data={"clave": "cameco"})
    mine = session.scalars(select(Watch.id).where(Watch.user_id != account.user_id)).one()
    assert "Vídeo privado" not in client.get(f"/seguimiento/{mine}?favoritos=1").text
    client.post(f"/seguimiento/{mine}/quitar")
    client.post("/seguimiento/carteras", data={"nombre": "De B"})
    own = session.scalars(select(Watchlist.id).where(Watchlist.name == "De B")).one()
    theirs = {"cartera": watchlist.id}
    for path, form in (
        (f"/seguimiento/{watch.id}/carteras", {"cartera": own}),
        (f"/seguimiento/carteras/{watchlist.id}/nombre", {"nombre": "x"}),
        (f"/seguimiento/carteras/{watchlist.id}/borrar", {}),
        ("/seguimiento", theirs | {"clave": "cameco"}),
        ("/seguimiento/marcadas", theirs | {"accion": "quitar", "marcada": watch.id}),
        ("/seguimiento/marcadas", {"accion": "copiar", "destino": own, "marcada": watch.id}),
        ("/seguimiento/marcadas", {"accion": "copiar", "destino": watchlist.id}),
    ):
        assert client.post(path, data=form).status_code == 404, path
    assert client.get(f"/seguimiento?cartera={watchlist.id}").status_code == 404
    assert "Cartera privada" not in client.get("/seguimiento").text + client.get("/screener").text
    assert "Lectura privada" not in client.get(f"/noticias/{note.accession}").text
    assert client.post(f"/noticias/lecturas/{review.id}/borrar").status_code == 404
    assert f"/ideas/{search.id}" not in client.get("/ideas").text
    assert client.get(f"/ideas/{search.id}").status_code == 404
    assert client.post(f"/ideas/{search.id}/borrar").status_code == 404
    here = f"/analisis/{analysis.id}"
    analysis.status = "done"
    session.commit()
    monkeypatch.setattr(web.ai, "settings_for", lambda user, slot="": AI)
    assert client.get("/ayuda", params={"pantalla": here}).status_code == 404
    asked = {"pregunta": "¿Qué dice?", "pantalla": here, "incluir": True}
    assert client.post("/ayuda", json=asked).status_code == 404
    assert "Aviso privado" not in client.get("/alertas").text + client.get("/").text
    assert client.get("/alertas/nuevas").json()["count"] == 0
    client.post("/alertas/leidas", data={"hasta": alert.id})
    session.refresh(alert)
    assert alert.read_at is None
    assert client.post(f"/alertas/{alert.id}/leida").status_code == 404
    assert client.post(f"/alertas/{alert.id}/silenciar").status_code == 404
    rules = f"/alertas/reglas/{rule.id}"
    assert client.post(rules, data={"valor": "1"}).status_code == 404
    assert client.post(f"{rules}/estado", data={"accion": "apagar"}).status_code == 404
    assert client.post(f"{rules}/oir", data={"clave": "x"}).status_code == 404
    assert client.post(f"{rules}/borrar").status_code == 404
    assert client.post("/alertas", data={
        "tipo": "nivel", "para": f"valor:{inst.id}", "valor": "1", "lado": "above",
    }).status_code == 400
    assert "Privada" not in client.get("/analisis").text
    assert client.get(f"/analisis/{analysis.id}").status_code == 404
    assert client.post(f"/analisis/{analysis.id}/enviar").status_code == 404
    assert client.get(
        f"/analisis/{analysis.id}/curva?metal=1&impuesto=30"
    ).status_code == 404
    assert client.get(f"/analisis/{analysis.id}/informe").status_code == 404
    assert client.get(f"/analisis/{analysis.id}/documentos/{paper.id}").status_code == 404
    assert client.get(f"/analisis/{analysis.id}/documentos/{paper.id}/archivo").status_code == 404
    assert client.get(f"/analisis/{analysis.id}/informe?tipo=completo").status_code == 404
    assert client.post(f"/analisis/{analysis.id}/portada").status_code == 404
    for part in ("conclusion", "geologia"):
        typed = {"texto": "Ajena"}
        assert client.post(f"/analisis/{analysis.id}/notas/{part}", data=typed).status_code == 404
    assert session.scalars(select(StudyNote)).all() == []
    assert client.post(f"/analisis/{analysis.id}/traducir").status_code == 404
    assert client.post(f"/analisis/{analysis.id}/buscar").status_code == 404
    assert client.post(f"/analisis/{analysis.id}/borrar").status_code == 404
    assert client.post(f"/analisis/{analysis.id}/actualizar", data={}).status_code == 404
    assert client.post(f"/analisis/{analysis.id}/entero").status_code == 404
    assert client.post(f"/analisis/{analysis.id}/otra-ia", data={"ia": ""}).status_code == 404
    assert client.get(f"/analisis/comparar?a={analysis.id}").status_code == 404
    assert client.post(
        f"/analisis/{analysis.id}/repetir", data={"desde": "contrario"}
    ).status_code == 404
    assert "No encuentro esa" in client.get(f"/analisis?clave=valor:{inst.id}").text
    assert client.post(
        "/importar/csv", data={"cuenta": account.id}, files={"archivo": ("a.csv", b"x")}
    ).status_code == 404


def test_entries_can_be_paged_and_filtered(client, session, monkeypatch):
    monkeypatch.setattr(web.portfolio, "PAGE_SIZE", 4)
    _login(client)
    client.post("/importar/flex", files={"archivo": ("i.xml", FLEX)})
    first = client.get("/operaciones").text
    assert "9 operaciones" in first and "Página 1 de 3" in first
    last = client.get("/operaciones?pagina=3").text
    oldest = min(session.scalars(select(Entry.trade_date)))
    assert f"La más antigua es del {oldest:%d/%m/%Y}" in first and f"<td>{oldest:%d/%m/%Y}" in last
    found = client.get("/operaciones?valor=cobf&desde=2026-03-01&hasta=2026-03-01").text
    assert "1 operación." in found and "ORO.F" not in found
    assert "1 operación." not in client.get("/operaciones?valor=%25").text
    assert "no reconocida" in client.get("/operaciones?desde=ayer").text
    assert client.get("/operaciones?revisar=1").status_code == 200


def _to_review(client, session, monkeypatch) -> list[int]:
    monkeypatch.setattr(web.portfolio, "PAGE_SIZE", 4)
    _login(client)
    client.post("/importar/flex", files={"archivo": ("i.xml", FLEX)})
    newest = select(Entry).order_by(Entry.trade_date.desc(), Entry.id.desc())
    entries = session.scalars(newest).all()
    for e in entries:
        e.review = "Comprueba este apunte."
    session.commit()
    return [e.id for e in entries]


def _pending(session) -> set[int]:
    return set(session.scalars(select(Entry.id).where(Entry.review.is_not(None))))


@pytest.mark.parametrize("action", ["revisada", "anular"])
def test_filter_survives_an_action_on_an_entry(client, session, monkeypatch, action):
    ids = _to_review(client, session, monkeypatch)
    here = "/operaciones?revisar=1&desde=2020-01-01&pagina=2"
    done = client.post(
        f"/operaciones/{ids[4]}/{action}", headers={"referer": f"http://testserver{here}"},
        follow_redirects=False,
    )
    assert done.headers["location"] == here


@pytest.mark.parametrize("referer", [
    "", "https://otra.example/operaciones?revisar=1", "http://testserver/valores?valor=1",
])
def test_an_action_from_elsewhere_goes_to_the_whole_list(client, session, monkeypatch, referer):
    ids = _to_review(client, session, monkeypatch)
    done = client.post(
        f"/operaciones/{ids[0]}/revisada", headers={"referer": referer}, follow_redirects=False,
    )
    assert done.headers["location"] == "/operaciones"


def test_several_entries_are_reviewed_at_once(client, session, monkeypatch):
    ids = _to_review(client, session, monkeypatch)
    here = "/operaciones?revisar=1"
    assert client.get(here).text.count('name="marcada"') == 4
    page = client.post(
        "/operaciones/marcadas", data={"accion": "revisar", "marcada": ids[:3]},
        headers={"referer": f"http://testserver{here}"},
    )
    assert str(page.url).endswith(here)
    assert "Operaciones marcadas como revisadas: 3." in page.text and "6 operaciones" in page.text
    assert _pending(session) == set(ids[3:])
    again = client.post("/operaciones/marcadas", data={"accion": "revisar", "marcada": ids[:3]})
    assert "Ninguna de las seleccionadas estaba por revisar." in again.text


def test_several_entries_are_voided_at_once(client, session, monkeypatch):
    ids = _to_review(client, session, monkeypatch)
    page = client.post("/operaciones/marcadas", data={"accion": "anular", "marcada": ids[:2]}).text
    assert "Operaciones anuladas: 2." in page
    # Lo anulado ya no se puede seleccionar.
    assert page.count('name="marcada"') == 2
    gone = set(session.scalars(select(Entry.id).where(Entry.voided_at.is_not(None))))
    assert gone == set(ids[:2])


def test_nothing_selected_changes_nothing(client, session, monkeypatch):
    ids = _to_review(client, session, monkeypatch)
    page = client.post("/operaciones/marcadas", data={"accion": "revisar"}).text
    assert "Selecciona antes alguna operación." in page
    assert _pending(session) == set(ids)


def test_emptying_the_last_page_shows_the_previous_one(client, session, monkeypatch):
    ids = _to_review(client, session, monkeypatch)
    page = client.post(
        "/operaciones/marcadas", data={"accion": "revisar", "marcada": ids[8:]},
        headers={"referer": "http://testserver/operaciones?revisar=1&pagina=3"},
    ).text
    assert "Página 2 de 2" in page and "No hay operaciones" not in page


def test_entries_can_be_filtered_by_several_kinds(client, session, monkeypatch):
    ids = _to_review(client, session, monkeypatch)
    kinds = dict(session.execute(select(Entry.id, Entry.kind)).all())
    for chosen in (["sell"], ["buy", "dividend"]):
        monkeypatch.setattr(web.portfolio, "PAGE_SIZE", 200)
        page = client.get("/operaciones", params={"tipo": chosen}).text
        shown = {int(x) for x in re.findall(r'name="marcada" value="(\d+)"', page)}
        assert shown == {i for i in ids if kinds[i] in chosen} != set()
        ticked = re.findall(r'name="tipo" value="(\w+)" checked', page)
        assert sorted(ticked) == sorted(chosen)
    # Al pasar de página siguen todos los tipos.
    monkeypatch.setattr(web.portfolio, "PAGE_SIZE", 1)
    page = client.get("/operaciones?tipo=buy&tipo=dividend").text
    assert "/operaciones?tipo=buy&amp;tipo=dividend&pagina=2" in page
    # Un tipo que no existe no filtra nada.
    assert "9 operaciones" in client.get("/operaciones?tipo=nada").text
