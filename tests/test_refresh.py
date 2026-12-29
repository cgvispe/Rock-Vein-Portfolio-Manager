from datetime import date, timedelta

import httpx
import pytest
from sqlalchemy import select

from cartera import auth, flex, importing, jobs, refresh
from cartera.models import Account, Entry, ImportRun, Instrument, User

from .conftest import FLEX, PASSWORD
from .test_web import _login, client  # noqa: F401

SECRET = "clave-secreta"


@pytest.fixture
def ready(monkeypatch, user):
    monkeypatch.setenv("FLEX_TOKEN", SECRET)
    monkeypatch.setenv("FLEX_QUERY_ID", "1")
    monkeypatch.setenv("FLEX_USER_EMAIL", user.email.upper())
    monkeypatch.setattr(refresh.fx, "update", lambda s: 5)
    monkeypatch.setattr(refresh.flex, "download", lambda *a: FLEX)
    threads = []
    start = refresh.start

    def tracked(user_id, history=False):
        threads.append(start(user_id, history))
        return threads[-1]

    monkeypatch.setattr(refresh, "start", tracked)
    return threads


def _press(client, threads):  # noqa: F811
    client.post("/actualizar", follow_redirects=False)
    threads[-1].join(20)
    return client.get("/").text


def test_button_imports_and_shows_result(client, session, ready):  # noqa: F811
    _login(client)
    assert "Todavía no se ha descargado nada" in client.get("/").text
    page = _press(client, ready)
    assert "Última actualización" in page and "9 apuntes nuevos" in page
    assert "Posiciones de Interactive Brokers a" in page and 'http-equiv="refresh"' not in page
    assert "0 apuntes nuevos" in _press(client, ready)
    assert len(session.scalars(select(Entry)).all()) == 9


def test_only_one_refresh_at_a_time(client, session, ready, capsys):  # noqa: F811
    _login(client)
    lock = refresh.acquire()
    try:
        page = client.post("/actualizar").text
        assert "Ya hay una actualización en marcha" in page
        assert "Actualizando…" in page and 'http-equiv="refresh"' in page
        assert jobs.daily() == 0 and "en marcha" in capsys.readouterr().out
    finally:
        refresh.release(lock)
    assert not refresh.running(session)
    assert session.scalars(select(ImportRun)).all() == []


def test_other_users_cannot_use_the_key(client, session, ready):  # noqa: F811
    session.add(User(email="eva@example.com", password_hash=auth.hash_password(PASSWORD)))
    session.commit()
    _login(client, "eva@example.com")
    page = client.post("/actualizar").text
    assert "no está configurada" in page and "ana@example.com" not in page
    assert 'action="/actualizar"' not in page and ready == []


def test_login_required(client, ready):  # noqa: F811
    assert client.post("/actualizar", follow_redirects=False).headers["location"] == "/entrar"
    assert ready == []


@pytest.mark.parametrize(
    ("error", "shown"),
    [
        (flex.FlexError("La clave ha caducado."), "La clave ha caducado."),
        (RuntimeError(f"fallo con {SECRET} e importe 5000"), "Error inesperado (RuntimeError)"),
    ],
)
def test_failure_is_shown_without_data(client, session, ready, monkeypatch, caplog, error, shown):  # noqa: F811
    def fail(*args):
        raise error

    monkeypatch.setattr(refresh.flex, "download", fail)
    monkeypatch.setattr(refresh.fx, "update", fail)
    _login(client)
    page = _press(client, ready)
    assert "falló" in page and shown in page
    assert "No se actualizaron los tipos de cambio" in page
    runs = str([r.summary for r in session.scalars(select(ImportRun))])
    assert SECRET not in page + runs + caplog.text and "5000" not in runs + caplog.text
    assert not refresh.running(session)


def test_rejection_does_not_quote_the_broker():
    answer = (
        "<FlexStatementResponse><Status>Fail</Status><ErrorCode>1015</ErrorCode>"
        f"<ErrorMessage>Token {SECRET} is invalid</ErrorMessage></FlexStatementResponse>"
    )
    http = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, text=answer)))
    with pytest.raises(flex.FlexError) as caught:
        flex.download(SECRET, "1", http)
    assert "1015" in str(caught.value) and SECRET not in str(caught.value)


def _report(begin, end, trade="", positions="", cash="0"):
    return (
        '<FlexQueryResponse><FlexStatements><FlexStatement accountId="U0000001" '
        f'fromDate="{begin:%Y%m%d}" toDate="{end:%Y%m%d}"><Trades>{trade}</Trades>'
        f"<CashTransactions/><OpenPositions>{positions}</OpenPositions><CashReport>"
        f'<CashReportCurrency currency="CAD" endingCash="{cash}"/></CashReport>'
        "</FlexStatement></FlexStatements></FlexQueryResponse>"
    ).encode()


OLD_TRADE = (
    '<Trade currency="CAD" assetCategory="STK" symbol="VIEJO" conid="1001" transactionID="{}" '
    'tradeDate="{:%Y%m%d}" quantity="10" tradePrice="1" proceeds="-10" ibCommission="0" '
    'buySell="BUY"/>'
)


HOLIDAYS = {date(2024, 1, 1), date(2022, 12, 26), date(2023, 12, 25)}


@pytest.fixture
def history(client, ready, monkeypatch):  # noqa: F811
    """Un bróker que, como el real, rechaza entero lo que empieza antes de la apertura.

    También rechaza los periodos que empiezan en festivo y los recorta a días hábiles.
    """
    asked = []
    monkeypatch.setattr(refresh, "_pause", lambda s: None)

    def run(opened, failure=None):
        def download(token, query, period=None):
            if period is None:
                return FLEX
            asked.append(period)
            begin, end = period
            assert begin <= end and (end - begin).days <= 364
            if failure and len(asked) == 3:
                return failure()
            if begin < opened or begin in HOLIDAYS or begin.weekday() > 4:
                raise flex.FlexRejected("1003", "no disponible")
            while end.weekday() > 4:
                end -= timedelta(days=1)
            trade = OLD_TRADE.format(begin.toordinal(), begin) if begin == opened else ""
            return _report(begin, end, trade, cash="7")

        monkeypatch.setattr(refresh.flex, "download", download)
        _login(client)
        client.post("/historico", follow_redirects=False)
        ready[-1].join(20)
        return client.get("/cuadre").text, asked

    return run


@pytest.mark.parametrize(
    "opened",
    [date(2021, 3, 17), date(2020, 11, 2), date(2022, 1, 3), date(2023, 12, 26),
     date(2025, 12, 31), date(2025, 12, 29)],
)
def test_history_reaches_the_opening_day(history, session, client, opened):  # noqa: F811
    page, asked = history(opened)
    assert "Interactive Brokers no entrega nada anterior" in page
    assert f"operaciones importadas del {opened:%d/%m/%Y} al 23/12/2026" in page
    assert "Búsqueda del" in page and "1 apuntes nuevos" in page
    assert len(asked) < 40
    assert "no incluye Corporate Actions ni Transfers" in page
    # El informe antiguo no cambia el símbolo ni las posiciones de hoy.
    assert "VIEJO" not in page and "ORO.F" in page
    assert "23/12/2026" in client.get("/").text


def test_history_stops_after_empty_years(history, client, monkeypatch, session):  # noqa: F811
    monkeypatch.setattr(refresh.flex.FlexStatement, "empty", True)
    _, asked = history(date(1990, 1, 1))
    assert len(asked) == 3


def _refused():
    raise flex.FlexRejected("1012", "La clave ha caducado.")


@pytest.mark.parametrize(
    ("failure", "shown"),
    [(_refused, "La clave ha caducado."), (lambda: FLEX, "no respetó las fechas")],
)
def test_history_failure_keeps_what_arrived(history, client, ready, failure, shown):  # noqa: F811
    page, asked = history(date(2020, 11, 2), failure)
    assert "se interrumpió" in page and shown in page
    assert f"importadas del {asked[1][0]:%d/%m/%Y} al" in page
    # El siguiente intento sigue donde se quedó.
    before = len(asked)
    client.post("/historico", follow_redirects=False)
    ready[-1].join(20)
    assert asked[before][1] == asked[1][0] - timedelta(days=1)


def test_missing_buy_by_hand(history, client, session):  # noqa: F811
    history(date(2022, 1, 3))
    account = session.scalars(select(Account)).one()
    inst = session.scalars(select(Instrument).where(Instrument.symbol == "ORO.F")).one()
    session.add(
        Entry(account_id=account.id, instrument_id=inst.id, kind="sell", currency="CAD",
              trade_date=date(2022, 2, 1), quantity=-1710, amount=1710, source="flex")
    )
    session.commit()
    page = client.get("/cuadre").text
    assert "Añadir la compra que falta" in page and 'value="1700"' in page
    url = f"/cuadre/{account.id}/{inst.id}"
    data = {"fecha": "2021-05-03", "cantidad": "1700", "precio": "0,5", "gastos": "2"}
    assert "positivos" in client.post(url, data=data | {"cantidad": "-1"}).text
    page = client.post(url, data=data).text
    assert "compra guardada" in page and "valores cuadran" in page
    entry = session.scalars(select(Entry).where(Entry.source == "manual")).one()
    assert (entry.amount, entry.currency) == (-852, "CAD")


def test_history_repairs_old_commissions(history, client, session, ready):  # noqa: F811
    opened = date(2022, 1, 3)
    _, asked = history(opened)
    entry = session.scalars(select(Entry).where(Entry.trade_date == opened)).one()
    entry.review = importing.OLD_COMMISSION_REVIEW
    session.commit()
    before = len(asked)
    client.post("/historico", follow_redirects=False)
    ready[-1].join(20)
    assert asked[before] == asked[0]  # vuelve a empezar desde el último informe
    session.expire_all()
    assert entry.review is None


def test_reimport_adds_the_commission_missing_before(session, user):
    importing.import_statements(session, user.id, flex.parse(FLEX), "archivo")
    trade, fee = (
        session.scalars(select(Entry).where(Entry.external_id == key)).one()
        for key in ("T504", "T504-comision")
    )
    trade.review = importing.OLD_COMMISSION_REVIEW
    session.delete(fee)
    session.flush()
    assert importing.import_statements(session, user.id, flex.parse(FLEX), "archivo")["new"] == 1
    assert trade.review is None


def test_history_needs_the_key_owner(client, session, ready):  # noqa: F811
    session.add(User(email="eva@example.com", password_hash=auth.hash_password(PASSWORD)))
    session.commit()
    _login(client, "eva@example.com")
    assert "no está configurada" in client.post("/historico").text and ready == []


def test_download_sends_dates_only_when_asking():
    seen = []

    def answer(request):
        seen.append(request.url.params)
        text = "<R><Status>Success</Status><ReferenceCode>9</ReferenceCode></R>"
        return httpx.Response(200, content=text if len(seen) == 1 else FLEX)

    http = httpx.Client(transport=httpx.MockTransport(answer))
    flex.download("k", "1", http, lambda s: None, period=(date(2024, 1, 2), date(2024, 12, 31)))
    assert (seen[0]["fd"], seen[0]["td"]) == ("20240102", "20241231")
    assert "fd" not in seen[1]
