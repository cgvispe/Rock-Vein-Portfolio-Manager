import io
import re
import zipfile
from datetime import date, datetime
from decimal import Decimal as D

from defusedxml.ElementTree import fromstring
from sqlalchemy import select

from cartera import tax, tax_report, xlsx
from cartera.models import Account, Entry, Instrument

from .conftest import TODAY
from .test_tax import _import, fixed_day  # noqa: F401
from .test_web import _login, client  # noqa: F401


def _text(content: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(content)) as book:
        for name in book.namelist():
            fromstring(book.read(name))
        return "".join(book.read(n).decode() for n in book.namelist())


def _report(session, user, year=2026):
    return tax_report.build(tax.build(session, user, TODAY, year), datetime(2026, 12, 24, 10))


def test_totals_match_the_screen(session, user):
    _import(session, user)
    r = _report(session, user)
    assert sum(i.counted for i in r.issuers) == r.tax.tax.gains
    assert sum(c.gross for c in r.countries) == r.tax.tax.income
    assert [(c.country, c.withheld) for c in r.countries] == [("US", D("2.4"))]
    lot = r.lots[0]
    assert (lot.lot.day, lot.lot.quantity, lot.lot.cost) == (date(2026, 2, 10), 400, 602)
    assert (r.sales[0].published, r.sales[0].sale.native_cost) == (D("1.6"), 602)
    assert (r.sales[0].sale.fees, lot.lot.fees) == (5, 2)


def test_deferred_losses_are_those_of_that_year_end(session, user):
    account = Account(user_id=user.id, name="A", kind="manual")
    inst = Instrument(user_id=user.id, symbol="ABC", currency="EUR", exchange="NYSE")
    session.add_all([account, inst])
    session.flush()
    for day, quantity, amount in (
        ("2024-01-10", 10, -100), ("2025-03-10", -10, 60), ("2025-04-10", 10, -50),
        ("2026-03-10", -10, 90),
    ):
        session.add(Entry(
            account_id=account.id, instrument_id=inst.id, kind="buy" if quantity > 0 else "sell",
            trade_date=date.fromisoformat(day), quantity=D(quantity), amount=D(amount),
            currency="EUR", source="manual",
        ))
    session.commit()
    assert _report(session, user, 2025).deferred == [("ABC", -40)]
    assert _report(session, user, 2026).deferred == []
    assert not _report(session, user, 2025).provisional


def test_downloads(fixed_day, client, session, user):  # noqa: F811
    path = "/fiscalidad/informe"
    for url in (path, path + ".xlsx"):
        answer = client.get(url + "?ejercicio=2026", follow_redirects=False)
        assert answer.headers["location"] == "/entrar"
    _login(client)
    _import(session, user)
    inst = session.scalars(select(Instrument).where(Instrument.symbol == "ORO.F")).one()
    inst.name = "=1+1 <Oro> & \x01Co"
    session.commit()
    page = client.get(path + "?ejercicio=2026").text
    sheet = client.get(path + ".xlsx?ejercicio=2026")
    assert "informe-fiscal-2026.xlsx" in sheet.headers["content-disposition"]
    book = _text(sheet.content)
    assert "=1+1 &lt;Oro&gt; &amp; Co</t>" in book
    assert re.search(r"<f>H2/J2</f>", book) and "SUM(P2:P2)" in book
    for text in (page, book):
        assert "ORO.F" in text and "U0000001" not in text and user.email not in text
    assert client.get(path + "?ejercicio=1999").status_code == 404


def test_report_only_has_own_data(fixed_day, client, session, user):  # noqa: F811
    from cartera import auth
    from cartera.models import User

    from .conftest import PASSWORD
    _import(session, user)
    session.add(User(email="b@example.com", password_hash=auth.hash_password(PASSWORD)))
    session.commit()
    _login(client, "b@example.com")
    client.post("/ajustes/residencia", data={"pais": "ES", "zona": "comun"})
    assert "ORO.F" not in client.get("/fiscalidad/informe?ejercicio=2026").text
    assert "ORO.F" not in _text(client.get("/fiscalidad/informe.xlsx?ejercicio=2026").content)


def test_basque_report_shows_the_updated_cost(session, user):
    _import(session, user)
    user.tax_region = "bizkaia"
    text = _text(tax_report.workbook(_report(session, user)))
    for expected in ("Bizkaia (norma foral)", "Coste actualizado (€)", "Coeficiente de actualiza",
                     "Norma Foral 13/2013, art. 66.", "Dividendos exentos"):
        assert expected in text
    assert "Límite del 25" not in text and "LIRPF" not in text and "territorio común" not in text


def test_columns():
    assert [xlsx.column(i) for i in (0, 25, 26, 52)] == ["A", "Z", "AA", "BA"]
