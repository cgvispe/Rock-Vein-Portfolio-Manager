"""Alertas: qué las hace saltar, que no se repitan y que se puedan silenciar."""

import threading
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select

from cartera import alerts, companies, flex, i18n, importing, prices, sec
from cartera.models import (
    Alert,
    AlertRule,
    CompanyPrice,
    InsiderTrade,
    Instrument,
    MarketPoint,
    Price,
    Screen,
    SecAccounts,
    SecFiling,
    SecRun,
    Watch,
)

from .conftest import FLEX, TODAY
from .test_web import _login, client  # noqa: F401


@pytest.fixture
def follow(session, user):
    session.add(Watch(user_id=user.id, company_key="cameco", name="Cameco"))
    session.commit()


@pytest.fixture
def held(session, user):
    importing.import_statements(session, user.id, flex.parse(FLEX), "archivo")
    session.commit()
    return session.scalars(select(Instrument).where(Instrument.symbol == "ORO.F")).one()


def _rule(session, user, kind, target, threshold, side="", **more):
    rule = AlertRule(
        user_id=user.id, kind=kind, target=target, threshold=Decimal(threshold), side=side,
        since=TODAY, **more,
    )
    session.add(rule)
    session.commit()
    return rule


def _told(session, kind=""):
    session.expire_all()
    return [
        alerts.tell(a).title for a in session.scalars(select(Alert).order_by(Alert.id))
        if not kind or a.kind == kind
    ]


def _close(session, instrument, day, close):
    session.merge(Price(
        instrument_id=instrument.id, price_date=day, close=Decimal(close), source="flex"
    ))
    session.commit()


def _filing(session, accession, form="6-K", title="", days=1, key="cameco"):
    session.add(SecFiling(
        accession=accession, company_key=key, cik=1, form=form,
        filed_on=TODAY - timedelta(days=days), title=title, body="", cut=False, topics=[],
    ))
    session.flush()


def _trade(session, accession, code="P", shares=1000, price=50, planned=False):
    session.add(InsiderTrade(
        accession=accession, person="Ana Ficticia", role="CEO", security="Common",
        trade_date=TODAY - timedelta(days=2), code=code, acquired=code == "P",
        shares=Decimal(shares), price=price and Decimal(price), derivative=False,
        planned=planned,
    ))


def test_level_warns_once_per_crossing(session, user, held):
    rule = _rule(session, user, alerts.LEVEL, f"valor:{held.id}", "3", alerts.ABOVE)
    steps = [("2.9", 0), ("3.1", 1), ("3.2", 1), ("2.97", 1), ("3.05", 1), ("2.8", 1), ("3", 2)]
    day = TODAY
    for close, expected in steps:
        day += timedelta(days=1)
        _close(session, held, day, close)
        alerts.check(session, user, day)
        alerts.check(session, user, day)
        assert len(_told(session, alerts.LEVEL)) == expected, close
    assert _told(session, alerts.LEVEL)[0] == "ORO FICTICIO CORP sube hasta tu nivel de 3 CAD"
    # Un precio viejo no dice nada de hoy.
    rule.state = {"met": False, "from": day.isoformat()}
    session.commit()
    alerts.check(session, user, day + timedelta(days=30))
    assert len(_told(session, alerts.LEVEL)) == 2


def test_level_below_and_split(session, user, held):
    inst = session.scalars(select(Instrument).where(Instrument.symbol == "COBF")).one()
    low = _rule(session, user, alerts.LEVEL, f"valor:{held.id}", "2", alerts.BELOW)
    # El desdoblamiento del informe es del 1 de octubre: este nivel es de antes.
    old = _rule(
        session, user, alerts.LEVEL, f"valor:{inst.id}", "30", alerts.BELOW,
        state={"met": False, "from": "2026-09-01"},
    )
    alerts.check(session, user, TODAY)
    assert low.state["met"] is False and old.enabled is False
    assert _told(session, alerts.LEVEL) == ["COBRE FICTICIO INC: revisa tu nivel de 30 USD"]
    _close(session, held, TODAY, "1.9")
    alerts.check(session, user, TODAY)
    assert _told(session, alerts.LEVEL)[-1].startswith("ORO FICTICIO CORP baja hasta")


def test_sharp_move_is_told_again_only_if_it_grows(session, user, held):
    _close(session, held, TODAY - timedelta(days=1), "2.5")
    for close, expected in (("2.3", 0), ("2.2", 1), ("2.1", 1), ("1.9", 2), ("2.2", 2)):
        _close(session, held, TODAY, close)
        alerts.check(session, user, TODAY)
        assert len(_told(session, alerts.MOVE)) == expected, close
    assert _told(session, alerts.MOVE) == [
        "ORO FICTICIO CORP baja un 12,0 %", "ORO FICTICIO CORP baja un 24,0 %"]


def test_no_move_between_distant_or_old_closes(session, user, held):
    _close(session, held, TODAY - timedelta(days=30), "5")
    session.query(Price).filter(Price.price_date == TODAY - timedelta(days=1)).delete()
    session.commit()
    alerts.check(session, user, TODAY)
    _close(session, held, TODAY - timedelta(days=1), "5")
    alerts.check(session, user, TODAY + timedelta(days=20))
    assert _told(session, alerts.MOVE) == []


def test_metals_can_be_watched(session, user):
    rule = _rule(session, user, alerts.LEVEL, "serie:plata", "50", alerts.ABOVE)
    session.add(MarketPoint(series="plata", day=date(2026, 10, 1), value=45))
    session.commit()
    alerts.check(session, user, TODAY)
    session.add(MarketPoint(series="plata", day=date(2026, 11, 1), value=55))
    _rule(session, user, alerts.MOVE, "serie:plata", "20")
    alerts.check(session, user, TODAY)
    assert rule.state["met"] is True
    assert sorted(_told(session)) == [
        "Plata sube hasta tu nivel de 50 USD/oz", "Plata sube un 22,2 %"]


def test_catalog_prices_are_only_for_their_owner(session, user, follow, monkeypatch):
    session.add(CompanyPrice(
        company_key="cameco", market="US", price=Decimal(60), day=TODAY, currency="USD",
        source="Finnhub",
    ))
    session.commit()
    monkeypatch.setattr(prices, "allowed", lambda u: False)
    assert alerts.World(session, user, TODAY).quotes == []
    assert alerts.World(session, user, TODAY).quote("cotiza:cameco:US") is None
    monkeypatch.setattr(prices, "allowed", lambda u: True)
    assert [q.name for q in alerts.World(session, user, TODAY).quotes] == ["Cameco"]


def test_insiders(session, user, follow):
    for accession, form, code, shares, price, planned, key in (
        ("compra", "4", "P", 1000, 50, False, "cameco"),
        ("pequena", "4", "P", 10, 50, False, "cameco"),
        ("corregida", "4/A", "P", 1000, 50, False, "cameco"),
        ("sin-precio", "4", "P", 1000, None, False, "cameco"),
        ("venta", "4", "S", 10000, 50, False, "cameco"),
        ("con-plan", "4", "S", 10000, 50, True, "cameco"),
        ("ajena", "4", "P", 1000, 50, False, "hudbay-minerals"),
    ):
        _filing(session, accession, form, key=key)
        _trade(session, accession, code, shares, price, planned)
    _filing(session, "vieja", "4", days=20)
    _trade(session, "vieja")
    session.commit()
    assert alerts.check(session, user, TODAY) == 2
    assert alerts.check(session, user, TODAY) == 0
    assert sorted(_told(session)) == [
        "Cameco: un insider compra acciones por 50.000",
        "Cameco: un insider vende acciones por 500.000"]


def test_news_and_mutes(session, user, follow):
    _filing(session, "n1", title="Cameco Announces Bought Deal Offering")
    session.commit()
    alerts.check(session, user, TODAY)
    first = session.scalars(select(Alert)).one()
    assert alerts.tell(first).tone == "warn" and alerts.tell(first).link == "/noticias/n1"
    rule = session.get(AlertRule, first.rule_id)
    rule.muted = ["cameco"]
    _filing(session, "n2", title="Otra")
    session.commit()
    assert alerts.check(session, user, TODAY) == 0
    rule.muted, rule.snoozed_until = [], TODAY + timedelta(days=7)
    _filing(session, "n3", title="Silenciada")
    session.commit()
    assert alerts.check(session, user, TODAY) == 0
    assert alerts.unread(session, user) == 1
    assert [a.silenced for a in session.scalars(select(Alert).order_by(Alert.id))] == [
        False, True, True]
    # Apagada y encendida: lo publicado entre medias no se avisa.
    rule.enabled = False
    _filing(session, "n4", title="Apagada")
    session.commit()
    alerts.check(session, user, TODAY)
    alerts.restart(rule, TODAY)
    session.commit()
    assert alerts.check(session, user, TODAY) == 0 and len(_told(session)) == 3
    assert alerts.check(session, user, TODAY + timedelta(days=7)) == 0


def test_cash_running_out(session, user, follow):
    account = SecAccounts(
        cik=1, company_key="cameco", checked_on=TODAY, currency="USD", cash=Decimal(4_000_000),
        investments=Decimal(1_000_000), cash_on=TODAY - timedelta(days=60),
        pace=Decimal(-10_000_000), invested=True, accession="0000000000-26-000001",
    )
    session.add(account)
    session.commit()
    alerts.check(session, user, TODAY)
    alerts.check(session, user, TODAY)
    assert _told(session) == ["Cameco: caja para unos 6 meses"]
    account.cash_on = TODAY - timedelta(days=300)  # cuentas viejas
    session.commit()
    alerts.check(session, user, TODAY)
    account.cash_on, account.pace = TODAY - timedelta(days=1), Decimal(5)  # genera caja
    session.commit()
    alerts.check(session, user, TODAY)
    assert len(_told(session)) == 1


def test_concentration(session, user, held):
    session.scalars(select(AlertRule)).all()
    held.metal = "Oro"
    _rule(session, user, alerts.WEIGHT, "metal:Oro", "10")
    alerts.check(session, user, TODAY)
    alerts.check(session, user, TODAY + timedelta(days=1))
    # 1.500 CAD de 5.922 en total no llegan al 20 %; 2.200 USD, sí.
    told = _told(session, alerts.WEIGHT)
    assert len(told) == 2
    assert told[0].startswith("Tus valores de Oro pesan un")
    assert told[1].startswith("COBRE FICTICIO")


def test_funds_are_not_a_company(session, user, held):
    def names():
        weights = alerts._weights(alerts.World(session, user, TODAY), "")
        return [name for name, _, _ in weights.values()]

    assert held.name in names()
    # Interactive Brokers declara los fondos cotizados como acciones.
    held.name = "FICTICIO GOLD MINERS ETF"
    session.commit()
    assert names() and held.name not in names()
    held.name, held.metal = "FICTICIO SIN PISTAS", companies.FUND
    session.commit()
    assert held.name not in names()


def test_a_failure_does_not_stop_the_rest(session, user, held, monkeypatch, caplog):
    def broken(*args):
        raise ValueError("importe secreto 12345")

    monkeypatch.setitem(alerts.CHECKS, alerts.NEWS, broken)
    assert alerts.check_all() is True
    assert _told(session, alerts.WEIGHT)  # las demás reglas se revisan
    monkeypatch.setattr(alerts, "check", broken)
    assert alerts.check_all() is True
    assert caplog.text.count("ValueError") == 2 and "12345" not in caplog.text
    monkeypatch.undo()
    lock = alerts.refresh.acquire(alerts.LOCK)
    assert alerts.check_all() is False
    alerts.refresh.release(lock, alerts.LOCK)


def test_it_keeps_checking_after_an_error(session, user, held, monkeypatch):
    done, tries, asked = threading.Event(), [], []

    def check_all():
        tries.append(1)
        if len(tries) == 1:
            raise OSError
        done.set()

    monkeypatch.setattr(alerts, "EVERY", 0.01)
    monkeypatch.setattr(prices, "keep_fresh", lambda session: asked.append(1))
    monkeypatch.setattr(alerts, "check_all", check_all)
    stop = alerts.start()
    assert done.wait(5) and asked
    stop.set()


def test_sec_is_asked_again_after_some_hours(session, monkeypatch):
    calls = []
    monkeypatch.setattr(sec, "start", lambda: calls.append(1) or True)
    now = datetime.now(UTC)
    monkeypatch.setattr(sec, "contact", lambda: None)
    assert not alerts.refresh_sec(now)
    monkeypatch.setattr(sec, "contact", lambda: "a@example.com")
    assert not alerts.refresh_sec(now)  # la primera descarga es del arranque
    session.add(SecRun(new=0))
    session.commit()
    assert not alerts.refresh_sec(now) and not calls
    assert alerts.refresh_sec(now + timedelta(hours=7)) and calls == [1]


def test_screen(client, session, monkeypatch):  # noqa: F811
    _login(client)
    page = client.get("/alertas").text
    assert "Todavía no hay avisos" in page and "No se envía ningún correo" in page
    assert client.get("/alertas/nuevas").json() == {"count": 0, "last": None}
    client.post("/importar/flex", files={"archivo": ("i.xml", FLEX)})
    inst = session.scalars(select(Instrument).where(Instrument.symbol == "ORO.F")).one()
    _close(session, inst, date.today(), "2.5")
    target = f"valor:{inst.id}"
    assert f'value="{target}" selected' in client.get(f"/alertas?para={target}").text
    form = {"tipo": "nivel", "para": target, "valor": "3", "lado": "above"}
    assert "Regla guardada." in client.post("/alertas", data=form).text
    assert "ya está superado" in client.post("/alertas", data=form | {"valor": "2"}).text
    assert "ambiguo" in client.post("/alertas", data=form | {"valor": "1.500"}).text
    for bad in ({"lado": "x"}, {"tipo": "nota"}, {"para": "valor:999"}, {"para": "x"},
                {"tipo": "peso", "para": "metal:X"}, {"para": "valor:99999999999999999999"}):
        assert client.post("/alertas", data=form | bad).status_code == 400, bad
    move = form | {"tipo": "salto", "valor": "0"}
    assert "mayor que cero" in client.post("/alertas", data=move).text
    _close(session, inst, date.today(), "3.2")
    alerts.check_all()
    news = client.get("/alertas/nuevas").json()
    assert news["count"] >= 1
    assert "sube hasta tu nivel de 3 CAD" in client.get("/alertas?tipo=nivel").text
    assert "Alertas nuevas" in client.get("/").text
    client.post("/alertas/leidas", data={"hasta": news["last"]["id"]})
    assert client.get("/alertas/nuevas").json()["count"] == 0
    assert "Alertas nuevas" not in client.get("/").text


def test_rules_can_be_changed(client, session):  # noqa: F811
    _login(client)
    client.get("/alertas")
    client.get("/alertas")
    saved = session.scalars(select(AlertRule).order_by(AlertRule.id)).all()
    assert len(saved) == len(alerts.STANDARD)
    url = f"/alertas/reglas/{saved[0].id}"
    assert "Límite cambiado" in client.post(url, data={"valor": "7,5"}).text
    assert client.post(f"{url}/borrar").status_code == 400
    for action, text in (("apagar", "Apagada."), ("encender", "encendida"),
                         ("7", "Silenciada hasta"), ("sonar", "vuelve a avisar")):
        assert text in client.post(f"{url}/estado", data={"accion": action}).text
    assert client.post(f"{url}/estado", data={"accion": "x"}).status_code == 400
    session.expire_all()
    assert saved[0].threshold == Decimal("7.5") and saved[0].enabled
    alert = Alert(
        user_id=saved[0].user_id, rule_id=saved[4].id, kind="nota", mark="x", subject="cameco",
        facts={"name": "Cameco", "title": "<b>", "topic": "", "link": "/noticias/x"}, day=TODAY,
    )
    session.add(alert)
    session.commit()
    assert "Nota de Cameco: &lt;b&gt;" in client.get("/alertas").text
    assert "No avisa de cameco" in client.post(f"/alertas/{alert.id}/silenciar").text
    page = client.post(f"/alertas/reglas/{saved[4].id}/oir", data={"clave": "cameco"}).text
    assert "No avisa de" not in page


LEVEL_FACTS = {"name": "Oro", "where": "", "unit": "USD/oz", "price": "4100.5", "decimals": 1}


@pytest.mark.parametrize("kind, facts, title, detail", [
    ("nivel", LEVEL_FACTS | {"level": "4000", "side": "above"},
     "Gold rises to your level of 4,000 USD/oz", "Last price: 4,100.5 USD/oz."),
    ("salto", {"name": "Cameco", "where": "CCO · Canadá", "unit": "CAD", "price": "50.25",
               "decimals": 3, "change": "-0.125", "before": "2026-12-03"},
     "Cameco falls 12.5%",
     "CCO · Canada. Last price: 50.250 CAD. Compared with the close on 3 Dec 2026."),
    ("insider", {"name": "Cameco", "side": "sell", "person": "Ana F.", "role": "CEO",
                 "value": "1260000", "shares": "2000", "traded": "2026-12-03", "link": ""},
     "Cameco: an insider sells shares worth 1.3 million",
     "Ana F. (CEO): 2,000 shares, last trade on 3 Dec 2026. The amount is usually in US dollars. "
     "People sell for many reasons."),
    ("nota", {"name": "Cameco", "title": "Oro. Results", "topic": "hito", "link": ""},
     "Release from Cameco: Oro. Results",
     "It seems to announce progress on the project. Classified by its headline only."),
    ("caja", {"name": "Cameco", "months": 5, "unit": "USD", "cash": "4000000",
              "pace": "-9500000", "invested": True, "link": ""},
     "Cameco: cash for about 5 months",
     "On 24 Dec 2026 it had 4 million USD. It was spending 9.5 million a year, including "
     "investment in mines. Loans and later share issues are not visible here."),
    ("peso", {"name": "Oro", "weight": "0.255", "limit": "20", "group": "metal", "shared": True,
              "unpriced": 2},
     "Your Gold holdings are 25.5% of your portfolio",
     "Your limit is 20%. Those that combine it with others are counted in full. Some securities "
     "have no price (2), so the real weight is lower."),
])
def test_in_english(kind, facts, title, detail):
    i18n.use("en")
    try:
        told = alerts.tell(Alert(kind=kind, facts=facts, day=TODAY))
        assert (i18n.tr(told.title), i18n.tr(told.detail)) == (title, detail)
    finally:
        i18n.use("es")


def test_a_saved_search_tells_who_enters(session, user):
    screen = Screen(user_id=user.id, name="Mis uranios", query="metal=Uranio", seen=[])
    session.add(screen)
    session.commit()
    alerts.check(session, user, TODAY)
    # Lo que ya cumplía al guardarla no es una novedad.
    assert not _told(session, alerts.SEARCH)
    rule = session.scalars(select(AlertRule).where(AlertRule.kind == alerts.SEARCH)).one()

    def forget(*keys):
        was = rule.state[str(screen.id)]
        rule.state = {str(screen.id): was | {"in": [k for k in was["in"] if k not in keys]}}
        session.commit()

    forget("cameco")
    alerts.check(session, user, TODAY)
    assert _told(session, alerts.SEARCH) == ["Cameco entra en tu búsqueda «Mis uranios»"]
    # Si sale y vuelve a entrar el mismo día no se repite; otro día, sí.
    forget("cameco")
    alerts.check(session, user, TODAY)
    assert len(_told(session, alerts.SEARCH)) == 1
    forget("cameco")
    alerts.check(session, user, TODAY + timedelta(days=1))
    assert len(_told(session, alerts.SEARCH)) == 2
    # Con otros filtros se empieza de cero, y al borrarla se olvida.
    screen.query = "metal=Cobre"
    session.commit()
    alerts.check(session, user, TODAY + timedelta(days=1))
    assert len(_told(session, alerts.SEARCH)) == 2
    session.delete(screen)
    session.commit()
    alerts.check(session, user, TODAY + timedelta(days=1))
    session.expire_all()
    assert rule.state == {}
