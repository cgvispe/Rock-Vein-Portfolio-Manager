import io
import json
import re
import zipfile
from datetime import date, timedelta
from decimal import Decimal

import httpx
import pytest
from sqlalchemy import func, select

from cartera import fx, market, xlsx
from cartera import market_sources as sources
from cartera import technical as ta
from cartera.models import FxRate, MarketPoint

from .conftest import TODAY
from .test_web import _login, client  # noqa: F401

M = xlsx.MAIN
RATES = """<feed xmlns:d="urn:d" xmlns:m="urn:m"><entry><content><m:properties>
<d:NEW_DATE>2026-12-23T00:00:00</d:NEW_DATE><d:TC_10YEAR>2.86</d:TC_10YEAR><d:BC_10YEAR>5.01</d:BC_10YEAR>
</m:properties></content></entry><entry><content><m:properties>
<d:NEW_DATE>2026-12-24T00:00:00</d:NEW_DATE><d:TC_10YEAR></d:TC_10YEAR><d:BC_10YEAR>5.04</d:BC_10YEAR>
</m:properties></content></entry></feed>"""
DOLLAR = '''"Series Description","Broad","Major"
"Unit:","Index","Index"
"Time Period","JRXWTFB_N.B","JRXWTFN_N.B"
2026-12-17,125.7824,119.1
2026-12-18,ND,ND
'''
STOCKS = """REF_AREA,MEASURE,TIME_PERIOD,OBS_VALUE,BASE_PER
CAN,SHARE,2026-11,245.6,2015
USA,SHARE,2026-11,224.1,2015
AUS,SHARE,2026-11,161.9,2015
GBR,SHARE,2026-11,161.8,2015
GBR,SHARE,2026-12,,2015
"""


def _book(units=("($/troy oz)", "($/troy oz)", "($/mt)", "($/mt)", "($/mt)", "($/bbl)",
                 "($/mmbtu)", "($/mmbtu)", "($/mt)", "($/mt)", "($/mt)", "($/dmtu)", "($/mt)")):
    names = ("Silver", "Platinum", "Copper", "Nickel", "Tin ", "Crude oil, Brent",
             "Natural gas, Europe", "Natural gas, US", "Aluminum", "Zinc", "Lead",
             "Iron ore, cfr spot", "Coal, Australian")
    lines = [("Aviso",), ("", *names), ("", *units),
             ("2026M10", 57, 1620, 14500, 15430, 51700, 125, 28.5, 2.96, 3000, 3600, 1900, 99, 140),
             ("2026M11", 47.4, 1421, 13109, "..", 44151, 95.3, 28.37, 2.94, 3093, 3735, 1837,
              90.6, 146.4)]
    shared = [str(v) for line in lines for v in line if isinstance(v, str)]

    def cell(ref, v):
        return (f'<c r="{ref}" t="s"><v>{shared.index(v)}</v></c>' if isinstance(v, str)
                else f'<c r="{ref}"><v>{v}</v></c>')
    rows = "".join(
        f"<row>{''.join(cell(f'{chr(65 + c)}{r}', v) for c, v in enumerate(line))}</row>"
        for r, line in enumerate(lines, 1)
    )
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("xl/workbook.xml", f'<workbook xmlns="{M}" xmlns:r="{xlsx.REL}"><sheets>'
                   '<sheet name="Otra" r:id="r1"/><sheet name="Monthly Prices" r:id="r2"/>'
                   "</sheets></workbook>")
        z.writestr("xl/_rels/workbook.xml.rels", '<Relationships><Relationship Id="r2" '
                   'Target="worksheets/sheet2.xml"/></Relationships>')
        z.writestr("xl/sharedStrings.xml", f'<sst xmlns="{M}">' + "".join(
            f"<si><t>{s}</t></si>" for s in shared) + "</sst>")
        z.writestr("xl/worksheets/sheet2.xml", f'<worksheet xmlns="{M}">{rows}</worksheet>')
    return out.getvalue()


@pytest.fixture
def web(monkeypatch):
    """Las respuestas de cada fuente. Devuelve las direcciones pedidas; se puede cambiar una."""
    asked, replies = [], {
        "api.nbp.pl": '[{"data":"2026-12-23","cena":476.9}]',
        "home.treasury.gov": RATES, "www.federalreserve.gov": DOLLAR,
        "www.worldbank.org": '<a href="https://thedocs.worldbank.org/en/doc/x-1/related/'
                             'CMO-Historical-Data-Monthly.xlsx">',
        "thedocs.worldbank.org": _book(), "sdmx.oecd.org": STOCKS,
    }

    def get(url, timeout):
        asked.append(url)
        reply = replies[httpx.URL(url).host]
        if isinstance(reply, list):
            reply = reply.pop(0) if len(reply) > 1 else reply[0]
        status = reply if isinstance(reply, int) else 200
        content = b"" if isinstance(reply, int) else reply if isinstance(reply, bytes) \
            else reply.encode()
        return httpx.Response(status, content=content, request=httpx.Request("GET", url))
    monkeypatch.setattr(sources.httpx, "get", get)
    monkeypatch.setattr(sources, "_pause", lambda seconds: None)
    monkeypatch.setattr(sources, "currencies", lambda session, today: None)
    return type("Web", (), {"asked": asked, "replies": replies})


def _update(session):
    return sources.update(session, TODAY, lambda exc: type(exc).__name__)


def _stored(session):
    return {(p.series, p.day): p.value for p in session.scalars(select(MarketPoint))}


def test_each_source_is_read(session, web):
    assert _update(session) == {}
    stored = _stored(session)
    november = date(2026, 11, 1)
    assert stored["oro", date(2026, 12, 23)] == 476.9
    assert stored["real10", date(2026, 12, 23)] == 2.86
    assert ("real10", date(2026, 12, 24)) not in stored
    assert stored["tipo10", date(2026, 12, 24)] == 5.04
    assert stored["dolar", date(2026, 12, 17)] == 125.7824
    assert ("dolar", date(2026, 12, 18)) not in stored
    assert (stored["plata", november], stored["cobre", november]) == (47.4, 13109)
    assert ("niquel", november) not in stored
    assert (stored["hierro", november], stored["carbon", november]) == (90.6, 146.4)
    assert stored["bolsa_ca", november] == 245.6 and ("bolsa_gb", date(2026, 12, 1)) not in stored


def test_todays_prices_in_the_units_of_a_valuation(session, web):
    assert _update(session) == {}
    session.add_all([
        FxRate(currency=c, rate_date=date(2026, 12, 23), per_eur=v)
        for c, v in (("USD", Decimal("1.18")), ("PLN", Decimal("4.248")))
    ])
    session.flush()
    spots = market.spots(session, TODAY)
    assert round(spots["cobre"].price, 3) == Decimal("5.946")  # 13.109 USD por tonelada
    assert spots["gas_ue"].price == Decimal("28.37") and spots["brent"].price == Decimal("95.3")
    assert round(spots["oro"].price) == 4120 and spots["oro"].daily  # 476,9 eslotis por gramo
    # Para una minera, la energía es un coste: que suba la perjudica.
    assert {market.SERIES[k].good for k in ("brent", "gas_ue", "gas_us")} == {-1}
    assert market.spots(session, date(2027, 6, 1)) == {}  # demasiado viejos


def test_only_what_is_missing_is_asked_again(session, web):
    web.replies["thedocs.worldbank.org"] = _book()
    _update(session)
    web.asked.clear()
    assert _update(session) == {}
    # Del oro, un solo tramo, solapado una semana; las bolsas ya tienen noviembre.
    assert [u for u in web.asked if "nbp" in u] == [sources.GOLD.format("2026-12-16", TODAY)]
    assert not any("oecd" in u for u in web.asked)


def test_one_failure_does_not_stop_the_rest(session, web):
    web.replies["home.treasury.gov"] = 503
    web.replies["thedocs.worldbank.org"] = _book(units=("($/kg)",) * 13)
    assert _update(session) == {
        "Tipos (Tesoro de EE. UU.)": "HTTPStatusError",
        "Metales (Banco Mundial)": "El Banco Mundial ha cambiado la columna de Plata.",
    }
    assert {k for k, _ in _stored(session)} == {
        "oro", "dolar", "bolsa_ca", "bolsa_us", "bolsa_au", "bolsa_gb"}


def test_dollar_waits_for_the_file(session, web):
    web.replies["www.federalreserve.gov"] = ["", "", DOLLAR]
    assert _update(session) == {}
    web.replies["www.federalreserve.gov"] = ""
    assert "a tiempo" in _update(session)["Dólar (Reserva Federal)"]


def test_missing_days_are_not_errors(web):
    web.replies["api.nbp.pl"] = 404
    assert sources.gold(date(2026, 12, 26), date(2026, 12, 27)) == []
    # El 1 de enero el Tesoro aún no tiene el año nuevo.
    web.replies["home.treasury.gov"] = [RATES, 404, RATES, 404]
    assert len(sources.rates(date(2026, 12, 20), date(2027, 1, 1))) == 3
    web.replies["home.treasury.gov"] = 404
    with pytest.raises(httpx.HTTPStatusError):
        sources.rates(date(2026, 12, 20), date(2027, 1, 1))


def test_revised_values_replace_the_old_ones(session):
    for value in (1.0, 2.0):
        sources.store(session, [("cobre", date(2026, 11, 1), value)])
    assert _stored(session) == {("cobre", date(2026, 11, 1)): 2.0}


def test_currency_history_is_downloaded_once(session, monkeypatch):
    since, asked = TODAY - timedelta(days=30), []

    def download(url):
        asked.append(url)
        return [{"currency": c, "rate_date": TODAY - timedelta(days=i), "per_eur": 2}
                for c in ("CAD", "JPY") for i in range(60)]
    monkeypatch.setattr(fx, "_download", download)
    fx.fill(session, {"CAD"}, since)
    fx.fill(session, {"CAD"}, since)
    assert asked == [fx.URL_ALL]
    assert session.scalar(select(func.min(FxRate.rate_date))) == since
    assert set(session.scalars(select(FxRate.currency))) == {"CAD"}


def _fill(session, days=700):
    """El oro sube, el dólar baja y el dólar canadiense no se mueve."""
    for i in range(days):
        day = TODAY - timedelta(days=days - 1 - i)
        if day.weekday() > 4:
            continue
        for currency, per_eur in (("USD", 1.25), ("CAD", 1.6), ("PLN", 5)):
            session.merge(FxRate(currency=currency, rate_date=day, per_eur=per_eur))
        session.add(MarketPoint(series="oro", day=day, value=400 + i))
        session.add(MarketPoint(series="dolar", day=day, value=200 - i / 10))
    session.commit()


def test_indicators_say_who_benefits(session):
    _fill(session)
    items = {x.series.key: x for x in market.indicators(session, TODAY)}
    assert list(items) == ["oro", "dolar", "cad"]
    # 1099 eslotis por gramo, a 4 eslotis por dólar.
    assert items["oro"].reading.last == pytest.approx(1099 * market.OUNCE / 4)
    assert (items["oro"].reading.trend, items["oro"].wind) == (ta.UP, 1)
    assert (items["dolar"].reading.trend, items["dolar"].wind) == (ta.DOWN, 1)
    assert items["cad"].reading.last == pytest.approx(0.78125)
    assert not items["oro"].stale
    late = market.indicators(session, TODAY + timedelta(days=20))
    assert all(x.stale for x in late)
    metals = market.groups(list(items.values()))[0]
    assert (metals.name, metals.wind, metals.good, metals.bad) == ("Metales", 1, 1, 0)


def test_page_shows_trends_and_what_is_missing(client, session):  # noqa: F811
    _login(client)
    assert "Sin datos todavía: Oro" in client.get("/mercado").text
    _fill(session)
    text = client.get("/mercado").text
    assert "A favor de las mineras" in text and "Alcista" in text
    assert "Sin datos todavía: Plata" in text
    data = json.loads(re.search(r'id="mercado">(.*?)</script>', text, re.S)[1])
    assert set(data) == {"oro", "dolar", "cad"} and len(data["oro"]["points"][-1]) == 4


def test_opening_the_page_downloads_nothing(client, session, monkeypatch):  # noqa: F811
    _fill(session)
    _login(client)

    def refuse(*args, **kwargs):
        raise AssertionError("conexión externa")
    monkeypatch.setattr(sources.httpx, "get", refuse)
    assert client.get("/mercado").status_code == 200
