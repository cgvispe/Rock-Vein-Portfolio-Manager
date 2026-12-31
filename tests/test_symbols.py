"""Lista de valores de OpenFIGI y último cierre de EODHD, siempre con respuestas simuladas."""

import json
import logging
from datetime import date, datetime, timedelta
from decimal import Decimal

import httpx
import pytest
from sqlalchemy import select

from cartera import agents, prices, quotes, studies, symbols
from cartera.models import Analysis, Symbol, SymbolList
from cartera.symbols import update

from .conftest import TODAY
from .test_agents import FORM, connected  # noqa: F401
from .test_web import _login, client  # noqa: F401

KEY = "clave-secreta-de-prueba"


def listed(code="CV", symbol="ZZQ", name="Zorzal Metals Corp"):
    return Symbol(code=code, symbol=symbol, kind="Common Stock", name=name, seen_on=TODAY)


@pytest.fixture
def figi(monkeypatch):
    """Dos páginas en TSXV y una en las demás. `sent` guarda lo que se ha enviado."""
    sent, broken = [], []
    real = httpx.Client

    def answer(request):
        body = json.loads(request.content)
        sent.append(body)
        if broken and len(sent) >= broken[0]:
            return httpx.Response(500)
        code, second = body["exchCode"], "start" in body
        rows = [{"ticker": f"{code}{'B' if second else 'A'}/U", "name": "ZORZAL METALS CORP"}]
        return httpx.Response(200, json={
            "data": rows, "total": 2 if code == "CV" else 1,
            **({"next": "sigue"} if code == "CV" and not second else {})
        })

    monkeypatch.setattr(
        symbols.httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(answer))
    )
    monkeypatch.setattr(symbols, "_pause", lambda seconds: None)
    return sent, broken


def test_download_sends_only_exchanges_and_is_kept_a_month(session, figi):
    sent, _ = figi
    assert update(session, TODAY) == len(symbols.LISTS) + 1
    assert set().union(*sent) == {"exchCode", "securityType2", "currency", "start"}
    assert symbols.get(session, "CA", "cva/u").name == "Zorzal Metals Corp"
    assert symbols.progress(session)[1] == 0
    assert update(session, TODAY + timedelta(days=29)) == 0


def test_interrupted_download_continues(session, figi):
    sent, broken = figi
    broken.append(2)
    with pytest.raises(symbols.SymbolError):
        update(session, TODAY)
    session.rollback()
    assert symbols.progress(session) == (1, len(symbols.LISTS))
    broken.clear()
    sent.clear()
    update(session, TODAY)
    assert sent[0]["start"] == "sigue"


def test_a_failing_list_waits_and_does_not_stop_the_others(session, monkeypatch):
    waits = []

    def answer(request):
        code = json.loads(request.content)["exchCode"]
        rows = [{"ticker": code, "name": "ZORZAL METALS CORP"}]
        # OpenFIGI contesta a veces 200 sin la lista.
        return httpx.Response(200, json={} if code == "CV" else {"data": rows, "total": 1})

    real = httpx.Client
    monkeypatch.setattr(
        symbols.httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(answer))
    )
    monkeypatch.setattr(symbols, "_pause", waits.append)
    with pytest.raises(symbols.SymbolError):
        update(session, TODAY)
    assert set(symbols.WAITS) <= set(waits)
    assert symbols.progress(session) == (len(symbols.EXCHANGES) - 1, 1)


def test_refresh_removes_what_is_no_longer_listed(session, figi):
    update(session, TODAY)
    session.add(listed())
    session.commit()
    update(session, TODAY + timedelta(days=31))
    assert symbols.get(session, "CA", "ZZQ") is None and symbols.get(session, "CA", "CVA.U")


def test_incomplete_answer_does_not_delete_the_list(session, monkeypatch):
    session.add(listed())
    before = TODAY - timedelta(days=40)
    session.add(SymbolList(
        code="CV", kind="Common Stock", started_on=before, finished_on=before
    ))
    session.scalars(select(Symbol)).one().seen_on = before
    session.commit()
    monkeypatch.setattr(symbols, "_page", lambda *args: {"data": [], "total": 90})
    monkeypatch.setattr(symbols, "_pause", lambda seconds: None)
    with pytest.raises(symbols.SymbolError):
        update(session, TODAY)
    session.rollback()
    assert symbols.get(session, "CA", "ZZQ")


def test_catalogue_companies_are_not_repeated(session):
    session.add_all([listed("UN", "AEM", "Agnico Eagle Mines Ltd"), listed()])
    session.commit()
    assert [x["k"] for x in symbols.outside(session)] == ["libre:CA:ZZQ"]


def year(end, sessions=250, price=lambda n: 1.25, **row):
    """Sesiones de lunes a viernes, de la más nueva a la más vieja. La 0 es la última."""
    days = [end - timedelta(days=n) for n in range(400)]
    days = [d for d in days if d.weekday() < 5][:sessions]
    return [{"date": d.isoformat(), "close": price(n), "adjusted_close": price(n),
             "volume": 1000, **row} for n, d in enumerate(days)]


@pytest.fixture
def eodhd(monkeypatch):
    monkeypatch.setenv("EODHD_KEY", KEY)
    quotes._seen.clear()
    asked, answer = [], [httpx.Response(200, json=year(date.today()))]

    def get(url, **kw):
        asked.append((url, kw["params"]))
        if isinstance(answer[0], Exception):
            raise answer[0]
        return answer[0]

    monkeypatch.setattr(quotes.httpx, "get", get)
    monkeypatch.setattr(quotes, "_checked", None)
    monkeypatch.setattr(quotes, "_tried", None)
    yield asked, answer
    quotes._seen.clear()


def test_last_close_is_asked_once_a_day(eodhd):
    asked, answer = eodhd
    answer[0] = httpx.Response(200, json=year(TODAY))
    for _ in range(2):
        assert quotes.last(listed(symbol="ZZQ.A"), TODAY).close == Decimal("1.25")
    assert len(asked) == 1 and asked[0][0].endswith("/ZZQ-A.V")


def test_london_pence_become_pounds(eodhd):
    eodhd[1][0] = httpx.Response(200, json=year(TODAY))
    found = quotes.last(listed("LN"), TODAY)
    assert (found.close, found.currency) == (Decimal("0.0125"), "GBP")
    assert found.history["maximo"] == pytest.approx(0.0125)


def test_year_summary():
    # Sube de 1 a 2 en línea recta; la última es la 0.
    h = quotes.summary(year(TODAY, price=lambda n: 2 - n / 249))
    assert (h["maximo"], h["minimo"], h["cambio"]) == (2, 1, 1)
    assert h["tendencia"] == "up" and h["cambio_3m"] > 0
    assert h["dias_negociados"] == h["dias_laborables"] == 65


def test_a_share_consolidation_is_not_a_gain():
    rows = year(TODAY)
    for row in rows[100:]:  # antes de agrupar 10 acciones en 1 cerraba a la décima parte
        row["close"] = 0.125
    h = quotes.summary(rows)
    assert h["cambio"] == 0 and h["maximo"] == h["minimo"] == 1.25


def test_days_without_trades_lower_the_average():
    h = quotes.summary(year(TODAY)[::5])  # solo vienen los días con operaciones
    assert h["negociado_al_dia"] == pytest.approx(1250 / 5) and h["dias_negociados"] == 13
    assert h["tendencia"] is None  # faltan sesiones: no se inventa


@pytest.mark.parametrize("rows, whole", [
    (year(TODAY, 120), False), (year(TODAY, 20), None), (year(TODAY, volume=None), None),
    (year(TODAY, adjusted_close=0), None),
])
def test_missing_data_is_not_filled_in(rows, whole):
    h = quotes.summary(rows)
    assert h is None if whole is None else h["maximo"] is None


def test_the_close_survives_without_a_summary(eodhd):
    eodhd[1][0] = httpx.Response(200, json=[{"date": TODAY.isoformat(), "close": 1.25}])
    found = quotes.last(listed(), TODAY)
    assert found.close == Decimal("1.25") and found.history is None


def test_an_old_close_is_not_a_price(eodhd):
    eodhd[1][0] = httpx.Response(200, json=year(TODAY - timedelta(days=30)))
    assert "suspendida" in quotes.last(listed(), TODAY).problem


@pytest.mark.parametrize("answer", [
    httpx.Response(401), httpx.Response(429), httpx.Response(200, json=[]),
    httpx.Response(200, text="<html>"), httpx.Response(200, json={"error": "x"}),
    httpx.Response(200, json=[{"date": "2026-01-02", "close": "NaN"}]),
    httpx.ConnectError(f"https://eodhd.com/?api_token={KEY}"),
])
def test_a_failure_leaves_the_price_to_the_user(eodhd, answer, caplog):
    caplog.set_level(logging.INFO)
    eodhd[1][0] = answer
    found = quotes.last(listed(), TODAY)
    assert found.close is None and found.problem
    assert KEY not in found.problem + caplog.text


def test_check_says_which_exchanges_are_covered(eodhd, monkeypatch):
    asked, _ = eodhd

    def get(url, **kw):
        asked.append(url)
        return httpx.Response(403) if url.endswith((".V", ".AU")) else httpx.Response(
            200, json=year(TODAY)
        )

    monkeypatch.setattr(quotes.httpx, "get", get)
    quotes.check(TODAY)
    _, found = quotes.checked()
    assert [c.place for c in found if c.quote.close] == ["EE. UU.", "TSX", "Londres"]
    assert {c.quote.problem for c in found} == {"", "Tu plan no incluye esta bolsa."}
    assert len(asked) == len(quotes.SAMPLES)
    monkeypatch.setenv("EODHD_KEY", "otra")
    assert quotes.checked() is None


@pytest.mark.parametrize("status", [401, 402, 403, 429])
def test_check_stops_if_nothing_would_answer(eodhd, status):
    eodhd[1][0] = httpx.Response(status)
    quotes.check(TODAY)
    assert len(eodhd[0]) == 1 and len(quotes.checked()[1]) == 1


OPEN = datetime(2027, 1, 5, 12, tzinfo=prices.NEW_YORK)  # martes


def test_canada_during_the_session(eodhd):
    asked, answer = eodhd
    stamp = int((OPEN - timedelta(minutes=17)).timestamp())
    answer[0] = httpx.Response(200, json=[
        {"code": "AEM.TO", "timestamp": stamp, "close": 220, "previousClose": 200, "volume": 5000},
        {"code": "AFM.V", "timestamp": "NA", "close": "NA", "previousClose": 1, "volume": "NA"},
    ])
    quotes.try_canada(OPEN)
    trial = quotes.tried()
    (url, params), = asked
    assert url.endswith("/real-time/AEM.TO") and params["s"] == "AFM.V"  # siempre las mismas
    big, small = trial.rows
    assert trial.open and (big.place, big.minutes, big.volume) == ("TSX", 17, 5000)
    assert (big.price, big.change) == (220, Decimal("0.1"))
    assert small.place == "TSXV" and small.price is None


@pytest.mark.parametrize("answer", [
    httpx.Response(403), httpx.Response(402), httpx.Response(500), httpx.ConnectError("clave"),
    httpx.Response(200, text="no es json"), httpx.Response(200, json={"code": "AEM.TO"}),
])
def test_a_failed_trial_is_explained(eodhd, monkeypatch, answer):
    eodhd[1][0] = answer
    quotes.try_canada(OPEN)
    trial = quotes.tried()
    assert "EODHD" in trial.problem and "clave-" not in trial.problem and not trial.rows
    monkeypatch.setenv("EODHD_KEY", "otra")
    assert quotes.tried() is None


def test_httpx_does_not_log_the_key():
    assert logging.getLogger("httpx").level >= logging.WARNING


def test_nothing_is_asked_without_key_or_for_the_cse(eodhd, monkeypatch):
    assert "CSE" in quotes.last(listed("CF"), TODAY).problem
    monkeypatch.delenv("EODHD_KEY")
    assert quotes.last(listed(), TODAY) == quotes.Quote()
    assert eodhd[0] == []


def test_choose_a_listed_company(client, session, user, connected, eodhd):  # noqa: F811
    session.add(listed())
    session.commit()
    assert client.get("/analisis/simbolos", follow_redirects=False).status_code != 200
    _login(client)
    assert client.get("/analisis/simbolos").json() == [
        ["Zorzal Metals Corp", "ZZQ", "TSXV", "libre:CA:ZZQ"]
    ]
    assert "TSXV: ZZQ" in client.get("/analisis?buscar=zorzal").text
    assert eodhd[0] == []  # buscar no pregunta nada a nadie
    page = client.get("/analisis?clave=libre:CA:ZZQ").text
    assert "Zorzal Metals Corp" in page and 'value="1,25"' in page and "según EODHD" in page
    assert studies.subject(session, user, "libre:CA:NOHAY") is None
    assert studies.subject(session, user, "libre:XX:ZZQ") is None


def _order(client, **changes):  # noqa: F811
    form = {k: v for k, v in FORM.items() if k != "compania"} | {"clave": "libre:CA:ZZQ"}
    return client.post("/analisis", data=form | changes)


def test_agents_get_the_year_and_the_update_a_new_one(  # noqa: F811
    client, session, user, connected, eodhd  # noqa: F811
):
    session.add(listed())
    session.commit()
    _login(client)
    page = _order(client).text
    assert "La acción en el último año" in page and "65 de 65" in page
    first = session.scalars(select(Analysis)).one()
    market = agents.market_of(first)["ultimo_año_de_la_accion"]
    assert market["negociado_al_dia_de_media_en_3_meses"] == "1250 CAD"
    role = next(r for r in agents.ROLES if r.key == "riesgos")
    sent = agents.prompt_text(role, first.steps, market=agents.market_of(first))
    assert "ultimo_año_de_la_accion" in sent and KEY not in sent
    assert len(eodhd[0]) == 1  # la página y el envío usan la misma consulta

    first.status = agents.DONE
    first.steps = {**first.steps, "datos": {"cifras": [], "faltan": []}}
    session.commit()
    assert studies.redo(session, first, None).steps["historico"] == first.steps["historico"]
    quotes._seen.clear()
    eodhd[1][0] = httpx.Response(200, json=year(date.today(), volume=2000))
    client.post(f"/analisis/{first.id}/actualizar", data={"precio": "5", "texto1": "Nota nueva."})
    last = session.scalars(select(Analysis).order_by(Analysis.id.desc())).first()
    assert last.updates == 1 and last.steps["historico"]["negociado_al_dia"] == 2500


def test_the_year_is_left_out_in_another_currency(  # noqa: F811
    client, session, user, connected, eodhd  # noqa: F811
):
    session.add(listed())
    session.commit()
    _login(client)
    _order(client, divisa="USD")
    assert "historico" not in session.scalars(select(Analysis)).one().steps


def test_price_is_not_asked_with_the_ai_off(client, session, user, eodhd):  # noqa: F811
    session.add(listed())
    session.commit()
    _login(client)
    client.get("/analisis?clave=libre:CA:ZZQ")
    assert eodhd[0] == []
