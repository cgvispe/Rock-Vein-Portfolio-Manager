"""Las pantallas no deben hacer más consultas cuantas más operaciones o valores haya."""

from datetime import date, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import event

from cartera import fx, panel
from cartera.db import engine
from cartera.models import Account, BrokerPosition, BrokerReport, Entry, FxRate, Instrument

from .conftest import TODAY
from .test_web import _login, client  # noqa: F401


def _trade(session, user, account, number):
    """Un valor nuevo, comprado y vendido en fechas distintas a las de los demás."""
    inst = Instrument(user_id=user.id, symbol=f"F{number}", currency="USD", exchange="NYSE")
    session.add(inst)
    session.flush()
    for days, quantity in ((800 + number, 10), (500 + number, -5)):
        session.add(Entry(
            account_id=account.id, instrument_id=inst.id, kind="buy" if quantity > 0 else "sell",
            trade_date=TODAY - timedelta(days=days), quantity=Decimal(quantity),
            price=Decimal(2), amount=Decimal(-2 * quantity), currency="USD", source="flex",
        ))
    session.add(BrokerPosition(
        account_id=account.id, instrument_id=inst.id, report_date=TODAY, quantity=Decimal(5)
    ))


def _queries(client, path):  # noqa: F811
    seen = []

    def count(*args):
        seen.append(args[2])

    event.listen(engine(), "before_cursor_execute", count)
    try:
        assert client.get(path).status_code == 200
    finally:
        event.remove(engine(), "before_cursor_execute", count)
    return len(seen)


@pytest.mark.parametrize("path", ["/fiscalidad?ejercicio=2025", "/cuadre"])
def test_queries_do_not_grow_with_the_portfolio(client, session, user, path):  # noqa: F811
    account = Account(user_id=user.id, name="IB", kind="ibkr", external_ref="U1")
    session.add(account)
    session.flush()
    session.add(BrokerReport(
        account_id=account.id, report_date=TODAY, has_cash=True, from_date=date(2025, 1, 1)
    ))
    _trade(session, user, account, 0)
    session.commit()
    _login(client)
    few = _queries(client, path)
    for number in range(1, 15):
        _trade(session, user, account, number)
    session.commit()
    assert _queries(client, path) == few


def test_bulk_rates_match_single_rates(session, user):
    session.add(FxRate(
        currency="USD", rate_date=TODAY - timedelta(days=20), per_eur=Decimal("1.1")
    ))
    session.flush()
    rates = fx.Rates(session)
    for source, target in (("USD", "EUR"), ("EUR", "CAD"), ("USD", "GBP"), ("USD", "USD"),
                           ("XXX", "EUR")):
        for days in (-8, -7, 0, 1, 12, 13, 14, 20, 21):
            on = TODAY - timedelta(days=days)
            assert rates(source, target, on) == fx.rate(session, source, target, on)


def test_comparable_prices_are_computed_once(session, user):
    account = Account(user_id=user.id, name="Banco", kind="manual")
    session.add(account)
    session.flush()
    _trade(session, user, account, 0)
    session.flush()
    book = panel.Book(session, user)
    inst_id = next(iter(book.instruments))
    assert len(book.series(inst_id)) == 2
    assert book.series(inst_id) is book.series(inst_id)


def test_only_fixed_files_can_be_stored_by_the_browser(client, session, user):  # noqa: F811
    fixed = client.get("/static/panel.js")
    assert fixed.headers["cache-control"] == "no-cache"
    again = client.get("/static/panel.js", headers={"if-none-match": fixed.headers["etag"]})
    assert again.status_code == 304
    _login(client)
    assert client.get("/").headers["cache-control"] == "no-store"
