"""Cotizaciones con un servidor simulado y un catálogo ficticio."""

import json
import logging
import re
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import httpx
import pytest
from sqlalchemy import select

from cartera import companies, funds, ideas, jobs, links, live, prices, studies, trail, web
from cartera.models import Analysis, CompanyPrice, FxRate, PricePoint, PriceRun, Symbol, User, Watch

from .conftest import TODAY
from .test_ideas import _accounts, _company, _project, world  # noqa: F401
from .test_web import _login, client  # noqa: F401

KEY = "clave-secreta"
STAMP = 1_798_300_000  # 26/12/2026


GOLD = funds.Fund("GLD", funds.METALS, "Oro")


def _listed(key, *markets):
    base = _company(key, _project(f"p-{key}", "Construcción"))
    return companies.Company(key, base.name, tuple((m, key.upper()) for m in markets), (),
                             base.projects)


CATALOG = [_listed("obra", "CA", "US"), _listed("plan", "AU", "US"), _listed("mina", "US"),
           _listed("lejos", "CA")]


@pytest.fixture
def finnhub(world, monkeypatch):  # noqa: F811
    """Responde lo que diga `answers`, y anota las peticiones."""
    monkeypatch.setenv("FINNHUB_KEY", KEY)
    monkeypatch.setenv("AI_USER_EMAIL", "ana@example.com")
    monkeypatch.setattr(companies, "catalog", lambda: {c.key: c for c in CATALOG})
    monkeypatch.setattr(prices, "_pause", lambda seconds: None)
    monkeypatch.setattr(prices.funds, "FUNDS", {GOLD.key: GOLD})
    answers, sent = {}, []

    def reply(request):
        sent.append(request)
        return answers.get(request.url.params["symbol"],
                           httpx.Response(200, json={"c": 1.5, "t": STAMP}))

    real = httpx.Client
    monkeypatch.setattr(prices.httpx, "Client",
                        lambda **kw: real(transport=httpx.MockTransport(reply), **kw))
    return answers, sent


def _price(session, key="obra", price="1.5", day=TODAY):
    session.merge(CompanyPrice(company_key=key, market="US", price=Decimal(price), day=day,
                               currency="USD", source="Finnhub"))
    for currency, per_eur in (("USD", "1.0"), ("CAD", "1.5")):
        session.merge(FxRate(currency=currency, rate_date=TODAY, per_eur=Decimal(per_eur)))
    session.commit()


def test_always_asks_for_the_whole_catalog(finnhub, session, user, caplog):
    caplog.set_level(logging.DEBUG)
    answers, sent = finnhub
    answers["PLAN"] = httpx.Response(200, json={"c": 0, "t": 0})
    assert prices.run(session) is None
    first = [r.url.params["symbol"] for r in sent]
    assert first == ["OBRA", "PLAN", "MINA", "GLD"]
    session.add(Watch(user_id=user.id, company_key="obra", market="", symbol="", name="Obra"))
    session.commit()
    prices.run(session)
    assert [r.url.params["symbol"] for r in sent] == first * 2
    # La clave solo viaja en su cabecera.
    assert {r.headers["X-Finnhub-Token"] for r in sent} == {KEY}
    assert KEY not in "".join(str(r.url) for r in sent) + caplog.text
    saved = session.scalars(select(CompanyPrice).order_by(CompanyPrice.company_key)).all()
    assert [(p.company_key, p.price) for p in saved] == [("fondo:GLD", Decimal("1.5")),
                                                         ("mina", Decimal("1.5")),
                                                         ("obra", Decimal("1.5"))]
    last = prices.status(session)["last"]
    assert (last.saved, last.missing, last.error) == (3, 1, None)


@pytest.mark.parametrize("response, text, asked", [
    (httpx.Response(401, text=KEY), "revisa FINNHUB_KEY", 1),
    (httpx.Response(429), "límite", 1),
    (httpx.Response(500, text=KEY), "error 500", 3),
    (httpx.Response(200, text="<html>"), "No se entiende", 3),
    (httpx.Response(200, json={"c": "NaN", "t": STAMP}), "ningún precio", 4),
    (httpx.Response(200, json=[]), "No se entiende", 3),
    (httpx.Response(403), "ningún precio", 4),
])
def test_errors_are_explained(finnhub, session, response, text, asked, capsys):
    answers, sent = finnhub
    answers.update(dict.fromkeys(["OBRA", "PLAN", "MINA", "GLD"], response))
    assert jobs._prices() == 1
    assert text in session.scalars(select(PriceRun.error)).one() and len(sent) == asked
    assert KEY not in "".join(capsys.readouterr())


def test_one_failure_does_not_stop_the_rest(finnhub, session, client):  # noqa: F811
    finnhub[0]["OBRA"] = httpx.Response(502)
    assert "en 1 de las consultas" in prices.run(session)
    assert prices.status(session)["last"].saved == 3
    _login(client)
    page = client.get("/ideas").text
    assert "quedó incompleta" in page and "Se han guardado 3 precios" in page


def test_says_what_is_missing(finnhub, session, client, monkeypatch):  # noqa: F811
    _login(client)
    monkeypatch.setenv("AI_USER_EMAIL", "otra@example.com")
    page = client.get("/ideas").text
    assert "un correo distinto" in page and "otra@example.com" not in page and KEY not in page
    monkeypatch.delenv("FINNHUB_KEY")
    assert "/ajustes?abrir=finnhub#finnhub" in client.get("/ideas").text


def test_old_search_asks_to_repeat(finnhub, session, client):  # noqa: F811
    _login(client)
    client.post("/ideas", data={"metal": "Oro"})
    assert "es anterior" not in client.get("/ideas").text
    prices.run(session)
    page = client.get("/ideas").text
    assert "La búsqueda de abajo es anterior" in page and "3 precios descargados" in page
    link = "/screener?precio_min=0&orden=nombre&sentido=asc"
    assert link in page and "1,50 USD" in client.get(link).text
    assert "es anterior" not in client.post("/ideas", data={"metal": "Oro"}).text
    prices.run(session)  # con los mismos precios, el resultado es idéntico
    assert "es anterior" not in client.post("/ideas", data={"metal": "Oro"}).text


def test_off_without_a_key(finnhub, session, user, client, monkeypatch):  # noqa: F811
    _price(session)
    monkeypatch.delenv("FINNHUB_KEY")
    assert jobs._prices() == 0 and not finnhub[1]
    _login(client)
    assert "Actualizar cotizaciones" not in client.get("/ideas").text
    assert "apagada" in client.post("/ideas/cotizaciones").text and not finnhub[1]
    assert ideas.search(session, user, TODAY).coverage["quoted"] == 0


def test_only_the_owner_sees_prices(finnhub, session, user):
    _price(session)
    other = User(email="b@example.com", password_hash="x")
    session.add(other)
    session.commit()
    assert ideas.search(session, user, TODAY).coverage["quoted"] == 1
    assert ideas.search(session, other, TODAY).coverage["quoted"] == 0


@pytest.mark.parametrize("price, values, points, text", [
    # 90 millones de CAD son 60 de USD.
    ("1.5", {}, 1, "vale unos 150 millones de USD, y su caja es el 40 %"),
    ("3", {}, 0, "su caja es el 20 %"),
    ("0.125", {"cash_on": TODAY - timedelta(days=300)}, -1, "de entonces era"),
    ("1.5", {"currency": "XXX"}, 0, "vale unos 150 millones de USD."),
    ("1.5", {"shares": None, "shares_on": None}, 0, "falta saber cuántas acciones"),
])
def test_cash_against_market_value(finnhub, session, user, price, values, points, text):
    _accounts(session, **values)
    before = ideas.search(session, user, TODAY, metal="Oro").scores["obra"]
    _price(session, price=price)
    found = ideas.search(session, user, TODAY, metal="Oro")
    idea = next(x for x in found.ideas if x["key"] == "obra")
    assert text in str(idea)
    assert found.scores["obra"] == before + max(points, 0)


def test_foreign_receipts_and_old_prices(finnhub, session, user):
    _accounts(session, company_key="plan")
    _price(session, "plan")
    _price(session, "mina", day=TODAY - timedelta(days=30))
    found = ideas.search(session, user, TODAY, metal="Oro")
    plan = next(x for x in found.ideas if x["key"] == "plan")
    assert "puede equivaler a varias acciones" in str(plan) and "vale unos" not in str(plan)
    assert found.coverage["quoted"] == 1


def test_analysis_against_the_price_now(finnhub, session, user, monkeypatch):
    _price(session, price="4")
    session.add(Analysis(
        user_id=user.id, company="Obra", company_key="obra", share_price=2, currency="CAD",
        fx=1, status="done", provider="", model="", steps={},
    ))
    session.commit()
    base = type("Base", (), {"per_share": Decimal("3")})()
    monkeypatch.setattr(studies, "summary", lambda a: studies.Summary(
        [], [], [], [], base=base, gap=Decimal("0.5")))
    # 3 CAD son 2 USD, la mitad de los 4 a los que cotiza.
    assert "cotización de ahora es un −50 %" in str(
        ideas.search(session, user, TODAY, metal="Oro").ideas)


def test_button_and_page(finnhub, session, client, monkeypatch):  # noqa: F811
    _login(client)
    assert "Todavía no se han descargado" in client.get("/ideas").text
    started = []
    real = prices.start
    monkeypatch.setattr(prices, "start", lambda: started.append(real()) or started[-1])
    client.post("/ideas/cotizaciones")
    started[0].join(10)
    page = client.post("/ideas", data={"metal": "Oro"}).text
    assert "con 4 precios" in page
    # Sin la lista de símbolos no se sabe la bolsa canadiense: se abre el buscador.
    assert "https://finance.yahoo.com/lookup/?s=OBRA" in page
    session.add(Symbol(code="CV", symbol="OBRA", kind="Common Stock", name="Obra", seen_on=TODAY))
    session.commit()
    assert "https://finance.yahoo.com/quote/OBRA.V/" in client.get("/ideas").text


@pytest.mark.parametrize("market, symbol, exchanges, end", [
    ("CA", "ABC", ["CT"], "quote/ABC.TO/"), ("CA", "ABC", ["CV"], "quote/ABC.V/"),
    ("CA", "ABC", ["CF"], "quote/ABC.CN/"), ("CA", "ABC", ["CT", "CF"], "lookup/?s=ABC"),
    ("CA", "ABC.B", ["CT"], "quote/ABC-B.TO/"), ("AU", "29M", [], "quote/29M.AX/"),
    ("GB", "ANTO", [], "quote/ANTO.L/"), ("US", "A?/B", [], "quote/A%3F-B/"),
])
def test_yahoo_link(market, symbol, exchanges, end):
    assert links.yahoo(market, symbol, exchanges) == "https://finance.yahoo.com/" + end


def _at(text):
    return datetime.fromisoformat(text).replace(tzinfo=prices.NEW_YORK).astimezone(UTC)


def _live(session, key, change, at, asked=None):
    session.merge(CompanyPrice(
        company_key=key, market="US", price=Decimal(100) + change, previous=Decimal(100),
        day=at.astimezone(prices.NEW_YORK).date(), currency="USD", source="Finnhub", at=at,
        asked_at=asked or at,
    ))


def test_saves_the_day(finnhub, session):
    finnhub[0]["OBRA"] = httpx.Response(200, json={
        "c": 1.65, "pc": 1.5, "h": 1.7, "l": 0, "t": STAMP})
    prices.run(session)
    row = session.get(CompanyPrice, ("obra", "US"))
    assert (row.change, row.high, row.low) == (Decimal("0.1"), Decimal("1.7"), None)
    assert row.at == datetime.fromtimestamp(STAMP, UTC) and row.asked_at > row.at - timedelta(9999)
    assert session.get(CompanyPrice, ("mina", "US")).change is None


def test_real_funds_are_asked_the_same_for_everyone():
    asked = [s for _, s in prices.symbols("US")]
    assert asked[-len(funds.FUNDS):] == [f.symbol for f in funds.FUNDS.values()]
    assert prices.symbols("CA") and not any(k.startswith("fondo:") for k, _ in prices.symbols("CA"))
    # La lista entera cabe en un par de minutos sin pasar de 60 consultas por minuto.
    assert len(asked) * prices.SOURCES[0].pause < 150


# El 5 de enero de 2027 es martes.
@pytest.mark.parametrize("now, ago, newest, error, saved, expected", [
    ("2027-01-05T12:00", 1, 5, None, 9, True),     # bolsa abierta
    ("2027-01-05T12:00", 0.2, 5, None, 9, False),  # acaba de terminar otra vuelta
    ("2027-01-05T12:00", 1, 900, None, 9, False),  # festivo: no llega nada nuevo
    ("2027-01-05T12:00", 16, 900, None, 9, True),
    ("2027-01-05T12:00", 1, 5, "fallo", 9, False),
    ("2027-01-05T12:00", 3, 5, "fallo", 9, True),
    ("2027-01-05T12:00", 3, 5, "clave", 0, False),  # rechazada: no se insiste
    ("2027-01-05T16:20", 20, 20, None, 9, True),   # falta el cierre
    ("2027-01-05T16:20", 5, 20, None, 9, False),
    ("2027-01-05T08:00", 600, 900, None, 9, False),
    ("2027-01-10T12:00", 2600, 2600, None, 9, False),  # domingo, con el cierre del viernes
    ("2027-01-10T12:00", 3000, 3000, None, 9, True),
])
def test_when_to_ask_again(finnhub, session, now, ago, newest, error, saved, expected):
    now = _at(now)
    _live(session, "obra", 1, now - timedelta(minutes=newest))
    session.add(PriceRun(source="Finnhub", saved=saved, missing=0, error=error,
                         created_at=now - timedelta(minutes=ago)))
    session.commit()
    assert prices.due(session, now) is expected


def test_keep_fresh(finnhub, session, monkeypatch):
    started = []
    monkeypatch.setattr(prices, "start", lambda: started.append(1))
    now = _at("2027-01-05T12:00")
    assert not prices.keep_fresh(session, now) and started == [1]  # otra descarga en marcha
    monkeypatch.delenv("FINNHUB_KEY")
    assert not prices.keep_fresh(session, now) and started == [1]


def test_old_runs_are_forgotten(finnhub, session):
    session.add(PriceRun(source="Finnhub", saved=1, missing=0, error=None,
                         created_at=datetime.now(UTC) - timedelta(days=8)))
    session.commit()
    prices.run(session)
    assert len(session.scalars(select(PriceRun)).all()) == 1


def test_feed(finnhub, session):
    now = _at("2027-01-05T12:00")
    _live(session, "obra", 3, now - timedelta(minutes=2), now - timedelta(minutes=1))
    _live(session, "plan", -2, now - timedelta(minutes=16), now - timedelta(minutes=1))
    _live(session, GOLD.key, 1, now - timedelta(minutes=16), now - timedelta(minutes=1))
    session.commit()
    data = live.feed(session, now, True)
    assert (data["bolsa"]["vivo"], data["bolsa"]["retraso"], data["bolsa"]["seguidos"]) == (
        True, 60, 0)
    assert set(data["valores"]) == {"obra", "plan", GOLD.key}
    assert data["valores"]["obra"]["precio"] == 103 and data["valores"]["obra"]["previo"] == 100
    assert "enlace" not in data["valores"][GOLD.key]
    assert data["sesiones"]["bolsa"] == [
        _at(f"2027-01-05T{x}").timestamp() * 1000 for x in ("09:30", "16:00")]
    # Después, solo lo recibido desde entonces.
    row = session.get(CompanyPrice, ("obra", "US"))
    row.heard_at = now
    session.commit()
    after = live.feed(session, now, True, now - timedelta(seconds=5))
    assert set(after["valores"]) == {"obra"} and after["bolsa"]["seguidos"] == 1
    later = live.feed(session, now + timedelta(hours=8), True)["bolsa"]
    assert (later["vivo"], later["retraso"]) == (False, None)
    assert later["abre"] == _at("2027-01-06T09:30").timestamp() * 1000
    # Los fondos no son compañías.
    assert GOLD.key not in prices.recent(session, now.date())


@pytest.mark.parametrize("now, opened, following", [
    ("2027-01-05T12:00", "2027-01-05", "2027-01-06"),
    ("2027-01-05T08:00", "2027-01-04", "2027-01-05"),
    ("2027-01-09T12:00", "2027-01-08", "2027-01-11"),  # sábado
])
def test_bell(now, opened, following):
    assert live.bell(_at(now))[0] == _at(f"{opened}T09:30")
    assert live.next_bell(_at(now)) == _at(f"{following}T09:30")


def test_live_pages(finnhub, session, user, client, monkeypatch):  # noqa: F811
    asked = []
    monkeypatch.setattr(prices, "keep_fresh", lambda s: asked.append(1))
    for path in ("/cotizaciones", "/mercado/directo", "/mercado/recorrido?valor=obra"):
        assert client.get(path).url.path == "/entrar"
    _login(client)
    now = datetime.now(UTC)
    for key, change in (("obra", 3), ("plan", -2), (GOLD.key, 1)):
        _live(session, key, change, now - timedelta(minutes=2))
    session.add(Watch(user_id=user.id, company_key="obra", market="", symbol="", name="Obra"))
    session.add(Watch(user_id=user.id, company_key="lejos", market="", symbol="", name="Lejos"))
    session.commit()
    page = client.get("/mercado").text
    assert not asked  # abrir la pantalla no espera a nadie: lo pide ella después
    mine = json.loads(re.search(r'id="mias">(.*?)</script>', page)[1])
    assert [m["key"] for m in mine] == ["obra"]
    assert "sigues, 1 no tienen precio en directo" in page
    # Se manda la lista entera: lo que sigue el usuario no cambia la respuesta.
    assert set(client.get("/mercado/directo").json()["valores"]) == {"obra", "plan", GOLD.key}
    quotes = client.get("/cotizaciones").json()
    assert set(quotes) == {"obra", "plan"} and len(asked) == 2
    assert quotes["obra"] == {"precio": "103,00 USD", "cambio": "+3,0 %", "tono": "up",
                              "hora": "hace 2 min"}
    monkeypatch.setenv("AI_USER_EMAIL", "otra@example.com")
    assert client.get("/cotizaciones").json() == {} and len(asked) == 2
    assert client.get("/mercado/directo").json()["valores"] == {} and len(asked) == 2
    assert client.get("/mercado/recorrido?valor=obra").status_code == 404
    page = client.get("/mercado").text
    assert json.loads(re.search(r'id="feed">(.*?)</script>', page)[1])["valores"] == {}


def test_keeps_what_the_channel_brought(finnhub, session):
    """Una vuelta no pisa una operación posterior ni pregunta por lo que ya llega solo."""
    after = datetime.fromtimestamp(STAMP, UTC) + timedelta(minutes=1)
    _live(session, "obra", 3, after)
    session.commit()
    finnhub[0]["OBRA"] = httpx.Response(200, json={"c": 1.65, "pc": 1.5, "t": STAMP})
    prices.run(session)
    row = session.get(CompanyPrice, ("obra", "US"), populate_existing=True)
    assert (row.price, row.at, row.previous) == (103, after, Decimal("1.5"))
    now = _at("2027-01-05T12:00")
    row.heard_at, row.asked_at = now, now
    session.commit()
    assert prices._heard(session, "US", now) == {"obra"}
    assert not prices._heard(session, "US", now + timedelta(minutes=3))
    row.asked_at = now - timedelta(days=1)  # falta el cierre de ayer: hay que preguntarlo
    session.commit()
    assert not prices._heard(session, "US", now)


def test_path_of_the_day(finnhub, session):
    now = datetime.now(UTC).replace(second=0, microsecond=0)
    for minutes, price in ((3, 1), (2, 2), (2, 3), (9000, 9)):
        trail.note(session, "obra", Decimal(price), now - timedelta(minutes=minutes))
    session.commit()
    found = trail.read(session, ["obra"], now - timedelta(hours=1), now)["obra"]
    assert [p for _, p in found] == [1, 3]
    assert len(session.scalars(select(PricePoint)).all()) == 2  # lo viejo no se guarda
    assert trail.thin(found, now - timedelta(hours=1), now, 2) == found[-1:]
    session.add(PricePoint(key="obra", minute=now - timedelta(days=9), price=1))
    trail.tidy(session)
    assert len(session.scalars(select(PricePoint)).all()) == 2


def test_ago():
    now = datetime(2027, 1, 5, 17, tzinfo=UTC)
    assert web.ago(now + timedelta(seconds=5), now) == "ahora mismo"
    assert web.ago(now - timedelta(minutes=59), now) == "hace 59 min"
    assert web.ago(now - timedelta(hours=2), now) == "hoy a las 16:00"
    assert web.ago(now - timedelta(days=1), now) == "el 04/01/2027 a las 18:00"
