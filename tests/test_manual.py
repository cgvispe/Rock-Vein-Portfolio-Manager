from decimal import Decimal

import pytest
from sqlalchemy import func, select

from cartera import manual
from cartera.models import Account, Entry

BUY = {"fecha": "2026-02-01", "tipo": "Compra", "simbolo": "abc", "divisa": "EUR",
       "cantidad": "10", "precio": "2,5", "gastos": "1"}


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("1.234,56", "1234.56"), ("1,234.56", "1234.56"), ("2,5", "2.5"), ("2.5", "2.5"),
        ("0.125", "0.125"), ("1.234.567", "1234567"), ("1500", "1500"), ("-3,2", "-3.2"),
    ],
)
def test_numbers(raw, expected):
    assert manual.number(raw, "x") == Decimal(expected)


@pytest.mark.parametrize("raw", ["1.234", "abc", "", "NaN", "Infinity", "1,2,3", "1e30"])
def test_bad_numbers(raw):
    with pytest.raises(manual.ManualError):
        manual.number(raw, "x")


def test_signs_and_fees():
    assert manual.read(BUY).amount == Decimal("-26")
    sell = manual.read({**BUY, "tipo": "venta"})
    assert (sell.quantity, sell.amount) == (Decimal(-10), Decimal(24))
    tax = manual.read({**BUY, "tipo": "retención", "importe": "3"})
    assert (tax.quantity, tax.amount) == (0, Decimal(-3))


def test_pence_become_pounds():
    e = manual.read({**BUY, "divisa": "GBX", "precio": "250"})
    assert (e.currency, e.price, e.amount) == ("GBP", Decimal("2.5"), Decimal("-26"))


@pytest.mark.parametrize(
    "change",
    [
        {"cantidad": "-1"}, {"cantidad": ""}, {"tipo": "otro"}, {"divisa": "EU"},
        {"fecha": "2999-01-01"}, {"isin": "MAL"}, {"simbolo": ""}, {"clase": "X"},
    ],
)
def test_rejects(change):
    with pytest.raises(manual.ManualError):
        manual.read({**BUY, **change})


@pytest.fixture
def account(session, user):
    a = Account(user_id=user.id, name="Banco", kind="manual")
    session.add(a)
    session.commit()
    return a


CSV = (
    "fecha;tipo;simbolo;divisa;cantidad;precio;importe\n"
    "01/02/2026;compra;ABC;EUR;10;2,5;\n"
    "01/02/2026;compra;ABC;EUR;10;2,5;\n"
    "05/03/2026;dividendo;ABC;EUR;;;1,20\n"
)


def test_csv_keeps_twins_and_is_repeatable(session, account):
    assert manual.import_csv(session, account, CSV.encode()) == {"new": 3, "known": 0}
    assert manual.import_csv(session, account, CSV.encode("cp1252")) == {"new": 0, "known": 3}


def test_csv_is_all_or_nothing(session, account):
    with pytest.raises(manual.ManualError, match="Línea 5"):
        manual.import_csv(session, account, (CSV + "x;compra;A;EUR;1;1;\n").encode())
    session.rollback()
    assert session.scalar(select(func.count()).select_from(Entry)) == 0
