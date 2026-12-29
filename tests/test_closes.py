"""Vuelta al catálogo con un EODHD simulado."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import httpx
import pytest

from cartera import closes, companies, prices, quotes, screener
from cartera.models import CompanyClose, CompanyPrice, Symbol, User, Watch

from .conftest import TODAY
from .test_ideas import _company, _project, world  # noqa: F401
from .test_symbols import year
from .test_web import _login, client  # noqa: F401

KEY = "clave-ficticia"


def _listed(key, *where):
    base = _company(key, _project("p-" + key, "Producción"))
    return companies.Company(
        key, key.title(), tuple((m, s) for m, s in where), (), base.projects
    )


CATALOG = [
    _listed("americana", ("US", "USA")), _listed("doble", ("CA", "DOB"), ("US", "DBL")),
    _listed("junior", ("CA", "JUN")), _listed("cse", ("CA", "CSE")), _listed("rara", ("CA", "RAR")),
    _listed("austral", ("AU", "AUS")), _listed("otra", ("AU", "OTR")),
    _listed("inglesa", ("GB", "ING")),
]


@pytest.fixture
def eodhd(monkeypatch, session):
    """Cada símbolo contesta lo que diga `says`; si no dice nada, un año de cierres."""
    monkeypatch.setenv("EODHD_KEY", KEY)
    monkeypatch.setattr(companies, "catalog", lambda: {c.key: c for c in CATALOG})
    monkeypatch.setattr(quotes, "_seen", {})
    monkeypatch.setattr(closes, "_waiting", None)
    asked, says = [], {}
    clock = [datetime.combine(TODAY, datetime.min.time(), UTC) + timedelta(hours=9)]
    monkeypatch.setattr(closes, "_now", lambda: clock[0])

    def get(url, **kw):
        name = url.rsplit("/", 1)[1]
        asked.append(name)
        answer = says.get(name, says.get(name.split(".")[1], 200))
        if isinstance(answer, Exception):
            raise answer
        return httpx.Response(answer, json=year(clock[0].date()) if answer == 200 else {})

    monkeypatch.setattr(quotes.httpx, "get", get)
    session.add_all([
        Symbol(code=code, symbol=s, kind="Common Stock", name=s, seen_on=TODAY)
        for code, s in (("CV", "JUN"), ("CF", "CSE"), ("CT", "DOB"))
    ])
    session.commit()
    return asked, says, clock


def _all(session):
    count = 0
    while closes.step(session):
        count += 1
    return count


def test_goes_round_starting_with_those_without_another_price(eodhd, session):
    asked, _, clock = eodhd
    _all(session)
    # Falta la que solo está en la CSE y la que no se sabe en qué bolsa cotiza.
    assert asked == ["AUS.AU", "ING.LSE", "JUN.V", "OTR.AU", "USA.US", "DBL.US"]
    clock[0] += timedelta(days=1)
    asked.clear()
    session.get(CompanyClose, "junior").asked_on -= timedelta(days=1)
    session.commit()
    closes.step(session)
    assert asked == ["JUN.V"]  # la más antigua
    found = session.get(CompanyClose, "junior")
    assert found.outcome == "ok" and found.currency == "CAD" and found.traded > 0


def test_the_order_does_not_depend_on_what_anyone_has(eodhd, session, user):
    session.add_all([
        Watch(user_id=user.id, company_key=k, name=k) for k in ("otra", "americana")
    ])
    session.commit()
    _all(session)
    assert eodhd[0] == ["AUS.AU", "ING.LSE", "JUN.V", "OTR.AU", "USA.US", "DBL.US"]


def test_leaves_queries_for_the_analyses(eodhd, session, monkeypatch):
    monkeypatch.setattr(closes, "DAILY", 2)
    assert _all(session) == 2
    eodhd[2][0] += timedelta(days=1)
    assert _all(session) == 2


def test_an_exchange_out_of_the_plan_is_left_for_a_month(eodhd, session):
    asked, says, clock = eodhd
    says["AU"] = 403
    _all(session)
    # Newmont demuestra que la clave vale; la segunda australiana ya no se pregunta.
    assert asked[:3] == ["AUS.AU", "NEM.US", "ING.LSE"] and "OTR.AU" not in asked
    done = closes.progress(session)
    assert done.left_out == ["ASX"] and (done.asked, done.total) == (4, 4) and done.canada
    clock[0] += closes.RETRY
    says.clear()
    _all(session)
    assert "OTR.AU" in asked and closes.progress(session).left_out == []


def test_one_refused_company_does_not_hide_its_exchange(eodhd, session):
    eodhd[1]["OTR.AU"] = 403
    _all(session)
    assert closes.progress(session).left_out == []


@pytest.mark.parametrize("status", [401, 402, 403, 429])
def test_waits_until_tomorrow_when_nothing_would_answer(eodhd, session, status, monkeypatch):
    asked, says, clock = eodhd
    says.update({"AU": status, "US": status})
    assert not closes.step(session)
    sent = len(asked)
    assert sent <= 2 and not closes.step(session) and len(asked) == sent
    says.clear()
    clock[0] += timedelta(days=1)
    assert closes.step(session)
    # Otra clave se prueba sin esperar.
    says["ING.LSE"] = 401
    assert not closes.step(session)
    says.clear()
    monkeypatch.setenv("EODHD_KEY", "otra-clave")
    assert closes.step(session)


@pytest.mark.parametrize("answer", [500, httpx.ConnectError(f"https://eodhd.com/?t={KEY}")])
def test_a_breakdown_waits_an_hour(eodhd, session, answer):
    asked, says, clock = eodhd
    says.update({"AU": answer, "US": answer})
    assert not closes.step(session) and not session.query(CompanyClose).count()
    sent = len(asked)
    assert not closes.step(session) and len(asked) == sent
    says.clear()
    clock[0] += timedelta(hours=1)
    assert closes.step(session)


def test_one_that_fails_alone_keeps_its_last_close(eodhd, session):
    _, says, clock = eodhd
    _all(session)
    before = session.get(CompanyClose, "austral").day
    clock[0] += timedelta(days=1)
    says["AUS.AU"] = 500
    assert _all(session) == 6
    found = session.get(CompanyClose, "austral")
    assert found.outcome == "nada" and found.day == before and found.price
    assert "austral" not in closes.recent(session, before + closes.SHOWN + timedelta(days=1))


def test_off_without_key(eodhd, session, monkeypatch):
    monkeypatch.setenv("EODHD_KEY", "")
    assert not closes.step(session) and not closes.keep_fresh() and eodhd[0] == []


# --- En las pantallas ---------------------------------------------------------------------------


@pytest.fixture
def known(world, session, user, monkeypatch):  # noqa: F811
    monkeypatch.setenv("EODHD_KEY", KEY)
    monkeypatch.setattr(prices, "allowed", lambda user: True)
    today = date.today()
    old = today - timedelta(days=20)
    session.add_all([
        CompanyClose(company_key=key, code=code, asked_on=old, outcome="ok", price=Decimal(price),
                     day=old, currency=coin, traded=Decimal(traded), days=60, weekdays=65)
        for key, code, price, coin, traded in (
            ("plan", "AT", "0.5", "AUD", "0"), ("uranio", "CV", "2", "CAD", "160000"),
            ("mina", "UN", "9", "USD", "5000000"),
        )
    ])
    session.add(CompanyPrice(
        company_key="mina", market="US", price=Decimal(10), day=today, currency="USD",
        source="Finnhub",
    ))
    session.commit()


def test_an_old_close_never_replaces_a_newer_price(known, session, user):
    rows = {r.key: r for r in screener.build(session, user, date.today())}
    assert rows["mina"].quote.price == 10 and rows["mina"].quote.live
    assert rows["mina"].traded == 5_000_000
    quote = rows["uranio"].quote
    assert (quote.source, quote.market, quote.live, quote.change) == ("EODHD", "CA", False, None)
    assert quote.day == date.today() - timedelta(days=20)
    assert rows["obra"].traded is None


def test_filter_and_order_by_money_traded(known, session, user):
    rows = screener.build(session, user, date.today())
    found = screener.matching(rows, "liquidez_min=1.500")
    assert [r.key for r in found] == ["mina"]
    ordered = [r.key for r in screener.order(rows, "liquidez", True)]
    assert ordered[:2] == ["mina", "uranio"]
    assert screener.workbook(rows)


def test_pages_show_the_date_and_only_the_owner_sees_them(known, client, session, user):  # noqa: F811
    _login(client)
    day = (date.today() - timedelta(days=20)).strftime("%d/%m/%Y")
    page = client.get("/screener?vista=dinero").text
    assert day in page and "miles de USD" in page and "5.000" in page
    assert day in client.get("/screener").text
    assert "Hubo operaciones 60 de 65 días" in client.get("/ficha/uranio").text
    assert day in client.get("/comparar?c=uranio&c=mina").text
    session.add(User(email="b@example.com", password_hash=user.password_hash))
    session.commit()
    _login(client, "b@example.com")
    page = client.get("/screener?vista=dinero").text
    assert day not in page and "5.000" not in page
