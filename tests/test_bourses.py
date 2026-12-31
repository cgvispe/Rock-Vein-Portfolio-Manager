"""Bolsas de metales: reloj, boletín de Cochilco, posiciones de la CFTC y pantalla."""

import json
import re
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import httpx
import pytest
from sqlalchemy import select

from cartera import bourses, cftc, cochilco, market_sources, venues
from cartera.models import MarketPoint

from .conftest import TODAY
from .test_languages import _english, _left
from .test_web import _login, client  # noqa: F401

MADRID = ZoneInfo("Europe/Madrid")
# Cifras inventadas, con la forma que tiene el texto del boletín, números de las gráficas incluidos.
TEXT = """
 Cotizaciones en Bolsa de Metales de Londres (LME)
 diciembre 23, 2026        Variación %
   Contado          453,592     1,00     520 520
   Contado       10.000,00     1,00
 Cotizaciones en Bolsa Shanghai Future Exchange (SHFE)
 Bolsa de Metales de Londres (LME Apertura)
 Fecha  INVENTARIOS (T.M.) Variación (T.M.) 1.200 1.104
 22-dic-2026     200.000    1.000
 23-dic-2026     202.000     2.000   1.000
   % Variación  1,00  800 704
 . Bolsa de Nueva York Mercantile Exchange (COMEX Cierre)
 21-dic-2026     400.000    600
 22-dic-2026     398.000   -2.000400
   % Variación  -0,50
 Bolsa Shanghai Future Exchange (SHFE Cierre) 200
 30-sept-2026     50.000     0
 18-dic-2026     25.000   -25.000 0
   % Variación  -50,00 LME COMEX SHFE Total
 Aluminio      2.000,0     90,72     -1,00
 Plomo         1.000,0     45,36     -1,00
 Níquel       15.000,0    680,39     -1,00
 Zinc          3.000,0    136,08     -1,00
 Estaño       40.000,0  1.814,37     -1,00
 Carbonato de Litio 99,5% min Fob SudAmérica     US$/Kg
 22.Dic.2026     15,00
"""
DAY = date(2026, 12, 23)
LINK = '<a href="https://www.cochilco.cl/web/download/1/diciembre-2026/{0}/rueda-{0}-12-2026.pdf">'


def _at(text, zone=MADRID):
    return datetime.fromisoformat(text).replace(tzinfo=zone)


def _open(key, text, zone=MADRID):
    venue = next(x for x in venues.VENUES if x.key == key)
    return venues.status(venue, _at(text, zone))


@pytest.mark.parametrize(("key", "moment", "expected"), [
    ("lme", "2027-01-13 01:59", False), ("lme", "2027-01-13 02:00", True),
    ("lme", "2027-01-13 20:00", False), ("lme", "2027-03-26 12:00", False),  # Viernes Santo
    ("lme", "2027-07-13 02:00", True),  # en verano, la misma hora aquí
    ("comex", "2027-01-11 00:30", True), ("comex", "2027-01-10 23:30", False),
    ("comex", "2027-01-15 22:59", True), ("comex", "2027-01-15 23:00", False),
    ("comex", "2027-01-18 20:31", False), ("comex", "2027-01-19 00:01", True),  # cierre adelantado
    ("shfe", "2027-01-13 03:20", False), ("shfe", "2027-01-13 03:30", True),  # descanso
    ("shfe", "2027-01-13 17:59", True), ("shfe", "2027-01-13 18:00", False),
    ("shfe_oro", "2027-01-13 19:29", True), ("dce", "2027-01-13 16:00", False),
    ("shfe", "2027-07-13 02:30", False),  # China no cambia la hora: aquí abre a las 3:00
    ("gfex", "2027-01-13 15:00", False),
    ("sgx", "2027-01-13 13:05", False), ("sgx", "2027-01-13 13:20", True),
])
def test_each_venue_opens_and_closes_at_its_time(key, moment, expected):
    assert _open(key, moment).open is expected


def test_china_skips_the_night_before_a_holiday():
    assert not _open("shfe", "2026-12-31 15:00").open  # víspera de Año Nuevo
    assert _open("shfe", "2027-01-15 15:00").open  # un viernes corriente sí abre de noche
    closed = _open("shfe", "2027-02-04 15:00")  # Año Nuevo chino: diez días sin abrir
    assert not closed.open and closed.until == _at("2027-02-15 09:00", venues.SHANGHAI)


def test_what_is_not_known_is_said():
    assert venues.clock(_at("2026-12-31 15:00"), MADRID).doubt
    clock = venues.clock(_at("2027-01-13 15:00"), MADRID)
    assert not clock.doubt and not clock.outdated
    assert venues.clock(_at("2028-01-03 15:00"), MADRID).outdated
    start, end = clock.data["dia"]
    assert end - start == 864e5 and set(clock.data["bolsas"]) == {x.key for x in venues.VENUES}


def test_next_auctions():
    found = {x.metals: x.at for x in venues.auctions(_at("2027-01-13 12:00"))}
    assert found == {
        "Oro": _at("2027-01-13 16:00"), "Plata": _at("2027-01-13 13:00"),
        "Platino y paladio": _at("2027-01-13 15:00"),
    }
    eve = venues.auctions(_at("2026-12-31 12:00"))  # en Nochevieja no hay subasta de tarde
    assert [x.at for x in eve] == [
        _at("2027-01-04 11:30"), _at("2026-12-31 13:00"), _at("2027-01-04 10:45")]
    late = venues.auctions(_at("2027-03-25 20:00"))  # Viernes Santo y Lunes de Pascua
    assert late[0].at == _at("2027-03-30 11:30")


def test_bulletin_is_read():
    rows = cochilco.parse(TEXT, DAY)
    assert {(k, d): v for k, d, v in rows} == {
        ("lme_cobre", DAY): 10000, ("lme_aluminio", DAY): 2000, ("lme_plomo", DAY): 1000,
        ("lme_niquel", DAY): 15000, ("lme_zinc", DAY): 3000, ("lme_estano", DAY): 40000,
        ("stock_lme", date(2026, 12, 22)): 200000, ("stock_lme", DAY): 202000,
        ("stock_comex", date(2026, 12, 21)): 400000, ("stock_comex", date(2026, 12, 22)): 398000,
        ("stock_shfe", date(2026, 9, 30)): 50000, ("stock_shfe", date(2026, 12, 18)): 25000,
        ("litio", date(2026, 12, 22)): 15,
    }


def test_london_holiday_keeps_the_stocks():
    text = re.sub(r"Contado .*", "Contado Feriado 0,00", TEXT)
    assert {k for k, _, _ in cochilco.parse(text, DAY)} == {
        "stock_lme", "stock_comex", "stock_shfe", "litio"}


@pytest.mark.parametrize(("old", "new", "what"), [
    ("10.000,00", "1.000,00", "cobre"), ("136,08", "36,08", "zinc"),
    ("202.000", "20.000", "inventarios"), ("(COMEX Cierre)", "", "inventarios"),
    ("diciembre 23", "diciembre 22", "fecha"), ("15,00\n", "\n", "litio"),
])
def test_a_figure_that_does_not_add_up_is_refused(old, new, what):
    with pytest.raises(market_sources.SourceError, match=what):
        cochilco.parse(TEXT.replace(old, new), DAY)


def test_a_broken_file_is_refused():
    for content in (b"<html>", b"%PDF-1.4 roto", b"%PDF" + b"0" * cochilco.LARGEST):
        with pytest.raises(market_sources.SourceError, match="archivo"):
            cochilco.read(content)


def _stored(session):
    return {(p.series, p.day): p.value for p in session.scalars(select(MarketPoint))}


def test_only_missing_bulletins_are_downloaded(session, monkeypatch):
    asked = []

    def content(url):
        asked.append(url)
        page = "".join(LINK.format(d) for d in (24, 23, 22))
        return page.encode() if url == cochilco.INDEX else url[-14:-12].encode()

    def text(content):
        day = int(content)
        return "roto" if day == 22 else TEXT.replace("diciembre 23", f"diciembre {day}")
    monkeypatch.setattr(cochilco, "_content", content)
    monkeypatch.setattr(cochilco, "read", text)
    monkeypatch.setattr(cochilco, "_pause", lambda seconds: None)
    # El del 22 está mal: se avisa, pero los otros se guardan.
    with pytest.raises(market_sources.SourceError):
        cochilco.update(session, TODAY)
    assert {d.day for k, d in _stored(session) if k == "lme_cobre"} == {23, 24}
    asked.clear()
    cochilco.update(session, TODAY)
    assert asked == [cochilco.INDEX]


def test_links_only_to_the_official_site():
    page = LINK.format(23) + LINK.format(24).replace("www.cochilco.cl", "malo.example")
    assert list(cochilco.links(page)) == [DAY]


def _cot(day, up, down, total=1000, code="088691"):
    return {"cftc_contract_market_code": code, "report_date_as_yyyy_mm_dd": f"{day}T00:00:00.000",
            "m_money_positions_long_all": str(up), "m_money_positions_short_all": str(down),
            "open_interest_all": str(total)}


def test_positions_are_read(session, monkeypatch):
    asked, reply = [], [_cot("2026-12-15", 300, 100), _cot("2026-12-22", 350, 100)]

    def get(url):
        asked.append(url)
        return httpx.Response(200, json=reply, request=httpx.Request("GET", url))
    monkeypatch.setattr(cftc, "_get", get)
    cftc.update(session, TODAY)
    cftc.update(session, TODAY)
    assert "2025-12-23" in asked[0] and "2026-11-21" in asked[1]
    bet = bourses.board(session, TODAY).bets[0]
    assert (bet.name, bet.net, bet.share, bet.change, bet.place) == ("Oro", 250, 0.25, 50, None)
    for wrong in ([_cot("2026-12-22", 2000, 1)], [_cot("2026-12-22", -1, 1)], [{}], {"error": 1}):
        with pytest.raises(market_sources.SourceError):
            cftc.parse(wrong)


def _fill(session):
    market_sources.store(session, cochilco.parse(TEXT, DAY))
    market_sources.store(session, [("lme_cobre", DAY - timedelta(days=1), 8000.0)])
    for i in range(40):
        day = date(2026, 12, 22) - timedelta(weeks=i)
        market_sources.store(session, cftc.parse([_cot(day, 500 - i, 100)]))
    session.commit()


def test_board(session):
    _fill(session)
    board = bourses.board(session, TODAY)
    copper = board.prices[0]
    assert (copper.name, copper.value, copper.unit) == ("Cobre", 10000, "USD/t")
    assert copper.change == pytest.approx(0.25) and copper.path == "M0.0 28.0L100.0 2.0"
    assert not copper.stale and board.prices[-1].unit == "USD/kg"
    assert board.stock == 625000 and board.bets[0].place == 1
    late = bourses.board(session, TODAY + timedelta(days=30))
    assert all(x.stale for x in [*late.prices, *late.stocks, *late.bets])


def test_page(client, session):  # noqa: F811
    _login(client)
    text = client.get("/mercado").text
    assert "Todavía no hay cierres guardados" in text and "Todavía no hay posiciones" in text
    _fill(session)
    # La pantalla usa la fecha de hoy; los datos de prueba pueden haber envejecido.
    text = client.get("/mercado").text
    assert set(json.loads(re.search(r'id="horarios">(.*?)</script>', text)[1])) == {
        "ahora", "dia", "bolsas"}
    assert text.count("data-bolsa=") == len(venues.VENUES)


def test_page_in_english(client, session):  # noqa: F811
    _fill(session)
    _english(client)
    text = client.get("/mercado").text
    assert "What funds are betting on in New York" in text and not _left(text)


def test_the_clock_asks_nobody(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("conexión externa")
    monkeypatch.setattr("socket.getaddrinfo", refuse)
    assert len(venues.clock(datetime.now(UTC), MADRID).venues) == len(venues.VENUES)
