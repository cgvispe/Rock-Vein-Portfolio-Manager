from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import func, select

from cartera import flex, fx, importing, manual, portfolio
from cartera.models import Account, Entry, Instrument

from .conftest import FLEX, TODAY


def _import(session, user, xml=FLEX):
    result = importing.import_statements(session, user.id, flex.parse(xml), "archivo")
    session.commit()
    return result


def _entry(kind, day, quantity, amount):
    return Entry(
        kind=kind, trade_date=date(2026, 1, day), quantity=Decimal(quantity),
        amount=Decimal(amount),
    )


def test_import_twice_changes_nothing(session, user):
    assert _import(session, user)["new"] == 9
    again = _import(session, user)
    assert (again["new"], again["known"], again["changed"]) == (0, 9, 0)
    assert session.scalar(select(func.count()).select_from(Entry)) == 9


def test_changed_trade_is_flagged_and_kept(session, user):
    _import(session, user)
    changed = FLEX.replace(b'proceeds="-1500"', b'proceeds="-1600"')
    assert _import(session, user, changed)["changed"] == 1
    entry = session.scalars(select(Entry).where(Entry.external_id == "T501")).one()
    assert entry.amount == Decimal(-1505)
    assert entry.review


def test_total_in_euros(session, user):
    _import(session, user)
    p = portfolio.build(session, user, TODAY)
    # 600×2,5/1,6 + 100×22/1,25 + 3998 − 1984/1,25
    assert p.total == Decimal("937.5") + 1760 + 3998 - Decimal("1587.2")
    assert sum(r.weight for r in p.rows) < 1
    assert [r.instrument.symbol for r in p.rows] == ["COBF", "ORO.F"]


def test_ledger_matches_broker(session, user):
    _import(session, user)
    checks = portfolio.reconcile(session, user)
    assert [(c.instrument.symbol, c.ok) for c in checks] == [("COBF", True), ("ORO.F", True)]


def test_missing_history_is_reported(session, user):
    xml = FLEX.replace(b'position="600"', b'position="900"')
    _import(session, user, xml)
    bad = [c for c in portfolio.reconcile(session, user) if not c.ok]
    assert [(c.ledger, c.broker) for c in bad] == [(600, 900)]
    assert portfolio.build(session, user, TODAY).rows[1].quantity == 900


def test_missing_fx_is_excluded_and_warned(session, user):
    _import(session, user)
    p = portfolio.build(session, user, TODAY + timedelta(days=20))
    assert p.total == 3998
    assert any("sin cambio reciente de CAD" in w for w in p.warnings)
    assert any("último informe" in w for w in p.warnings)


def test_sold_out_position_disappears(session, user):
    _import(session, user)
    start = FLEX.index(b"<OpenPosition ")
    empty = FLEX[:start] + FLEX[FLEX.index(b"</OpenPositions>") :]
    _import(session, user, empty.replace(b'toDate="20261223"', b'toDate="20261224"'))
    assert portfolio.build(session, user, TODAY).rows == []


def test_fifo_and_split():
    h = portfolio.build_holding(
        [
            _entry("buy", 1, 10, -100), _entry("buy", 2, 10, -200), _entry("split", 3, 20, 0),
            _entry("sell", 4, -30, 500),
        ]
    )
    assert (h.quantity, h.cost, h.warnings) == (10, 100, [])


def test_same_day_buy_counts_before_sale():
    h = portfolio.build_holding([_entry("sell", 1, -5, 60), _entry("buy", 1, 5, -50)])
    assert (h.quantity, h.warnings) == (0, [])


def test_unknown_cost_is_not_invented():
    h = portfolio.build_holding([_entry("transfer", 1, 10, 0), _entry("buy", 2, 5, -50)])
    assert (h.quantity, h.cost) == (15, None)
    h = portfolio.build_holding([_entry("sell", 1, -5, 60)])
    assert (h.quantity, h.cost, len(h.warnings)) == (-5, None, 1)


def test_reverse_split_with_new_isin():
    old = portfolio.build_holding([_entry("buy", 1, 100, -100), _entry("split", 2, -100, 0)])
    new = portfolio.build_holding([_entry("split", 2, 10, 0)])
    assert (old.quantity, new.quantity, new.cost) == (0, 10, None)


def test_fund_keeps_valuation_longer_than_share(session, user):
    account = Account(user_id=user.id, name="Banco", kind="manual")
    session.add(account)
    session.flush()
    for clase, symbol in (("FUND", "FONDO"), ("STK", "ACCION")):
        row = {"fecha": "01/02/2026", "tipo": "compra", "simbolo": symbol, "clase": clase,
               "divisa": "EUR", "cantidad": "10", "precio": "100"}
        manual.save(session, account, manual.read(row))
    for inst in session.scalars(select(Instrument)):
        manual.set_price(session, inst, TODAY - timedelta(days=20), Decimal(110))
    p = portfolio.build(session, user, TODAY)
    assert p.total == 2200
    assert [r.gain for r in p.rows] == [100, 100]
    assert [w.split(":")[0] for w in p.warnings] == ["ACCION"]


def test_ecb_file():
    xml = (
        b'<g:Envelope xmlns:g="http://www.gesmes.org/xml/2002-08-01" '
        b'xmlns="http://www.ecb.int/vocabulary/2002-08-01/eurofxref"><Cube>'
        b'<Cube time="2026-12-23"><Cube currency="USD" rate="1.25"/>'
        b'<Cube currency="CAD" rate="1.6"/></Cube></Cube></g:Envelope>'
    )
    assert [(r["currency"], r["per_eur"]) for r in fx.parse_ecb(xml)] == [
        ("USD", Decimal("1.25")), ("CAD", Decimal("1.6")),
    ]


def test_cross_rate(session, user):
    assert fx.rate(session, "USD", "CAD", TODAY) == Decimal("1.28")
