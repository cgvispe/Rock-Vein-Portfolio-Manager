"""Los vídeos de YouTube: qué se envía y cuándo, qué se guarda y durante cuánto."""

from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import func, select

from cartera import videos
from cartera.models import Instrument, Symbol, Video, VideoImage, VideoSearch, Watch

from .conftest import FLEX
from .test_web import _login, client  # noqa: F401

NOW = datetime(2026, 12, 31, 9, tzinfo=UTC)
KEY = "clave-secreta-de-youtube"
JPEG = b"\xff\xd8\xff miniatura"
ID = {x: x * 11 for x in "abcdef"}


def item(name, title="Análisis", day=1, search=True):
    code = ID.get(name, name)
    return {
        "id": {"kind": "youtube#video", "videoId": code} if search else code,
        "snippet": {"title": title, "channelTitle": "Canal", "publishedAt":
                    f"2026-12-{day:02}T10:00:00Z", "thumbnails": {"medium": {
                        "url": f"https://i.ytimg.com/vi/{code}/mqdefault.jpg"}}},
    }


@pytest.fixture
def youtube(monkeypatch):
    """YouTube con respuestas inventadas. Anota lo que se le pide."""
    monkeypatch.setenv("YOUTUBE_KEY", KEY)
    asked, answers = [], {"date": [], "relevance": [], "videos": [], "images": []}

    def answer(request):
        if request.url.host == "i.ytimg.com":
            answers["images"].append(request)
            return httpx.Response(200, content=JPEG)
        asked.append(request)
        found = answers[request.url.params.get("order", "videos")]
        return found if isinstance(found, httpx.Response) else httpx.Response(
            200, json={"items": found})

    real = httpx.Client
    monkeypatch.setattr(
        videos.httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(answer), **kw),
    )
    return asked, answers


def follow(client, session):  # noqa: F811
    _login(client)
    client.post("/seguimiento", data={"clave": "cameco"})
    return f"/seguimiento/{session.scalars(select(Watch.id)).one()}"


def refused(status, reason):
    return httpx.Response(status, json={"error": {
        "message": "secreto de Google", "errors": [{"reason": reason}],
    }})


def test_what_is_suggested():
    ask = videos.suggestion
    assert ask("Hudbay Minerals", [("TSX", "HBM")], True) == '"Hudbay Minerals"|"TSX HBM"'
    both = [("TSX", "CCO"), ("TSX", "CCO"), ("NYSE", "CCJ"), ("ASX", "XXX")]
    assert ask("Cameco", both, True) == '"Cameco" mining|"TSX CCO"|"NYSE CCJ"'
    assert ask("ORO FICTICIO CORP.", [("TSX", "ORO.F")], False) == '"ORO FICTICIO"'
    assert ask("X", [], False) == '"X" stock'
    assert len(ask("Nombre " * 40, [("NYSE", "ABC")], True)) <= videos.LONGEST


def test_the_symbol_goes_with_its_exchange_or_not_at_all(client, session, youtube):  # noqa: F811
    page = follow(client, session)
    market = "&#34;Cameco&#34; mining"
    assert f'value="{market}"' in client.get(page).text  # solo consta el país
    session.add(Symbol(code="CT", kind="Common Stock", symbol="CCO", name="CAMECO CORP",
                       seen_on=NOW.date()))
    session.commit()
    better = f'value="{market}|&#34;TSX CCO&#34;"'
    assert better in client.get(page).text
    # La propuesta anterior, con el símbolo suelto, se cambia; lo escrito a mano, no.
    client.post(f"{page}/videos", data={"texto": '"Cameco" mining|"CCO stock"'})
    assert better in client.get(page).text
    client.post(f"{page}/videos", data={"texto": 'uranio|"CCO stock"'})
    assert 'value="uranio|&#34;CCO stock&#34;"' in client.get(page).text


@pytest.mark.parametrize(("text", "shown"), [
    ("PT15M51S", "15:51"), ("PT1H2M3S", "1:02:03"), ("PT9S", "0:09"), ("P1DT1H", "25:00:00"),
    ("P0D", None), (None, None), ("quince minutos", None),
])
def test_length(text, shown):
    seconds = videos._seconds(text)
    assert (videos.clock(seconds) if seconds else None) == shown


def test_length_is_shown(client, session, youtube):  # noqa: F811
    asked, answers = youtube
    answers["date"] = [item("a", "Uno"), item("b", "Directo")]
    answers["videos"] = [item("a", "Uno", 1, False) | {"contentDetails": {"duration": "PT15M51S"}},
                         item("b", "Directo", 1, False) | {"contentDetails": {}}]
    text = client.post(f"{follow(client, session)}/videos", data={"texto": "x"}).text
    assert text.count('title="Duración"') == 1 and ">15:51<" in text
    assert asked[-1].url.params["part"] == "snippet,contentDetails"
    assert asked[-1].url.params["id"] == f"{ID['a']},{ID['b']}"


def test_off_until_there_is_a_key(client, session):  # noqa: F811
    page = follow(client, session)
    text = client.get(page).text
    assert "Buscar vídeos</button>" not in text and "/ajustes?abrir=youtube#youtube" in text
    assert client.post(f"{page}/videos", data={"texto": "x"}).status_code == 404


def test_nothing_is_sent_until_the_button(client, session, youtube, caplog):  # noqa: F811
    asked, answers = youtube
    answers["date"] = [item("a", "Oro &amp; <b>uranio</b>", 30), item("b", "Entrevista", 20)]
    answers["relevance"] = [item("b", "Entrevista", 20), item("c", "Informe", 5)]
    page = follow(client, session)
    text = client.get(page).text
    assert "Buscar vídeos</button>" in text and "&#34;Cameco&#34; mining" in text
    assert asked == []

    text = client.post(f"{page}/videos", data={"texto": " mi  texto "}).text
    assert [r.url.params["q"] for r in asked[:2]] == ["mi texto"] * 2  # y la duración
    for request in asked:
        assert request.url.host == "youtube.googleapis.com" and KEY not in str(request.url)
        assert request.headers["x-goog-api-key"] == KEY
    assert "Oro &amp; &lt;b&gt;uranio&lt;/b&gt;" in text and KEY not in text + caplog.text
    assert f"https://www.youtube.com/watch?v={ID['a']}" in text
    assert text.index("uranio") < text.index("Entrevista") and "Informe" not in text
    text = client.get(f"{page}?videos=relevantes").text
    assert text.index("Entrevista") < text.index("Informe") and "Oro &amp;" not in text

    # Abrir la ficha o repetir lo mismo enseguida no gasta consultas.
    client.post(f"{page}/videos", data={"texto": "mi texto"})
    assert len(asked) == 3


def test_favorites_are_filtered_and_survive_a_new_search(client, session, youtube):  # noqa: F811
    asked, answers = youtube
    answers["date"] = answers["relevance"] = [item("a", "Uno"), item("b", "Dos", 9)]
    page = follow(client, session)
    client.post(f"{page}/videos", data={"texto": "x"})
    ids = dict(session.execute(select(Video.youtube_id, Video.id)).all())
    # Vuelve a la misma vista desde la que se marcó.
    here = f"{page}?videos=relevantes"
    found = client.post(f"/videos/{ids[ID['a']]}/favorito", follow_redirects=False,
                        headers={"referer": f"http://testserver{here}"})
    assert found.headers["location"] == f"{here}#videos"
    text = client.get(f"{page}?favoritos=1").text
    assert "Uno" in text and "Dos" not in text

    answers.update(date=[item("c", "Tres")], relevance=[], videos=[item("a", "Uno, v2", 1, False)])
    text = client.post(f"{page}/videos", data={"texto": "y"}).text
    assert "Tres" in text and "Uno" not in text and "Dos" not in text
    assert asked[-1].url.params["id"] == f"{ID['c']},{ID['a']}" and "Uno, v2" in client.get(
        f"{page}?favoritos=1").text
    assert session.scalar(select(func.count()).select_from(Video)) == 2

    # Si YouTube ya no lo da, no se enseña lo que decía.
    answers["videos"] = []
    client.post(f"{page}/videos", data={"texto": "z"})
    text = client.get(f"{page}?favoritos=1").text
    assert "sin datos recientes" in text and "Uno, v2" not in text


@pytest.mark.parametrize(("status", "reason", "message"), [
    (400, "API_KEY_INVALID", "Google no acepta la clave"),
    (403, "quotaExceeded", "Se han acabado las consultas"),
    (429, "", "Se han acabado las consultas"),
    (403, "accessNotConfigured", "Falta activar «YouTube Data API v3»"),
    (500, "", "error 500"),
])
def test_a_failure_is_explained_and_loses_nothing(
    client, session, youtube, caplog, status, reason, message,  # noqa: F811
):
    asked, answers = youtube
    answers["date"] = [item("a", "Uno")]
    page = follow(client, session)
    client.post(f"{page}/videos", data={"texto": "x"})
    answers["relevance"] = refused(status, reason)
    text = client.post(f"{page}/videos", data={"texto": "y"}).text
    assert message in text and "Uno" in text and 'value="y"' in text
    assert "secreto de Google" not in text + caplog.text
    answers["relevance"] = []
    assert message not in client.post(f"{page}/videos", data={"texto": "y"}).text


def test_strange_answers(youtube, session, user):
    _, answers = youtube
    answers["date"] = [item("../../../x"), item("a"), item("a")]
    videos.search(session, user, "k", {"k"}, "x", NOW)
    assert session.scalars(select(Video.youtube_id)).all() == [ID["a"]]
    answers["date"] = [{"id": {}}]
    videos.search(session, user, "k", {"k"}, "y", NOW)
    assert session.scalars(select(VideoSearch.error)).one() == videos.STRANGE


def test_data_lasts_thirty_days(youtube, session, user):
    _, answers = youtube
    answers["date"] = [item("a", "Uno"), item("b", "Dos")]
    videos.search(session, user, "k", {"k"}, "x", NOW)
    session.scalars(select(Video).where(Video.youtube_id == ID["a"])).one().favorite = True
    session.commit()
    videos.tidy(NOW + timedelta(days=29))
    assert session.scalar(select(func.count()).select_from(Video)) == 2
    videos.tidy(NOW + timedelta(days=30, minutes=1))
    session.expire_all()
    kept = session.scalars(select(Video)).one()  # solo qué vídeo es
    assert (kept.youtube_id, kept.title, kept.channel, kept.published_at) == (
        ID["a"], "", "", None)


def test_own_company_keeps_its_videos_when_it_joins_the_catalog(  # noqa: F811
    client, session, youtube,  # noqa: F811
):
    _, answers = youtube
    answers["date"] = answers["relevance"] = [item("a", "Uno")]
    _login(client)
    client.post("/importar/flex", files={"archivo": ("i.xml", FLEX)})
    inst = session.scalars(select(Instrument).where(Instrument.symbol == "ORO.F")).one()
    page = f"/compania/{inst.id}"
    assert "Uno" in client.post(f"{page}/videos", data={"texto": "x"}).text
    client.post(f"/videos/{session.scalars(select(Video.id)).one()}/favorito")
    client.post(f"/valores/{inst.id}/compania", data={"compania": "cameco"})
    assert "Uno" in client.get(f"{page}?favoritos=1").text
    client.post(f"{page}/videos", data={"texto": "otra"})
    session.expire_all()
    kept = session.scalars(select(Video)).one()
    assert (kept.company_key, kept.favorite) == ("cameco", True)
    assert session.scalars(select(VideoSearch.company_key)).one() == "cameco"


def test_pictures_come_with_the_search_and_not_with_the_page(client, session, youtube):  # noqa: F811
    _, answers = youtube
    answers["date"] = [item("a", "Uno"), item("b", "Dos", 9)]
    page = follow(client, session)
    client.post(f"{page}/videos", data={"texto": "x"})
    assert len(answers["images"]) == 2
    assert all("x-goog-api-key" not in r.headers for r in answers["images"])
    text, ids = client.get(page).text, session.scalars(select(Video.id)).all()
    assert "ytimg" not in text and all(f'src="/videos/{n}/miniatura"' in text for n in ids)
    found = client.get(f"/videos/{ids[0]}/miniatura")
    assert (found.content, found.headers["content-type"]) == (JPEG, "image/jpeg")
    client.post(f"{page}/videos", data={"texto": "y"})  # las que ya están no se piden otra vez
    assert len(answers["images"]) == 2
    answers["date"] = []
    client.post(f"{page}/videos", data={"texto": "z"})
    assert session.scalars(select(VideoImage.video_id)).all() == []


@pytest.mark.parametrize(("address", "answer"), [
    ("https://otra.example/vi/a.jpg", httpx.Response(200, content=JPEG)),
    ("https://i.ytimg.com.otra.example/a.jpg", httpx.Response(200, content=JPEG)),
    ("http://i.ytimg.com/a.jpg", httpx.Response(200, content=JPEG)),
    ("https://i.ytimg.com/a.jpg", httpx.Response(404, content=JPEG)),
    ("https://i.ytimg.com/a.jpg", httpx.Response(200, content=b"<svg onload=x>")),
    ("https://i.ytimg.com/a.jpg", httpx.Response(200, content=JPEG + b"x" * videos.MAX_IMAGE)),
])
def test_only_a_picture_from_youtube_is_kept(address, answer):
    with httpx.Client(transport=httpx.MockTransport(lambda request: answer)) as web:
        assert videos._image(web, address) is None


def test_a_picture_also_lasts_thirty_days(youtube, session, user):
    _, answers = youtube
    answers["date"] = [item("a", "Uno")]
    videos.search(session, user, "k", {"k"}, "x", NOW)
    session.scalars(select(Video)).one().favorite = True
    session.commit()
    videos.tidy(NOW + timedelta(days=29))
    assert session.scalars(select(VideoImage.body)).all() == [JPEG]
    videos.search(session, user, "k", {"k"}, "y", NOW + timedelta(days=16))
    assert len(answers["images"]) == 2  # pasada la mitad del plazo, se renueva
    videos.tidy(NOW + timedelta(days=47))
    assert session.scalars(select(VideoImage.body)).all() == []
