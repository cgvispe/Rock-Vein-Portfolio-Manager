"""Los canales de noticias: qué se guarda, de quién habla cada nota y qué pasa si una web falla."""

from datetime import UTC, date, datetime, timedelta

import httpx
import pytest
from sqlalchemy import select

from cartera import wires
from cartera.models import SecFiling, WireFeed, WireNote

from .test_web import _login, client  # noqa: F401

NOW = datetime(2026, 12, 30, 18, tzinfo=UTC)
START = wires.start  # conftest lo sustituye: ninguna prueba sale a Internet
FEED = {f.key: f for f in wires.FEEDS}


def item(title, link, about="", at="Wed, 30 Dec 2026 12:00:00 GMT"):
    return (
        f"<item><title>{title}</title><link>{link}</link><pubDate>{at}</pubDate>"
        f"<description><![CDATA[{about}]]></description></item>"
    )


def rss(*items):
    return ('<rss version="2.0"><channel>'
            + "".join(items) + "</channel></rss>").encode()


def found(key, *items):
    return [(r["company_key"], r["title"]) for r in wires._read(FEED[key], rss(*items), NOW)]


NEWSFILE = "https://www.newsfilecorp.com/release/1"
WEEKLY = "https://www.miningweekly.com/article/1"


@pytest.fixture
def web(monkeypatch):
    """Las dos webs, con respuestas inventadas. Anota qué se pide."""
    asked, answers = [], {}

    def answer(request):
        asked.append(request)
        return answers.get(request.url.host, httpx.Response(200, content=rss()))

    real = httpx.Client
    monkeypatch.setattr(
        wires.httpx, "Client",
        lambda **kw: real(transport=httpx.MockTransport(answer), **kw),
    )
    return asked, answers


def test_a_note_belongs_to_the_company_that_signs_it():
    # Quien firma va primero; la otra compañía solo se menciona.
    text = ("Toronto (Newsfile Corp.) - Invented Metals Inc. (TSXV: ZZZZ) (OTCQB: ZZZZF) is "
            "pleased to report a deal with Barrick Mining (TSX: ABX).")
    assert found("newsfile", item("Invented Metals signs a deal", NEWSFILE, text)) == []
    text = "Denver - Newmont Corporation (NYSE: NEM) (ASX: NEM) announces"
    assert found("newsfile", item("Quarterly results", NEWSFILE, text)) == [
        ("newmont", "Quarterly results")]


def test_a_name_must_be_whole_and_places_are_not_companies():
    assert found("weekly-au", item("Newmont lifts output", WEEKLY)) == [
        ("newmont", "Newmont lifts output")]
    assert found("weekly-au", item("Newmontville reopens", WEEKLY)) == []
    assert found("weekly-au", item("Strike in Antofagasta port", WEEKLY)) == []
    assert len(found("weekly-au", item("Antofagasta plc lifts output", WEEKLY))) == 1


def test_only_what_is_safe_to_show_is_kept():
    ok = "Newmont lifts output"
    assert found("weekly-au", item(ok, "javascript:alert(1)")) == []
    assert found("weekly-au", item(ok, "https://otra.example/article")) == []
    assert found("weekly-au", item(ok, "https://www.miningweekly.com.otra.example/a")) == []
    assert found("weekly-au", item(ok, WEEKLY, at="ayer")) == []
    with pytest.raises(wires.WireError):
        wires._read(FEED["weekly-au"], b"<html>no</html>", NOW)
    with pytest.raises(wires.WireError):
        wires._read(FEED["weekly-au"], b'<!DOCTYPE a [<!ENTITY b "c">]><rss>&b;</rss>', NOW)


def test_one_web_failing_does_not_stop_the_others(session, web):
    asked, answers = web
    answers["www.miningweekly.com"] = httpx.Response(403)
    answers["feeds.newsfilecorp.com"] = httpx.Response(200, content=rss(
        item("Newmont lifts output", NEWSFILE)))
    session.add(WireNote(company_key="newmont", link="https://x", title="Vieja", source="Newsfile",
                         press=False, published_at=NOW - timedelta(days=200)))
    session.commit()
    for _ in range(2):  # leer dos veces lo mismo no lo repite
        wires.run(session, wires.FEEDS, NOW)
    assert [n.title for n in session.scalars(select(WireNote))] == ["Newmont lifts output"]
    assert wires.status(session)["failed"] == {
        "Mining Weekly": "No admite la lectura desde esta conexión."}
    # Siempre las mismas direcciones, sin nada de quien usa la aplicación.
    assert {str(r.url) for r in asked} == {str(httpx.URL(f.url)) for f in wires.FEEDS}
    assert {r.headers["user-agent"] for r in asked} == {wires.AGENT}


def test_each_feed_waits_its_turn(session):
    assert len(wires.due(session, NOW)) == len(wires.FEEDS)
    session.add_all(WireFeed(key=f.key, asked_at=NOW, error=None) for f in wires.FEEDS)
    session.commit()
    assert wires.due(session, NOW) == []
    assert [f.key for f in wires.due(session, NOW + timedelta(minutes=21))] == ["newsfile"]
    session.get(WireFeed, "newsfile").error = "Falló."
    session.commit()
    assert wires.due(session, NOW + timedelta(minutes=21)) == []
    assert wires.due(session, NOW + timedelta(minutes=1), asked=True) == []
    assert len(wires.due(session, NOW + timedelta(minutes=6), asked=True)) == len(wires.FEEDS)


def test_it_can_be_switched_off(session, web, monkeypatch):
    monkeypatch.setenv("NEWS_FEEDS", "no")
    session.add(WireNote(company_key="newmont", link=NEWSFILE, title="Nota", source="Newsfile",
                         press=False, published_at=NOW))
    session.commit()
    assert START(asked=True) is None and web[0] == []
    assert wires.notes(session, ["newmont"]) == [] and wires.status(session)["last"] is None
    monkeypatch.setenv("NEWS_FEEDS", "")
    START().join()
    assert len(web[0]) == len(wires.FEEDS) and len(wires.notes(session, ["newmont"])) == 1


def test_a_note_also_filed_with_the_sec_appears_once():
    filing = SecFiling(
        company_key="newmont", title="Newmont Lifts Output", filed_on=date(2026, 12, 29))
    same, other = (
        WireNote(company_key="newmont", title=t, link=NEWSFILE, source="Newsfile", press=False,
                 published_at=NOW) for t in ("NEWMONT lifts output", "Newmont names a director"))
    assert wires.together([filing], [same, other], 10) == [other, filing]


def test_the_page_shows_them_without_the_sec(session, client):  # noqa: F811
    _login(client)
    client.post("/seguimiento", data={"clave": "newmont"})
    session.add_all([
        WireNote(company_key="newmont", link=WEEKLY, title="Newmont <b>lifts</b> output",
                 source="Mining Weekly", press=True, published_at=NOW),
        WireFeed(key="weekly-au", asked_at=NOW, error="No admite la lectura desde esta conexión."),
    ])
    session.commit()
    for page in ("/seguimiento", "/ficha/newmont"):
        text = client.get(page).text
        assert "Newmont &lt;b&gt;lifts&lt;/b&gt; output" in text and f'href="{WEEKLY}"' in text
        assert "Prensa" in text and 'rel="noopener noreferrer"' in text
    text = client.get("/seguimiento").text
    assert "Actualizar noticias" in text and "No admite la lectura" in text
