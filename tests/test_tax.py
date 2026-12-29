"""Reglas del IRPF. Los casos con número de consulta reproducen los hechos que resolvió la DGT."""

from datetime import date
from decimal import Decimal as D

import httpx
import pytest
from sqlalchemy import select

from cartera import flex, fx, importing, tax, tax_es, tax_zones
from cartera.models import Account, Entry, FxRate, Instrument, Price
from cartera.tax_es import Move, Window

from .conftest import FLEX, TODAY
from .test_web import _login, client  # noqa: F401

TWO = Window(2, "", True)
YEAR = Window(12, "", True)
END = date(2030, 1, 1)


def _same(a, b, on):
    return D(1)


def _m(day, quantity, amount, currency="EUR"):
    return Move(
        date.fromisoformat(day), "buy" if quantity > 0 else "sell", D(quantity), D(amount),
        currency, "ABC",
    )


def _run(*moves, window=TWO, today=END, rate=_same, **kw):
    return tax_es.compute(list(moves), window, rate, today, **kw)


def test_fifo_uses_oldest_lots_and_fees():
    r = _run(_m("2025-01-10", 10, -101), _m("2025-02-10", 10, -201), _m("2026-03-01", -15, 299))
    assert r.sales[0].gain == D(299) - 101 - D("100.5")
    assert r.quantity == 5


def test_v0248_18_no_sale_is_final():
    r = _run(
        _m("2016-10-07", 5000, -5000), _m("2017-02-15", 2000, -2000),
        _m("2017-02-16", -2000, 1200), _m("2017-03-18", 5000, -1000),
        _m("2017-03-31", 3000, -600), _m("2017-04-25", -3000, 3500),
        _m("2017-04-28", -2000, 2600), _m("2017-05-28", 4000, -800),
        _m("2017-05-29", -3000, 3500),
    )
    assert r.sales[0].blocked == -800
    assert all(s.released == 0 for s in r.sales)
    assert (r.pending, r.quantity) == (-800, 9000)


def test_selling_everything_counts_in_full():
    r = _run(_m("2025-01-01", 100, -1000), _m("2026-03-01", 50, -500), _m("2026-03-20", -150, 600))
    assert (r.sales[0].gain, r.sales[0].counted) == (-900, -900)


def test_earlier_purchase_is_limited_by_what_remains():
    r = _run(_m("2025-01-01", 100, -1000), _m("2026-03-01", 50, -500), _m("2026-03-20", -120, 480))
    assert r.sales[0].blocked_quantity == 30


def test_single_purchase_without_previous_shares_is_exempt():
    r = _run(_m("2026-03-01", 100, -1000), _m("2026-03-20", -50, 200))
    assert r.sales[0].counted == -300


def test_partial_rebuy_defers_part_and_later_sale_releases_it():
    r = _run(
        _m("2025-01-01", 100, -1000), _m("2026-03-01", -100, 600), _m("2026-04-15", 40, -200),
        _m("2026-09-01", -40, 300),
    )
    first, second = r.sales
    assert (first.blocked, first.counted) == (-160, -240)
    assert (second.gain, second.released, second.counted) == (100, -160, -60)
    assert r.pending == 0


def test_one_purchase_does_not_block_two_losses():
    r = _run(
        _m("2025-01-01", 200, -2000), _m("2026-03-01", -100, 600), _m("2026-03-05", -100, 600),
        _m("2026-04-01", 100, -500),
    )
    assert [s.blocked_quantity for s in r.sales] == [100, 0]


def test_window_limits():
    def blocked(day, window):
        return _run(_m("2020-01-01", 10, -100), _m("2026-03-10", -10, 50), _m(day, 10, -50),
                    window=window).sales[0].blocked
    assert blocked("2026-05-10", TWO) == -50
    assert blocked("2026-05-11", TWO) == 0
    assert blocked("2027-03-10", YEAR) == -50


def test_rebuy_warning_while_window_is_open():
    moves = (_m("2025-01-01", 10, -100), _m("2026-12-01", -10, 50))
    assert _run(*moves, today=TODAY).sales[0].no_rebuy_until == date(2027, 2, 1)
    assert _run(*moves).sales[0].no_rebuy_until is None


def test_split_scales_lots_and_repurchases():
    split = Move(date(2026, 3, 10), "split", D(-90), D(0), "EUR", "ABC")
    r = _run(_m("2025-01-01", 100, -1000), split, _m("2026-03-20", -10, 400),
             _m("2026-04-01", 5, -100))
    assert (r.sales[0].gain, r.sales[0].blocked) == (-600, -300)


def test_missing_purchase_gives_no_result_until_covered():
    r = _run(_m("2025-01-01", 10, -100), _m("2025-06-01", -20, 300), _m("2025-07-01", 10, -100),
             _m("2026-06-01", -10, 150))
    assert [s.gain for s in r.sales] == [None, 50]


def test_currency_is_converted_on_the_sale_date():
    rates = {date(2025, 1, 1): D("0.5"), date(2026, 3, 1): D(1)}

    def rate(a, b, on):
        return D(1) if a == b else rates.get(on)
    moves = (_m("2025-01-01", 10, -100, "USD"), _m("2026-03-01", -10, 150, "USD"))
    assert (_run(*moves, rate=rate).sales[0].gain,
            _run(*moves, rate=rate).sales[0].gain_by_date) == (50, 100)
    assert _run(*moves, rate=rate, fund=True).sales[0].gain == 100
    del rates[date(2026, 3, 1)]
    assert "cambio de USD" in _run(*moves, rate=rate).sales[0].problem


@pytest.mark.parametrize(("where", "last"), [
    ("EE. UU.", 30), ("Canadá", 30), ("Reino Unido", 29), ("Australia", 29), ("Unión Europea", 29),
])
def test_last_day_to_sell_in_2026(where, last):
    assert tax_es.last_safe_day(2026, where) == date(2026, 12, last)


def test_year_end_sale_belongs_to_the_settlement_year():
    r = _run(_m("2025-01-01", 10, -100, "GBP"), _m("2026-12-30", -10, 150, "GBP"))
    assert (r.sales[0].settles, r.sales[0].year) == (date(2027, 1, 4), 2027)


def test_month_ends():
    assert tax_es.add_months(date(2026, 12, 31), 2) == date(2027, 2, 28)
    assert tax_es.add_months(date(2026, 4, 30), -2) == date(2026, 2, 28)


def test_savings_base():
    assert tax_es.tax_on(D(60_000), tax_zones.COMMON_SCALE) == 1140 + 9240 + 2300
    # Pérdida del año: hasta el 25 % de los dividendos; el resto se arrastra.
    y = tax_es.settle_years({2025: D(-1000)}, {2025: D(400)}, 2025)
    assert (y.crossed, y.base, [(c.year, c.amount) for c in y.carries]) == (100, 300, [(2025, 900)])
    y = tax_es.settle_years({2025: D(-1000), 2026: D(600)}, {2025: D(400), 2026: D(400)}, 2026)
    assert (y.carried, y.crossed, y.base, y.carries[0].amount) == (600, 100, 300, 200)


def test_advice_figures_match_a_full_calculation():
    gains, income = {2022: D(-500), 2025: D(-3000), 2026: D(-1000)}, {2026: D(400)}
    now = tax_es.settle_years(gains, income, 2026)
    assert (now.losses_left, now.expiring, now.gain_to_use_expiring) == (4400, 500, 1400)
    assert now.useful_loss == 0

    def adding(extra):
        return tax_es.settle_years({**gains, 2026: gains[2026] + extra}, income, 2026)
    assert adding(4400).tax == now.tax < adding(4401).tax
    assert adding(1400).expiring == 0 < adding(1399).expiring

    now = tax_es.settle_years({2026: D(1000)}, income, 2026)
    assert now.useful_loss == 1100
    less = tax_es.settle_years({2026: D(-100)}, income, 2026)
    assert now.tax - less.tax == now.useful_loss_saving == 209
    assert tax_es.settle_years({2026: D(-101)}, income, 2026).tax == less.tax


def test_losses_expire_after_four_years():
    assert tax_es.settle_years({2022: D(-100), 2026: D(100)}, {}, 2026).base == 0
    assert tax_es.settle_years({2021: D(-100), 2026: D(100)}, {}, 2026).base == 100


# --- Con base de datos ------------------------------------------------------------------------


def _import(session, user, xml=FLEX):
    importing.import_statements(session, user.id, flex.parse(xml), "archivo")
    for currency, per_eur in (("USD", "1.25"), ("CAD", "1.6")):
        for e in session.scalars(select(Entry).where(Entry.currency == currency)):
            session.merge(FxRate(currency=currency, rate_date=e.trade_date, per_eur=D(per_eur)))
    session.commit()


def test_report_from_broker_file(session, user):
    _import(session, user)
    r = tax.build(session, user, TODAY)
    assert [(s.symbol, s.gain) for s in r.sales] == [("ORO.F", (D(795) - 602) / D("1.6"))]
    assert (r.tax.income, r.unknown) == (16, 0)
    assert {x.group.symbol: x.sale.gain for x in r.latent} == {
        "ORO.F": (1500 - 903) / D("1.6"), "COBF": (2200 - 2001) / D("1.25"),
    }


def test_simulation_only_changes_the_simulation(session, user):
    _import(session, user)
    cobf = session.scalars(select(Instrument).where(Instrument.symbol == "COBF")).one()
    r = tax.build(session, user, TODAY, chosen={cobf.id, 999999})
    assert r.chosen == {cobf.id}
    assert r.simulation.gains - r.tax.gains == (2200 - 2001) / D("1.25")


def test_position_that_does_not_match_gives_no_figures(session, user):
    _import(session, user, FLEX.replace(b'position="600"', b'position="900"'))
    r = tax.build(session, user, TODAY)
    assert r.unknown == 1
    assert "no cuadran" in next(x.problem for x in r.latent if x.group.symbol == "ORO.F")


def _account(session, user, name):
    account = Account(user_id=user.id, name=name, kind="manual")
    session.add(account)
    session.flush()
    return account


def _add(session, account, inst, kind, day, quantity, amount, note=""):
    session.add(Entry(
        account_id=account.id, instrument_id=inst.id, kind=kind,
        trade_date=date.fromisoformat(day), quantity=D(quantity), amount=D(amount),
        currency=inst.currency, source="manual", note=note,
    ))


def _instrument(session, user, symbol, isin):
    inst = Instrument(user_id=user.id, symbol=symbol, isin=isin, currency="EUR")
    session.add(inst)
    session.flush()
    return inst


def test_fifo_crosses_accounts(session, user):
    a, b = _account(session, user, "A"), _account(session, user, "B")
    inst = _instrument(session, user, "ABC", "ES0000000001")
    _add(session, a, inst, "buy", "2025-01-01", 10, -100)
    _add(session, b, inst, "buy", "2025-02-01", 10, -200)
    _add(session, b, inst, "sell", "2026-02-01", -10, 250)
    session.commit()
    assert tax.build(session, user, TODAY).sales[0].gain == 150


def test_sale_without_any_purchase_says_so(session, user):
    a = _account(session, user, "A")
    inst = _instrument(session, user, "ABC", None)
    _add(session, a, inst, "sell", "2026-02-01", -10, 250)
    session.commit()
    assert "Falta registrar" in tax.build(session, user, TODAY).sales[0].problem


def test_reverse_split_with_new_isin_keeps_the_cost(session, user):
    a = _account(session, user, "A")
    old = _instrument(session, user, "ABC.OLD", "CA0000000001")
    new = _instrument(session, user, "ABC", "CA0000000002")
    _add(session, a, old, "buy", "2025-01-01", 100, -1000)
    text = "ABC(CA0000000001) SPLIT 1 FOR 10 "
    _add(session, a, old, "split", "2026-02-01", -100, 0, text + "(ABC.OLD, X, CA0000000001)")
    _add(session, a, new, "split", "2026-02-01", 10, 0, text + "(ABC, X, CA0000000002)")
    _add(session, a, new, "sell", "2026-06-01", -10, 1500)
    session.commit()
    assert [s.gain for s in tax.build(session, user, TODAY).sales] == [500]


def test_commission_in_another_currency_is_added(session, user):
    _import(session, user, FLEX.replace(
        b'ibCommission="-5" ibCommissionCurrency="CAD" buySell="SELL"',
        b'ibCommission="-4" ibCommissionCurrency="EUR" buySell="SELL"',
    ))
    session.merge(FxRate(currency="CAD", rate_date=date(2026, 6, 10), per_eur=D("1.6")))
    session.commit()
    assert tax.build(session, user, TODAY).sales[0].gain == (800 - D("6.4") - 602) / D("1.6")


@pytest.fixture
def fixed_day(monkeypatch):
    build = tax.build
    monkeypatch.setattr(tax, "build", lambda s, u, today, *rest: build(s, u, TODAY, *rest))


def test_page(fixed_day, client, session, user):  # noqa: F811
    assert client.get("/fiscalidad", follow_redirects=False).headers["location"] == "/entrar"
    _login(client)
    assert "No hay ventas" in client.get("/fiscalidad").text
    _import(session, user)
    inst = session.scalars(select(Instrument).where(Instrument.symbol == "COBF")).one()
    text = client.get(f"/fiscalidad?ejercicio=2026&vender={inst.id}").text
    assert "120,62" in text and "Pagarías unos" in text


def test_other_users_positions_cannot_be_simulated(fixed_day, client, session, user):  # noqa: F811
    from cartera import auth
    from cartera.models import User

    from .conftest import PASSWORD
    _import(session, user)
    inst = session.scalars(select(Instrument)).first()
    session.add(User(email="b@example.com", password_hash=auth.hash_password(PASSWORD)))
    session.commit()
    _login(client, "b@example.com")
    client.post("/ajustes/residencia", data={"pais": "ES", "zona": "comun"})
    text = client.get(f"/fiscalidad?vender={inst.id}").text
    assert inst.symbol not in text and "Pagarías unos" not in text and "en lugar de" not in text


# --- Zonas fiscales ---------------------------------------------------------------------------


@pytest.mark.parametrize(("key", "year", "base", "tax_due"), [
    ("comun", 2026, 60_000, 12_680), ("navarra", 2026, 20_000, 4_580),
    ("bizkaia", 2025, 40_000, 9_125), ("alava", 2026, 300_000, 77_025),
    ("gipuzkoa", 2026, 310_000, 79_825),
])
def test_each_zone_has_its_scale(key, year, base, tax_due):
    zone = tax_zones.ZONES[key]
    assert tax_es.settle_years({year: D(base)}, {}, year, zone).tax == tax_due
    assert zone.scale(2024) is None


def test_basque_cost_is_updated():
    zone = tax_zones.ZONES["bizkaia"]
    moves = [_m("2015-03-02", 10, -10_000), _m("2026-03-02", -10, 20_000)]
    sale = _run(*moves, zone=zone).sales[0]
    assert (sale.cost, sale.gain, sale.gain_by_date) == (13_070, 6_930, 6_930)
    assert (sale.used[0].cost, sale.used[0].update) == (10_000, D("1.307"))
    assert _run(*moves).sales[0].gain == 10_000
    assert zone.update(1980, 2026) == D("2.030") and zone.update(2026, 2026) == 1
    # Sin la tabla de ese año no se da ninguna cifra.
    late = _run(moves[0], _m("2031-03-03", -10, 20_000), zone=zone).sales[0]
    assert late.gain is None and "2031" in late.problem


def test_basque_losses_do_not_reduce_dividends():
    income, gains = {2026: D(2000)}, {2026: D(-1000)}
    y = tax_es.settle_years(gains, income, 2026, tax_zones.ZONES["alava"], {2026: D(1800)})
    assert (y.exempt, y.crossed, y.base, y.losses_left, y.useful_loss) == (1500, 0, 500, 1000, 0)
    y = tax_es.settle_years(gains, income, 2026, tax_zones.ZONES["navarra"], {2026: D(1800)})
    assert (y.exempt, y.crossed, y.base, y.losses_left) == (0, 500, 1500, 500)


def test_fund_dividends_are_not_exempt(session, user):
    user.tax_region = "gipuzkoa"
    account = _account(session, user, "A")
    stock, fund = (_instrument(session, user, s, None) for s in ("ACC", "FON"))
    fund.asset_class = "FUND"
    _add(session, account, stock, "dividend", "2026-02-01", 0, 100)
    _add(session, account, fund, "dividend", "2026-02-01", 0, 300)
    session.commit()
    report = tax.build(session, user, TODAY)
    assert (report.tax.income, report.tax.exempt, report.tax.base) == (400, 100, 300)


def test_residence_decides_what_is_shown(fixed_day, client, session, user):  # noqa: F811
    def save(**data):
        return client.post("/ajustes/residencia", data=data)

    user.tax_region = None
    session.commit()
    _login(client)
    page = client.get("/fiscalidad").text
    assert "¿Dónde declaras tus impuestos?" in page and "Base del ahorro" not in page
    assert client.get("/fiscalidad/informe?ejercicio=2026").status_code == 404
    assert "Elige también tu zona" in save(pais="ES", volver="/fiscalidad").text
    page = save(pais="ES", zona="navarra", volver="/fiscalidad").text
    assert "Calculado para Navarra" in page and "20 % de los primeros 6.000 €" in page
    assert "Navarra (norma foral)" in client.get("/fiscalidad/informe?ejercicio=2026").text

    # Fuera de España no se calcula nada, y la zona no se queda guardada.
    assert "Residencia fiscal guardada" in save(pais="FR", zona="navarra").text
    session.refresh(user)
    assert (user.tax_country, user.tax_region) == ("FR", None)
    page = client.get("/fiscalidad").text
    assert "Próximamente" in page and "Francia" in page and "Base del ahorro" not in page
    assert client.get("/fiscalidad/informe.xlsx?ejercicio=2026").status_code == 404
    assert save(pais="ZZ").status_code == save(pais="ES", zona="otra").status_code == 400
    # No se redirige a una dirección que venga del formulario.
    answer = client.post("/ajustes/residencia", follow_redirects=False, data={
        "pais": "FR", "volver": "//example.com"})
    assert answer.headers["location"] == "/ajustes"


# --- Tipos de cambio antiguos -----------------------------------------------------------------


def _ecb(*days):
    cubes = "".join(
        f'<Cube time="{d}"><Cube currency="USD" rate="1.1"/></Cube>' for d in days
    )
    return (
        '<Envelope xmlns="http://www.ecb.int/vocabulary/2002-08-01/eurofxref">'
        f"<Cube>{cubes}</Cube></Envelope>"
    ).encode()


def test_old_rates_are_downloaded_once_when_needed(session, user, monkeypatch):
    asked = []

    def get(url, timeout):
        asked.append(url)
        body = _ecb("2026-12-24", "2026-10-01") if url == fx.URL_90D else _ecb(
            "2026-12-24", "2026-10-01", "2026-09-30", "2021-05-03", "2001-01-02")
        return httpx.Response(200, content=body, request=httpx.Request("GET", url))
    monkeypatch.setattr(fx.httpx, "get", get)
    fx.update(session)
    assert asked == [fx.URL_90D]
    account = _account(session, user, "A")
    inst = _instrument(session, user, "ABC", None)
    inst.currency = "USD"
    _add(session, account, inst, "buy", "2021-05-04", 1, -1)
    session.flush()
    fx.update(session)
    fx.update(session)
    assert asked.count(fx.URL_ALL) == 1
    assert fx.rate(session, "USD", "EUR", date(2021, 5, 4)) == 1 / D("1.1")
    assert session.get(FxRate, ("USD", date(2001, 1, 2))) is None
    assert session.scalars(select(Price)).all() == []
