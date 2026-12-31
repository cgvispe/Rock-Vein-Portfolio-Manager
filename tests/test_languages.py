"""La aplicación en inglés, de principio a fin, con datos ficticios."""

import json
import re
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select

from cartera import companies, funds, i18n, ideas, manual, prices, technical, web
from cartera.models import (
    Account,
    CompanyPrice,
    Entry,
    IdeaSearch,
    Instrument,
    User,
    Watch,
    Watchlist,
)

from .conftest import FLEX, TODAY
from .test_agents import _create, connected, provider, wait  # noqa: F401
from .test_ideas import world  # noqa: F401
from .test_web import _login, client  # noqa: F401

SPANISH = re.compile(
    r"\b(?:el|los|las|una|del|con|que|por|para|sin|tus?|desde|hasta|según|ya|se)\b|[áéíóúñ¿¡«»]",
    re.I,
)
# Nombres propios y términos fiscales que se dejan en español a propósito.
KEPT = ("Español", "Álava", "base del ahorro", "«nadie»", "«copper»",
        # Compañías inventadas de la presentación.
        "Peñalba Gold", "Plata Umbría", "Tierras del Alba")


@pytest.fixture(autouse=True)
def back_to_spanish():
    yield
    i18n.use("es")


def _english(client):  # noqa: F811
    _login(client)
    return client.post("/ajustes", data={"idioma": "en", "analisis": ""})


def _left(page: str) -> list[str]:
    """Trozos de una página que siguen en español."""
    page = re.sub(r"<(script|style|textarea)\b.*?</\1>", " ", page, flags=re.S)
    spoken = re.findall(r'(?:title|aria-label|placeholder)="([^"]*)"', page)
    texts = [x.strip() for x in re.sub(r"<[^>]+>", "\n", page).split("\n")] + spoken
    terms = i18n.catalog("en").terms
    names = {terms.get(p.name, p.name) for c in companies.catalog().values() for p in c.projects}
    names |= {c.name for c in companies.catalog().values()}  # «Los Andes Copper» se llama así
    for word in (*KEPT, *sorted(names, key=len, reverse=True)):
        texts = [x.replace(word, "") for x in texts]
    return [x for x in texts if SPANISH.search(x)]


def test_the_setting_changes_every_screen(client, session):  # noqa: F811
    assert "Settings saved." in _english(client).text
    user = session.scalars(select(User)).one()
    assert (user.interface, user.language, user.writing) == ("en", None, "en")
    assert 'lang="en"' in client.get("/").text
    # La pantalla de entrada se queda en el idioma con el que se salió.
    assert "Password" in client.post("/salir").text
    assert "Wrong email or password." in _login(client, password="mala").text
    _login(client)
    assert "Portfolio" in client.get("/").text
    page = client.post("/ajustes", data={"idioma": "es", "analisis": "en"}).text
    assert "Ajustes guardados." in page and 'lang="es"' in page
    session.refresh(user)
    assert user.writing == "en"


def test_the_browser_chooses_before_signing_in(client):  # noqa: F811
    assert "Contraseña" in client.get("/entrar").text
    for header, word in (("en-GB,en;q=0.9,es;q=0.8", "Password"), ("fr,de", "Contraseña"),
                         ("fr,es-ES;q=0.8,en;q=0.5", "Contraseña")):
        assert word in client.get("/entrar", headers={"accept-language": header}).text
    assert not _left(client.get("/bienvenida", headers={"accept-language": "en"}).text)


def test_no_spanish_is_left(client, session):  # noqa: F811
    _english(client)
    page = client.post("/importar/flex", files={"archivo": ("i.xml", FLEX)})
    assert "9 new entries" in page.text and not _left(page.text)
    client.post("/cuentas", data={"nombre": "Bank"})
    account = session.scalars(select(Account).where(Account.kind == "manual")).one()
    for kind, amounts in (("compra", {"cantidad": "10", "precio": "2.5"}),
                          ("venta", {"cantidad": "4", "precio": "2"}),
                          ("dividendo", {"importe": "3"})):
        client.post("/operaciones", data={
            "cuenta": account.id, "fecha": "2026-02-01", "tipo": kind, "simbolo": "ABC",
            "divisa": "EUR", **amounts,
        })
    client.post("/seguimiento", data={"clave": "hudbay-minerals"})
    client.post("/seguimiento", data={"nombre": "Other", "simbolo": "OTH", "mercado": "GB"})
    client.post("/seguimiento/carteras", data={"nombre": "Second"})
    both = session.scalars(select(Watchlist.id).order_by(Watchlist.id)).all()
    holding = session.scalars(select(Instrument)).first()
    watched = session.scalars(select(Watch)).all()
    paths = [
        "/", "/operaciones", "/importar", "/cuadre", "/valores", "/fiscalidad", "/analisis",
        "/mercado", "/sesion", "/seguimiento", "/seguimiento?buscar=copper",
        "/ideas", "/ajustes",
        f"/compania/{holding.id}", f"/valores/{holding.id}/proyecto",
        *(f"/seguimiento/{w.id}" for w in watched),
        *(f"/seguimiento?cartera={x}&buscar=copper" for x in both),
        *(f"/fiscalidad?ejercicio={y}" for y in (2024, 2025)),
        "/operaciones?desde=ayer", "/analisis?buscar=nadie",
        "/screener", "/screener?metal=Cobre&pais=Chile&fase=Construcción",
        "/ficha/hudbay-minerals", "/ficha/cameco", "/buscar?q=copper", "/buscar?q=nadie",
        "/alertas",
    ]
    left = {p: x for p in paths if (x := _left(client.get(p).text))}
    assert not left


def test_an_analysis_around_its_own_text(
    client, session, provider, connected, wait  # noqa: F811
):
    _english(client)
    assert not _left(client.get("/analisis?clave=cameco").text)
    a, _ = _create(client, session)
    assert a.language == "en"
    assert not [x for x in _left(client.get(f"/analisis/{a.id}").text) if "Estudio" not in x]
    # El ejemplo está escrito en español, pero su portada se enseña traducida.
    page = client.get("/analisis/ejemplo").text
    assert "Does it make money?" in page and "¿Genera dinero?" not in page
    curve = client.get("/analisis/ejemplo/curva?metal=4&impuesto=27").text
    assert "On these assumptions it is worth" in curve


def test_forms_send_the_same_values(client, session):  # noqa: F811
    _english(client)
    client.post("/importar/flex", files={"archivo": ("i.xml", FLEX)})
    pages = "".join(client.get(p).text for p in ("/valores", "/ideas", "/seguimiento"))
    options = re.findall(r"<option([^>]*)>([^<]*)</option>", pages)
    assert options and all("value=" in tag for tag, _ in options)
    assert ('value="Oro"', "Gold") in {(tag.split(" ")[1], text) for tag, text in options}
    for path in (web.HERE / "templates").glob("*.html"):
        for tag in re.findall(r"<option(.*?)</option>", path.read_text(encoding="utf-8")):
            assert "value=" in tag, (path.name, tag)


@pytest.mark.parametrize("language, raw, expected", [
    ("es", "1.234", None), ("es", "1,234", "1.234"), ("es", "1.234,5", "1234.5"),
    ("en", "1,234", None), ("en", "1.234", "1.234"), ("en", "1,234.5", "1234.5"),
    ("en", "1,234,567", "1234567"), ("es", "1.234.567", "1234567"), ("en", "0.05", "0.05"),
    ("en", "0,05", "0.05"),
])
def test_ambiguous_numbers_follow_the_screen(language, raw, expected):
    i18n.use(language)
    if expected is None:
        with pytest.raises(manual.ManualError) as error:
            manual.number(raw, "Precio")
        if language == "en":
            assert i18n.tr(str(error.value)) == (
                "Price: “1,234” is ambiguous. "
                "Enter 1234 if you mean thousands or 1.234 if you mean decimals."
            )
    else:
        assert manual.number(raw, "Precio") == Decimal(expected)


def test_a_number_shown_can_be_typed_back():
    for language in i18n.LANGUAGES:
        i18n.use(language)
        for value in ("1.234", "1234.5", "0.07", "1000"):
            assert manual.number(web.plain(Decimal(value)), "x") == Decimal(value)


def test_a_file_is_read_the_same_in_both(client, session):  # noqa: F811
    """El archivo no cambia con la pantalla: 1,234 son decimales en los dos idiomas."""
    _english(client)
    client.post("/cuentas", data={"nombre": "Bank"})
    account = session.scalars(select(Account)).one()
    head = "fecha;tipo;simbolo;divisa;cantidad;precio\n"
    for row, saved in (("2026-02-01;compra;ABC;EUR;10;1,234", True),
                       ("2026-02-01;compra;ABC;EUR;10;1.234", False)):
        client.post("/importar/csv", data={"cuenta": account.id},
                    files={"archivo": ("x.csv", (head + row).encode())})
        assert (session.scalars(select(Entry.price)).all() == [Decimal("1.234")]) is saved
        session.query(Entry).delete()
        session.commit()


def test_what_is_saved_stays_in_spanish(client, session, user, world):  # noqa: F811
    found = ideas.search(session, user, TODAY)
    saved = json.dumps([found.ideas, found.apart], ensure_ascii=False)
    _english(client)
    page = client.get(f"/ideas/{found.id}").text
    assert "under construction: the big spending is under way" in page and not _left(page)
    client.post("/ideas", data={})
    assert len(session.scalars(select(IdeaSearch)).all()) == 2
    again = session.scalars(select(IdeaSearch).order_by(IdeaSearch.id.desc())).first()
    assert "construcción" in str(again.ideas) and "construction" not in str(again.ideas)
    session.refresh(found)
    assert json.dumps([found.ideas, found.apart], ensure_ascii=False) == saved


@pytest.mark.parametrize("source, target", [
    ("Oro, Cobre", "Gold, Copper"),
    ("Banco Mundial, dato mensual, 11/2026", "World Bank, monthly figure, 11/2026"),
    ("SEC de EE. UU., 01/12/2026. Clasificada solo por el titular",
     "US SEC, 1 Dec 2026. Classified by the headline only"),
    ("Tenía 1.234 millones de USD en caja el 30/09/2026, más 5,5 en inversiones a corto plazo. "
     "Gastaba unos 12 millones al año, sin contar la inversión: le daba para unos 9 meses. "
     "Es un dato antiguo y no puntúa.",
     "It had 1,234 million USD in cash on 30 Sep 2026, plus 5.5 in short-term investments. "
     "It was spending about 12 million a year, not counting investment: "
     "it had enough for about 9 months. This is an old figure and scores nothing."),
    ("Cotiza a 2,50 USD. Con las acciones de sus últimas cuentas vale unos 300 millones de USD, "
     "y su caja es el 40 %.",
     "It trades at 2.50 USD. With the shares in its latest accounts it is worth about "
     "300 million USD, and its cash is 40% of that."),
    ("Solo tiene el 49,5 % de Cobriza: no lo controla.",
     "It owns only 49.5% of Cobriza: it does not control it."),
    ("Su metal principal es cobre y el precio está en tendencia alcista.",
     "Its main metal is copper and the price is in an uptrend."),
    ("Tiene Río (Alto y Bajo) (Canadá) en desarrollo, el paso anterior a producir.",
     "It has Río (Alto y Bajo) (Canada) in development, the step before production."),
    # Lo que escribe la persona o la IA se queda como está.
    ("Una frase cualquiera, con Oro y 1,5 millones", None), ("Mi cuenta: 3", None), ("", None),
])
def test_messages(source, target):
    i18n.use("en")
    assert i18n.tr(source) == (source if target is None else target)
    i18n.use("es")
    assert i18n.tr(source) == source


def test_dates_and_numbers():
    f = web.templates.env.filters
    assert (f["num"](Decimal("1234.5")), f["day"](TODAY), f["pct"](Decimal("-0.123"))) == (
        "1.234,50", "24/12/2026", "−12,3 %")
    i18n.use("en")
    assert (f["num"](Decimal("1234.5")), f["day"](TODAY), f["pct"](Decimal("-0.123"))) == (
        "1,234.50", "24 Dec 2026", "−12.3%")


def test_the_tax_report_is_always_spanish(client, session):  # noqa: F811
    _english(client)
    client.post("/importar/flex", files={"archivo": ("i.xml", FLEX)})
    page = client.get("/fiscalidad/informe?ejercicio=2026").text
    assert "Informe fiscal de 2026" in page and 'lang="es"' in page
    assert not re.search(r"\d,\d{3}\.\d|\d (?:Jan|Feb|Dec) \d{4}", page)


def test_every_period_has_a_name():
    i18n.use("en")
    for unit in (technical.DAILY, technical.MONTHLY):
        for n in (unit.short, unit.long):
            assert i18n.tr(f"{n} {unit.unit}") != f"{n} {unit.unit}"


def test_live_prices_follow_the_screen(client, session, user, monkeypatch):  # noqa: F811
    """También las partes que se piden solas."""
    monkeypatch.setenv("FINNHUB_KEY", "ficticia")
    monkeypatch.setenv("FINNHUB_USER_EMAIL", user.email)
    monkeypatch.setattr(prices, "keep_fresh", lambda s: None)
    _english(client)
    now = datetime.now(UTC)
    for key, change in (("hudbay", 3), ("cameco", -2), *((k, 1) for k in funds.FUNDS)):
        session.add(CompanyPrice(
            company_key=key, market="US", price=Decimal(1000) + change, previous=Decimal(1000),
            day=now.astimezone(prices.NEW_YORK).date(), currency="USD", source="Finnhub",
            at=now - timedelta(minutes=2), asked_at=now,
        ))
    session.add(Watch(user_id=user.id, company_key="hudbay", market="", symbol="", name="Hudbay"))
    session.commit()
    quote = client.get("/cotizaciones").json()["hudbay"]
    shown = [quote[x] for x in ("precio", "cambio", "hora")]
    assert shown == ["1,003.00 USD", "+0.3%", "2 min ago"]
    piece = client.get("/mercado/directo").text
    assert "Holds bullion" in piece and "Gold funds" not in piece
    assert not _left(piece) and not _left(client.get("/mercado").text)
    i18n.use("en")
    end = datetime(2027, 1, 5, 17, tzinfo=UTC)
    assert web.ago(end - timedelta(hours=2), end) == "today at 16:00"
    assert web.ago(end - timedelta(days=1), end) == "on 4 Jan 2027 at 18:00"


def test_stages_reach_the_browser():
    """El panel las traduce en la página, que solo recibe los términos."""
    i18n.use("en")
    assert set(companies.STAGES) <= set(i18n.script())


def test_reason_that_quotes_a_headline():
    i18n.use("en")
    for text in ideas.NEWS_TEXT.values():
        done = i18n.tr(f"{text}: «Invented Corp. Announces: More Gold».")
        assert done.startswith("A recent press release seems to announce")
        assert done.endswith(": “Invented Corp. Announces: More Gold”.")
