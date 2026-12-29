import json
import re
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from cartera import companies, panel, portfolio, web
from cartera.models import (
    Account,
    BrokerCash,
    BrokerPosition,
    BrokerReport,
    Entry,
    FxRate,
    Instrument,
    Price,
    User,
)

from .test_web import _login, client  # noqa: F401

START, BUY, END = date(2026, 11, 20), date(2026, 12, 1), date(2026, 12, 21)
STATIC = Path(web.__file__).parent / "static"


def _add(session, *items):
    session.add_all(items)
    session.flush()


@pytest.fixture
def broker(session, user):
    """Dos informes: 100 títulos a 10 USD y, tras comprar 50 a 12, 150 a 14."""
    for day, rate in ((START, "1.25"), (BUY, "1.2"), (END, "1")):
        _add(session, FxRate(currency="USD", rate_date=day, per_eur=Decimal(rate)))
    account = Account(user_id=user.id, name="IB", kind="ibkr", external_ref="U1")
    inst = Instrument(user_id=user.id, symbol="ABC", name="Minera", currency="USD")
    _add(session, account, inst)
    for day, held, cost, close, cash in ((START, 100, 1000, 10, 500), (END, 150, 1600, 14, 700)):
        _add(
            session,
            BrokerReport(
                account_id=account.id, report_date=day, has_cash=True, from_date=date(2026, 1, 1)
            ),
            BrokerPosition(
                account_id=account.id, instrument_id=inst.id, report_date=day,
                quantity=Decimal(held), cost=Decimal(cost),
            ),
            BrokerCash(
                account_id=account.id, report_date=day, currency="EUR", amount=Decimal(cash)
            ),
            Price(instrument_id=inst.id, price_date=day, close=Decimal(close), source="ibkr"),
        )
    _entry(session, account, inst, "buy", START, 100, -1000, price=10)
    _entry(session, account, inst, "buy", BUY, 50, -600, price=12)
    _entry(session, account, None, "deposit", BUY, 0, 700, "EUR")
    session.commit()
    return account, inst


def _entry(session, account, inst, kind, day, quantity, amount, currency="USD", price=None):
    _add(session, Entry(
        account_id=account.id, instrument_id=inst.id if inst else None, kind=kind, trade_date=day,
        quantity=Decimal(quantity), amount=Decimal(amount), currency=currency, source="ibkr",
        price=None if price is None else Decimal(price),
    ))


def _build(session, user):
    current = portfolio.build(session, user, END)
    book = panel.Book(session, user)
    return book, panel.build(book, current), current


def test_result_leaves_out_deposits_and_matches_moves(session, user, broker):
    _, out, _ = _build(session, user)
    assert out.points == [(START, Decimal(1300)), (END, Decimal(2800))]
    month = out.periods["1M"]
    assert (month.since, month.change, month.flows) == (START, 1500, 700)
    # 150×14/1 − 100×10/1,25 − 600/1,2
    assert month.result == 800
    assert [m.amount for m in month.moves] == [800]
    assert month.changes[broker[1].id] == Decimal("0.4")
    assert "1A" not in out.periods


def test_breakdown_adds_up(session, user, broker):
    account, inst = broker
    _entry(session, account, inst, "dividend", BUY, 0, 12)
    book, _, _ = _build(session, user)
    b = panel.breakdown(book, inst, END)
    # Coste: 1000/1,25 + 600/1,2 = 1300 €, que al cambio de hoy serían 1600 €.
    assert (b.price, b.currency, b.dividends, b.sales) == (500, 300, 10, 0)
    assert b.total == 810


def test_missing_trades_leave_the_result_empty(session, user, broker):
    entry = session.query(Entry).filter_by(trade_date=BUY, kind="buy").one()
    entry.voided_at = entry.created_at
    session.flush()
    book, out, _ = _build(session, user)
    assert out.periods["1M"].moves == [] and out.periods[panel.ALL].unknown == [broker[1]]
    assert panel.breakdown(book, broker[1], END).total is None


def test_unknown_flows_are_not_presented_as_result(session, user, broker):
    for report in session.query(BrokerReport):
        report.from_date = END
    session.flush()
    month = _build(session, user)[1].periods["1M"]
    assert (month.change, month.flows, month.result) == (1500, None, None)


def test_date_without_all_prices_is_skipped(session, user, broker):
    session.query(Price).filter_by(price_date=START).delete()
    session.query(Entry).filter_by(trade_date=START).update({"price": None})
    session.flush()
    out = _build(session, user)[1]
    assert (len(out.points), out.skipped) == (1, 1)


def test_prices_before_a_split_are_comparable(session, user, broker):
    account, inst = broker
    _entry(session, account, inst, "split", date(2026, 12, 10), 150, 0)
    session.query(BrokerPosition).filter_by(report_date=END).update({"quantity": Decimal(300)})
    session.flush()
    book = panel.Book(session, user)
    assert book.series(inst.id) == [(START, 5), (BUY, 6), (END, 14)]
    # Sin todas las compras no se conoce la proporción.
    session.query(Entry).filter_by(trade_date=BUY, kind="buy").delete()
    session.flush()
    assert panel.Book(session, user).series(inst.id) == [(END, 14)]


def test_transferred_shares_are_not_a_gain(session, user, broker):
    account, inst = broker
    entry = session.query(Entry).filter_by(trade_date=BUY, kind="buy").one()
    entry.kind, entry.amount, entry.price = "transfer", Decimal(0), None
    _add(session, Price(
        instrument_id=inst.id, price_date=BUY, close=Decimal(12), source="ibkr"
    ))
    month = _build(session, user)[1].periods["1M"]
    assert [m.amount for m in month.moves] == [800]
    assert month.flows == 1200


def test_manual_dividends_count_as_result(session, user):
    account = Account(user_id=user.id, name="Banco", kind="manual")
    inst = Instrument(user_id=user.id, symbol="FON", currency="EUR", asset_class="FUND")
    _add(session, account, inst)
    _add(session, *(
        Price(instrument_id=inst.id, price_date=d, close=Decimal(p), source="manual")
        for d, p in ((START, 10), (END, 11))
    ))
    _entry(session, account, inst, "buy", START, 100, -1000, "EUR")
    _entry(session, account, inst, "dividend", BUY, 0, 50, "EUR")
    month = _build(session, user)[1].periods["1M"]
    assert month.result == 150 and [m.amount for m in month.moves] == [150]


def test_pages(client, session, broker):  # noqa: F811
    inst = broker[1]
    inst.name = "</script><img src=x onerror=alert(1)>"
    session.commit()
    _login(client)
    home = client.get("/").text
    block = re.search(r'id="datos">(.*?)</script>', home, re.S)
    assert block and json.loads(block[1])["companies"][0]["name"] == inst.name
    detail = client.get(f"/compania/{inst.id}")
    assert detail.status_code == 200 and "<img" not in home + detail.text
    # La política de seguridad los bloquearía sin avisar.
    assert not re.search(r"\sstyle=|\son\w+=\"", home + detail.text)
    other = User(email="otro@example.com", password_hash="x")
    _add(session, other)
    foreign = Instrument(user_id=other.id, symbol="AJENO", currency="EUR")
    _add(session, foreign)
    session.commit()
    assert client.get(f"/compania/{foreign.id}").status_code == 404


def test_every_catalog_country_is_on_the_map():
    drawn = set(re.findall(r'data-pais="([^"]+)"', (STATIC / "mapa.svg").read_text()))
    used = {p.country for c in companies.catalog().values() for p in c.projects}
    assert used <= drawn


def test_return_without_close_reports_is_money_weighted(session, user, broker):
    """Con 700 € de aportación entre dos informes lejanos no se sabe qué rindió cada tramo."""
    _, out, _ = _build(session, user)
    month = out.periods["1M"]
    assert out.index == [] and month.time_weighted is None
    growth = float(1 + month.money_weighted)
    assert 1300 * growth + 700 * growth ** (21 / 31) == pytest.approx(2800, abs=0.01)


def _report(session, account, day, cash):
    _add(
        session,
        BrokerReport(
            account_id=account.id, report_date=day, has_cash=True, from_date=date(2025, 1, 1)
        ),
        BrokerCash(account_id=account.id, report_date=day, currency="EUR", amount=Decimal(cash)),
    )


def test_deposits_and_withdrawals_do_not_move_the_return(session, user):
    account = Account(user_id=user.id, name="IB", kind="ibkr", external_ref="U1")
    _add(session, account)
    days = [date(2025, 12, 30), date(2026, 1, 2), date(2026, 1, 5), date(2026, 1, 7)]
    # Sube un 10 %, entran 5.000 sin rendir, se retiran 6.000 y lo que queda sube un 20 %.
    for day, cash in zip(days, (1000, 1100, 6100, 120), strict=True):
        _report(session, account, day, cash)
    _entry(session, account, None, "deposit", days[2], 0, 5000, "EUR")
    _entry(session, account, None, "withdrawal", days[3], 0, -6000, "EUR")
    book, out, _ = _build(session, user)
    year = out.periods["YTD"]
    assert year.since == days[0] and [d for d, _ in out.index] == days
    values = [float(v) for _, v in out.index]
    assert values[:3] == pytest.approx([1, 1.1, 1.1])
    # El día de la retirada rinde 20 sobre los 6.100 que había al abrir.
    assert float(year.time_weighted) == pytest.approx(1.1 * (1 + 20 / 6100) - 1)
    assert year.result == 120


def test_year_needs_a_report_near_the_previous_close(session, user, broker):
    assert "YTD" not in _build(session, user)[1].periods


def _figures(session):
    """Importes y títulos guardados, como los escribe la aplicación y como viajan al gráfico."""
    out = set()
    for e in session.query(Entry):
        out |= {web.spanish(abs(e.amount)), web.quantity(abs(e.quantity))}
    for p in session.query(BrokerPosition):
        out |= {web.quantity(p.quantity), web.spanish(p.cost, 0)}
    for c in session.query(BrokerCash):
        out |= {web.spanish(c.amount), web.spanish(c.amount, 0), str(float(c.amount))}
    return {f for f in out if len(f) > 3}


def test_hidden_amounts_never_reach_the_browser(client, session, user):  # noqa: F811
    account = Account(user_id=user.id, name="IB", kind="ibkr", external_ref="U1")
    inst = Instrument(user_id=user.id, symbol="ABC", currency="EUR", exchange="NYSE")
    _add(session, account, inst)
    for day, cash, close, held in (
        (date(2025, 12, 31), "70123.45", 3, 13456), (END, "71234.56", 4, 12345),
    ):
        _report(session, account, day, cash)
        _add(
            session, Price(instrument_id=inst.id, price_date=day, close=close, source="ibkr"),
            BrokerPosition(account_id=account.id, instrument_id=inst.id, report_date=day,
                           quantity=Decimal(held), cost=Decimal(37035)),
        )
    _entry(session, account, inst, "buy", date(2025, 12, 1), 13456, "-40368.11", "EUR", price=3)
    _entry(session, account, inst, "sell", BUY, -1111, "4567.89", "EUR", price="4.11")
    _entry(session, account, inst, "dividend", BUY, 0, "2222.33", "EUR")
    session.query(Entry).filter_by(kind="dividend").update({"note": "ABC 2222.33"})
    session.commit()
    _login(client)
    pages = ["/", f"/compania/{inst.id}", "/operaciones", "/cuadre", "/fiscalidad",
             f"/fiscalidad?vender={inst.id}", "/valores", "/seguimiento", "/mercado", "/ideas",
             "/importar", "/analisis"]
    figures = _figures(session)
    shown = " ".join(client.get(p).text for p in pages)
    assert {web.spanish(Decimal("70123.45"), 0), "12.345"} & figures and "4.567,89" in shown
    back = client.post(
        "/importes", data={"ocultar": "1"}, follow_redirects=False,
        headers={"referer": "http://testserver/operaciones?pagina=1"},
    )
    assert back.headers["location"] == "/operaciones?pagina=1"
    for path in pages:
        text = client.get(path).text
        assert "Mostrar importes" in text
        assert not [f for f in figures if f in text], path
        brackets = text.replace("6.000 €", "").replace("50.000 €", "")  # tramos del IRPF
        assert not re.search(r"\d[\d.,]*\s€", brackets), path
        assert "2222.33" not in text
    data = json.loads(re.search(r'id="datos">(.*?)</script>', client.get("/").text)[1])
    assert [v for _, v in data["points"]] == [0, 1]  # la forma de la línea, sin su escala
    assert data["periods"]["YTD"]["result"] == 1 and data["periods"]["YTD"]["time"] is not None
    assert data["companies"][0]["value"] == data["companies"][0]["weight"] < 1
    assert abs(data["periods"]["YTD"]["moves"][0]["amount"]) == 1
    # Sigue oculto al salir y volver a entrar.
    client.post("/salir")
    _login(client)
    assert "Mostrar importes" in client.get("/").text
    client.post("/importes", data={"ocultar": "0"})
    assert "4.567,89" in client.get("/operaciones").text


def test_hiding_returns_only_to_this_site(client, user):  # noqa: F811
    _login(client)
    for referer in ("https://malo.example/x", "http://testserver//malo.example/x"):
        back = client.post(
            "/importes", data={"ocultar": "1"}, headers={"referer": referer},
            follow_redirects=False,
        )
        assert back.headers["location"] in ("/", "/malo.example/x")
