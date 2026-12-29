"""Importación de DeGiro. Los archivos de `fixtures/degiro` son inventados."""

from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import func, select

from cartera import degiro, portfolio, tax, web
from cartera.models import Account, Entry, FxRate, Instrument, Price

from .test_web import _login, client  # noqa: F401

HERE = Path(__file__).parent / "fixtures" / "degiro"
TRADES, STATEMENT, HOLDINGS = (
    (HERE / f"{n}.csv").read_bytes() for n in ("transacciones", "estado-de-cuenta", "cartera")
)
ON = date(2026, 12, 24)
ALL = [("cartera.csv", HOLDINGS), ("cuenta.csv", STATEMENT), ("transacciones.csv", TRADES)]
HEAD = TRADES.decode().split("\n")[0] + "\n"


def _entries(session):
    return list(session.scalars(select(Entry).order_by(Entry.trade_date, Entry.id)))


def _row(quantity="10", price='"2,00"', local='"-20,00"', currency="EUR", fees='"-1,00"',
         day="02-03-2026", isin="IE0000000003", venue="XAMS", order="x", name="ALGO"):
    return (f"{day},09:31,{name},{isin},EAM,{venue},{quantity},{price},{currency},{local},"
            f'{currency},"-20,00",,"0,00",{fees},"-21,00",{order},\n')


def test_all_three_files_fit_together(session, user):
    result = degiro.import_files(session, user, ALL, ON)
    assert (result.new, result.known, result.changed, result.review) == (9, 0, 0, 0)
    assert result.prices == 3 and result.mismatched == []
    assert result.skipped == {"cuenta.csv": [9]}  # solo el movimiento inventado
    account = session.scalars(select(Account)).one()
    assert (account.name, account.kind) == ("DeGiro", "manual")
    held = {r.instrument.isin: r for r in portfolio.build(session, user, ON).rows}
    miner, copper, fund = (held[i] for i in ("US0000000001", "GB0000000002", "IE0000000003"))
    assert (miner.quantity, miner.value, miner.instrument.exchange) == (160, 1000, "NASDAQ")
    # Peniques: 1.000 títulos a 52,5 son 525 libras.
    assert (copper.cost, copper.value, copper.instrument.currency) == (525, 600, "GBP")
    assert (fund.quantity, fund.cost) == (10, 801)  # dos partes iguales de la misma orden


def test_repeating_changes_nothing(session, user):
    degiro.import_files(session, user, ALL, ON)
    before = session.scalar(select(func.count()).select_from(Entry))
    # Otro idioma, otro formato de números y otro orden de archivos son los mismos apuntes.
    english = TRADES.decode().replace("Fecha,Hora,Producto", "Date,Time,Product")
    again = degiro.import_files(session, user, [("a.csv", english.encode()), *ALL], ON)
    assert (again.new, again.known, again.changed) == (0, 15, 0)
    assert session.scalar(select(func.count()).select_from(Entry)) == before


def test_a_void_entry_stays_void(session, user):
    degiro.import_files(session, user, [("t.csv", TRADES)], ON)
    entry = _entries(session)[0]
    entry.voided_at = func.now()
    session.flush()
    assert degiro.import_files(session, user, [("t.csv", TRADES)], ON).new == 0


def test_a_changed_amount_is_flagged(session, user):
    degiro.import_files(session, user, [("t.csv", (HEAD + _row()).encode())], ON)
    changed = (HEAD + _row(fees='"-2,00"')).encode()
    result = degiro.import_files(session, user, [("t.csv", changed)], ON)
    entry = _entries(session)[0]
    assert (result.changed, entry.amount, entry.review) == (1, -21, degiro.CHANGED_REVIEW)


def test_split_is_not_a_sale(session, user):
    degiro.import_files(session, user, [("t.csv", TRADES)], ON)
    split = next(e for e in _entries(session) if e.kind == "split")
    assert (split.quantity, split.amount, split.note) == (100, 0, "100 → 200")


def test_taxes_count_the_euro_fees(session, user):
    for day, rate in ((date(2026, 1, 15), "1.25"), (date(2026, 11, 10), "1.2")):
        session.add(FxRate(currency="USD", rate_date=day, per_eur=Decimal(rate)))
    session.flush()
    degiro.import_files(session, user, ALL, ON)
    sale, = tax.build(session, user, ON).sales
    # Compra: 100 a 8 USD más 3,60 EUR (4,50 USD); se venden 40 de los 200 de después.
    # Venta: 40 a 6 USD menos 2,50 EUR (3 USD). Ganancia: 237 − 804,50 / 5 = 76,10 USD.
    assert sale.gain is not None and round(sale.gain, 2) == Decimal("63.42")


def test_dividend_in_another_currency_belongs_to_the_same_company(session, user):
    row = 'EUR,"10,00",EUR,"10,00"'
    statement = STATEMENT.decode().replace('USD,"10,00",USD,"10,00"', row).encode()
    degiro.import_files(session, user, [("e.csv", statement), ("t.csv", TRADES)], ON)
    paid = next(e for e in _entries(session) if e.kind == "dividend")
    assert (paid.currency, paid.instrument.currency, paid.trade_date) == (
        "EUR", "USD", date(2026, 6, 15))
    assert session.scalar(select(func.count()).select_from(Instrument)) == 3


def test_old_layout_with_a_currency_after_each_amount():
    old = (
        "Date,Time,Product,ISIN,Reference,Venue,Quantity,Price,,Local value,,Value,,Exchange rate,"
        "Transaction and/or third,,Total,,Order ID\n"
        "02-01-2024,15:31,ACME INC,US0000000001,NSY,XNYS,10,190.50,USD,-1905.00,USD,-1830.12,EUR,"
        "1.0409,-1.00,EUR,-1831.12,EUR,0f1e\n"
    )
    item, = degiro.parse(old.encode()).items
    assert (item.amount, item.price, item.fees, item.fee_currency, item.exchange) == (
        Decimal(-1905), Decimal("190.5"), 1, "EUR", "NYSE")


@pytest.mark.parametrize("row", [
    _row(local='"-2000,00"'),  # una opción o un bono: el valor no es títulos por precio
    _row(isin=""), _row(quantity=""), _row(price="x"), _row(currency=""),
])
def test_what_is_not_understood_is_reported(session, user, row):
    result = degiro.import_files(session, user, [("t.csv", (HEAD + row + _row()).encode())], ON)
    assert (result.new, result.skipped) == (1, {"t.csv": [2]}) and not result.clean


def test_penny_shares_allow_for_the_rounded_price():
    row = _row(quantity="100000", price='"0,0050"', local='"-504,00"')
    assert degiro.parse((HEAD + row).encode()).skipped == []


def test_an_exchange_of_shares_is_left_for_review(session, user):
    rows = _row(quantity="-10", local='"20,00"', fees="", venue="", order="") + _row(
        quantity="5", price='"4,00"', isin="IE0000000004", fees="", venue="", order="")
    result = degiro.import_files(session, user, [("t.csv", (HEAD + rows).encode())], ON)
    assert result.review == 2 and {e.kind for e in _entries(session)} == {"buy", "sell"}


@pytest.mark.parametrize(("content", "message"), [
    (b"", "vac"), (b"a,b\n1,2\n", "No reconozco"), (b"PK\x03\x04...", "Elige CSV"),
    ((HEAD + _row(day="31-31-2026")).encode(), "Línea 2: fecha no reconocida"),
    ((HEAD + _row(day="01-01-2999")).encode(), "futuro"),
    ((HEAD + _row() + _row(price="2.0000")).encode(), "mezcla comas y puntos"),
    (STATEMENT.replace(b"Fecha,Hora", b"Datum,Tijd", 1), "otro idioma"),
])
def test_a_bad_file_saves_nothing(client, session, user, content, message):  # noqa: F811
    _login(client)
    page = client.post("/importar/degiro", files=[
        ("archivos", ("t.csv", TRADES)), ("archivos", ("malo.csv", content))]).text
    assert message in page
    assert session.scalar(select(func.count()).select_from(Account)) == 0


def test_an_account_kept_by_hand_is_not_counted_twice(session, user):
    account = Account(user_id=user.id, name="Degiro", kind="manual")
    session.add(account)
    session.flush()
    entry = Entry(account_id=account.id, kind="fee", trade_date=ON, currency="EUR", source="manual")
    session.add(entry)
    session.flush()
    with pytest.raises(degiro.DegiroError, match="dos veces"):
        degiro.import_files(session, user, ALL, ON)
    entry.voided_at = func.now()
    session.flush()
    degiro.import_files(session, user, ALL, ON)
    assert session.scalars(select(Account)).one().external_ref == degiro.REF


def test_missing_history_is_noticed_and_broker_prices_win(session, user):
    short = b"\n".join(TRADES.split(b"\n")[:5]) + b"\n"
    known = Instrument(user_id=user.id, symbol="FIC", currency="USD", isin="US0000000001",
                       conid="1", exchange="NASDAQ", asset_class="STK", multiplier=Decimal(1))
    session.add(known)
    session.flush()
    session.add(Price(instrument_id=known.id, price_date=ON, close=Decimal(7), source="ibkr"))
    result = degiro.import_files(session, user, [("t.csv", short), ("c.csv", HOLDINGS)], ON)
    assert result.mismatched == ["FIC", "IE0000000003"]
    assert session.scalar(select(Price.close).where(Price.instrument_id == known.id)) == 7


def test_the_catalogue_gives_the_symbol(session, user):
    row = _row(name="PAN AMERICAN SILVER CORP", isin="CA0000000001", currency="USD")
    rows = row.replace(",EAM,", ",NSY,")
    degiro.import_files(session, user, [("t.csv", (HEAD + rows).encode())], ON)
    assert session.scalars(select(Instrument.symbol)).one() == "PAAS"


def test_from_the_screen(client, session):  # noqa: F811
    _login(client)
    assert "Nunca te pediremos su usuario" in client.get("/importar").text
    page = client.post("/importar/degiro", data={"fecha": "2026-12-24"}, files=[
        ("archivos", (name, content)) for name, content in ALL]).text
    assert "DeGiro: 9 operaciones nuevas y 0 ya guardadas." in page
    assert "Sin importar, en cuenta.csv, estas líneas: 9." in page
    many = [("archivos", ("t.csv", TRADES))] * (web.MAX_FILES + 1)
    assert "como mucho 10" in client.post("/importar/degiro", files=many).text


def test_the_result_is_told_in_english(client):  # noqa: F811
    _login(client)
    client.post("/ajustes", data={"idioma": "en", "analisis": ""})
    page = client.post("/importar/degiro", data={"fecha": "2026-12-24"}, files=[
        ("archivos", (name, content)) for name, content in ALL]).text
    assert "DeGiro: 9 new transactions and 0 already saved. Prices saved: 3." in page
    assert "cuenta.csv, these lines: 9. They were not recognised:" in page
