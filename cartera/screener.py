"""Screener: el catálogo entero en una tabla, con filtros que se combinan.

Usa solo lo ya guardado: catálogo, cuentas de la SEC, cotizaciones, mercado y análisis propios. No
se conecta a nada. Un dato que falta sale vacío y nunca se estima. Una compañía sin el dato de un
filtro no se da por buena ni por mala: se cuenta aparte.
"""

import re
from collections.abc import Callable, Collection, Iterable, Mapping
from dataclasses import dataclass, field, replace
from datetime import date
from decimal import Decimal
from urllib.parse import parse_qsl, urlencode

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import (
    accounts,
    companies,
    i18n,
    ideas,
    manual,
    market,
    portfolio,
    prices,
    studies,
    symbols,
    watch,
    xlsx,
)
from .models import Analysis, CompanyClose, Instrument, Price, Screen, SecAccounts, SecFiling, User

COIN = "USD"  # todo se compara en la misma divisa
THOUSAND, MILLION = Decimal(1_000), Decimal(1_000_000)
FOREVER = 10_000  # meses: para ordenar a las que generan dinero por encima de las demás
STAGE_ORDER = [*reversed(companies.TRACK), *companies.STAGES]
OWNERSHIP = {
    "cartera": "En cartera", "sigo": "En seguimiento", "mias": "En cartera o en seguimiento",
    "nuevas": "Ni en cartera ni en seguimiento",
}
NEWS = {"hito": "Un avance del proyecto", "dinero": "Una ampliación o deuda convertible",
        "problema": "Un problema"}
TRENDS = {"up": "Alcista", "flat": "Sin dirección", "down": "Bajista"}


@dataclass(frozen=True)
class Quote:
    price: Decimal
    currency: str
    day: date
    source: str
    market: str
    change: Decimal | None = None
    live: bool = False  # de una fuente que se actualiza sola


@dataclass
class Row:
    """Una compañía del catálogo. Los importes en grande van en dólares de EE. UU."""

    profile: companies.Profile
    company: companies.Company
    metal: str
    country: str
    points: int | None  # vacío si no es una minera: las reglas de «Ideas» son para ellas
    reasons: list[ideas.Reason]
    trend: str | None = None  # del precio de su metal principal
    held: bool = False
    followed: int | None = None  # el id en la lista de seguimiento
    link: str = ""
    quote: Quote | None = None
    price: Decimal | None = None
    close: CompanyClose | None = None  # de la vuelta al catálogo, con su fecha
    traded: Decimal | None = None  # dinero negociado al día, de media en tres meses
    size: Decimal | None = None
    accounts: SecAccounts | None = None
    fresh: bool = False  # sus cuentas son recientes
    cash: Decimal | None = None
    backed: Decimal | None = None  # caja frente al valor en bolsa
    months: int | None = None
    earns: bool = False  # su actividad da más dinero del que gasta
    dilution: Decimal | None = None
    covered: bool = False  # publica en la SEC y se ha descargado algo
    buyers: int | None = None
    sellers: int | None = None
    news: SecFiling | None = None
    kinds: set[str] = field(default_factory=set)
    study: Analysis | None = None
    gap: Decimal | None = None  # tu valor base frente al precio
    gap_now: bool = False  # con la cotización de ahora, no con la del día del análisis

    @property
    def key(self) -> str:
        return self.company.key

    @property
    def name(self) -> str:
        return self.company.name

    @property
    def stage(self) -> str:
        """La fase más avanzada que se conoce."""
        return min(self.profile.stages, key=STAGE_ORDER.index)

    @property
    def main(self) -> companies.Project:
        """El proyecto más avanzado y, entre iguales, el de mayor participación."""
        return min(
            self.profile.visible, key=lambda p: (STAGE_ORDER.index(p.stage), -(p.stake or 0))
        )

    @property
    def lasts(self) -> int | None:
        """Meses de dinero, para comparar."""
        return FOREVER if self.earns else self.months


# --- Filas --------------------------------------------------------------------------------------


def _own_quotes(
    session: Session, instruments: Mapping[str, Instrument], today: date
) -> dict[str, Quote]:
    """El último precio de los informes del usuario, para lo que tiene en cartera."""
    last = {
        p.instrument_id: p for p in session.scalars(
            select(Price).where(
                Price.instrument_id.in_([i.id for i in instruments.values()]),
                Price.price_date >= today - prices.FRESH, Price.price_date <= today,
            ).order_by(Price.price_date)
        )
    }
    return {
        key: Quote(p.close, i.currency, p.price_date, "Tu cartera", companies.market(i) or "")
        for key, i in instruments.items() if (p := last.get(i.id))
    }


def _value(row: Row, ctx: ideas.Context) -> None:
    """Precio, tamaño y caja, en dólares de EE. UU."""
    a, q = row.accounts, row.quote
    rate = ctx.rate(q.currency, COIN, ctx.today) if q else None
    if q and rate:
        row.price = q.price * rate
    c = row.close
    if c and c.traded is not None and c.currency:
        change = ctx.rate(c.currency, COIN, ctx.today)
        row.traded = c.traded * change if change else None
    if a:
        row.fresh = bool(a.cash_on and (ctx.today - a.cash_on).days <= ideas.OLD_CASH)
        money, change = accounts.liquid(a), ctx.rate(a.currency, COIN, ctx.today)
        if money is not None and change:
            row.cash = money * change
        row.months = a.months
        row.earns = a.pace is not None and a.pace >= 0
        if not a.invested:
            # Falta lo gastado en minas: el dinero duraría menos de lo que sale aquí.
            row.months, row.earns = None, False
        grown = accounts.growth(a)
        if grown is not None and not accounts.regrouped(grown):
            row.dilution = grown
        if q and a.shares and row.price and prices.one_to_one(row.company, q.market):
            row.size = row.price * a.shares
            if row.cash is not None:
                row.backed = row.cash / row.size
    study = ctx.studies.get(row.key)
    found = studies.summary(study) if study else None
    if study is None or found is None or found.base is None or found.gap is None:
        return
    row.study, row.gap = study, found.gap
    now = q is not None and q.day >= ctx.today - prices.FRESH
    to = ctx.rate(study.currency, q.currency, ctx.today) if q else None
    if q and now and to and prices.one_to_one(row.company, q.market):
        row.gap, row.gap_now = found.base.per_share * to / q.price - 1, True


def build(
    session: Session, user: User, today: date, only: Collection[str] | None = None
) -> list[Row]:
    """Todas las compañías del catálogo con proyectos, o solo unas."""
    ctx = ideas.context(session, user, today)
    edits = companies.edits(session, user)
    held: dict[str, Instrument] = {}
    for r in portfolio.build(session, user, today).rows:
        company = companies.profile(r.instrument, edits).company
        if company:
            held.setdefault(company.key, r.instrument)
    follows = {}
    for f in watch.build(session, user, {i.id for i in held.values()}):
        if f.profile.company:
            follows[f.profile.company.key] = f
    own = _own_quotes(session, held, today)
    out = []
    for key in companies.catalog() if only is None else only:
        profile = companies.known(key, edits)
        idea = ideas.evaluate(profile, ctx)
        if idea is None or profile.company is None:
            continue
        miner = companies.is_miner(key)
        row = Row(
            profile, profile.company, idea.metal, idea.country,
            idea.points if miner else None, idea.reasons if miner else [],
            held=key in held, accounts=ctx.accounts.get(key),
            covered=ctx.since is not None and key in ctx.covered,
        )
        wind = ctx.market.get(ideas.METAL_SERIES.get(idea.metal, ""))
        row.trend = wind.reading.trend if wind else None
        follow = follows.get(key)
        row.followed = follow.watch.id if follow else None
        row.link = (
            f"/compania/{held[key].id}" if key in held
            else follow.link if follow else f"/ficha/{key}"
        )
        if p := ctx.prices.get(key):
            row.quote = Quote(
                p.price, p.currency, p.day, p.source, p.market, p.change, True
            )
        row.close = c = ctx.closes.get(key)
        if c and c.price is not None and c.day and c.currency and (
            row.quote is None or c.day > row.quote.day
        ):
            row.quote = Quote(
                c.price, c.currency, c.day, "EODHD", symbols.EXCHANGES[c.code].market
            )
        if key in own and (row.quote is None or own[key].day > row.quote.day):
            row.quote = own[key]
        _value(row, ctx)
        if row.covered:
            trades = [t for t, _ in ctx.trades.get(key, [])]
            row.buyers = len({t.person for t in trades if t.code == "P" and not t.planned})
            row.sellers = len({t.person for t in trades if t.code == "S"})
            news = ctx.news.get(key, [])
            kinds = [(ideas.headline(n.title)[0], n) for n in news]
            row.kinds = {k for k, _ in kinds if k}
            row.news = next((n for k, n in kinds if k), news[0] if news else None)
        out.append(row)
    return out


# --- Filtros ------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Range:
    label: str
    unit: str
    get: Callable[[Row], Decimal | int | None]
    scale: Decimal = Decimal(1)  # lo que se escribe, por esto, es lo que se compara
    dated: bool = False  # sale de las cuentas: si son viejas, no cuenta


HUNDREDTH = Decimal("0.01")
RANGES = {
    "valor": Range("Valor en bolsa", "millones de USD", lambda r: r.size, MILLION),
    "precio": Range("Precio", "USD", lambda r: r.price),
    "dia": Range("Variación del día", "%", lambda r: r.quote.change if r.quote else None,
                 HUNDREDTH),
    "liquidez": Range("Se negocia al día", "miles de USD", lambda r: r.traded, THOUSAND),
    "caja": Range("Caja", "millones de USD", lambda r: r.cash, MILLION, True),
    "respaldo": Range("Caja sobre valor en bolsa", "%", lambda r: r.backed, HUNDREDTH, True),
    "meses": Range("Meses de dinero", "meses", lambda r: r.lasts, dated=True),
    "dilucion": Range("Acciones nuevas en un año", "%", lambda r: r.dilution, HUNDREDTH, True),
    "margen": Range("Tu valoración frente al precio", "%", lambda r: r.gap, HUNDREDTH),
    "puntos": Range("Puntos de «Ideas»", "puntos", lambda r: r.points),
}
CHOICES = {"metal", "pais", "fase", "mercado"}
VIEWS = {
    "resumen": "Resumen", "dinero": "Dinero y tamaño", "senales": "Señales",
    "proyectos": "Proyectos",
}


@dataclass(frozen=True)
class Criteria:
    """Lo que se pide. Cabe entero en la dirección, así que se puede guardar y repetir."""

    text: str = ""
    metals: tuple[str, ...] = ()
    main_only: bool = False  # el metal, como principal del proyecto
    countries: tuple[str, ...] = ()
    stages: tuple[str, ...] = ()
    markets: tuple[str, ...] = ()
    ownership: str = ""
    trend: str = ""
    news: str = ""
    buyers: int = 0
    old: bool = False  # admite cuentas antiguas
    limits: tuple[tuple[str, str, Decimal], ...] = ()  # filtro, «min» o «max», número

    def query(self) -> list[tuple[str, str]]:
        out = [("q", self.text)] if self.text else []
        for name, values in (("metal", self.metals), ("pais", self.countries),
                             ("fase", self.stages), ("mercado", self.markets)):
            out += [(name, v) for v in values]
        out += [(k, "1") for k, v in (("principal", self.main_only), ("antiguas", self.old)) if v]
        out += [(k, v) for k, v in (
            ("mias", self.ownership), ("tendencia", self.trend), ("nota", self.news),
        ) if v]
        if self.buyers:
            out.append(("compras", str(self.buyers)))
        return out + [(f"{k}_{side}", _plain(v)) for k, side, v in self.limits]

    def limit(self, key: str, side: str) -> str:
        """Lo escrito en ese filtro, para volver a enseñarlo."""
        found = (v for k, s, v in self.limits if (k, s) == (key, side))
        return next((i18n.decimals(_plain(v)) for v in found), "")

    @property
    def chips(self) -> list[tuple[str, str]]:
        """Cada filtro puesto, con la dirección que lo quita."""
        out: list[tuple[str, Criteria]] = []
        if self.text:
            out.append((f"«{self.text}»", replace(self, text="")))
        out += [(f"{m} como principal" if self.main_only else m, replace(
            self, metals=_without(self.metals, m))) for m in self.metals]
        out += [(f"Proyecto en {c}", replace(self, countries=_without(self.countries, c)))
                for c in self.countries]
        out += [(s, replace(self, stages=_without(self.stages, s))) for s in self.stages]
        out += [(f"Cotiza en {watch.MARKETS[m]}", replace(self, markets=_without(self.markets, m)))
                for m in self.markets]
        if self.ownership:
            out.append((OWNERSHIP[self.ownership], replace(self, ownership="")))
        if self.trend:
            way = TRENDS[self.trend].lower()
            out.append((f"Precio de su metal: {way}", replace(self, trend="")))
        if self.news:
            out.append((f"Nota de prensa: {NEWS[self.news].lower()}", replace(self, news="")))
        if self.buyers:
            who = "Compra algún insider" if self.buyers == 1 else f"Compran {self.buyers} insiders"
            out.append((who, replace(self, buyers=0)))
        for item in self.limits:
            r = RANGES[item[0]]
            value = _plain(item[2])
            out.append((
                f"{r.label}, a partir de {value} {r.unit}" if item[1] == "min"
                else f"{r.label}, como mucho {value} {r.unit}",
                replace(self, limits=tuple(x for x in self.limits if x != item)),
            ))
        return [(label, urlencode(c.query())) for label, c in out]


def _plain(value: Decimal) -> str:
    text = f"{value:f}"
    return (text.rstrip("0").rstrip(".") if "." in text else text).replace(".", ",")


def _without(values: tuple[str, ...], value: str) -> tuple[str, ...]:
    return tuple(v for v in values if v != value)


def read(pairs: Iterable[tuple[str, str]]) -> tuple[Criteria, list[str]]:
    """Los filtros de una dirección y lo que no se ha entendido. Lo desconocido no filtra."""
    many: dict[str, list[str]] = {}
    for k, v in pairs:
        if v.strip():
            many.setdefault(k, []).append(v.strip()[:80])

    def chosen(name: str, allowed: Iterable[str]) -> tuple[str, ...]:
        wanted = many.get(name, [])
        return tuple(x for x in allowed if x in wanted)

    def one(name: str, allowed: Mapping[str, str]) -> str:
        return next((v for v in many.get(name, []) if v in allowed), "")

    wrong, limits = [], []
    for key, r in RANGES.items():
        for side in ("min", "max"):
            for text in many.get(f"{key}_{side}", [])[:1]:
                thousands = r"\." if i18n.language() == i18n.SOURCE else ","
                grouped = re.fullmatch(rf"[1-9]\d{{0,2}}{thousands}\d{{3}}", text)
                if grouped and r.scale >= THOUSAND:
                    text = text[:-4] + text[-3:]  # «1.500» millones solo puede ser mil quinientos
                try:
                    value = manual.number(text, r.label)
                except manual.ManualError as exc:
                    wrong.append(str(exc))
                    continue
                # Con tres decimales, la dirección no se leería igual en los dos idiomas.
                limits.append((key, side, round(value, 2) if abs(value) >= 1 else value))
    buyers = one("compras", {"1": "", "2": ""})
    return Criteria(
        text=many.get("q", [""])[0], metals=chosen("metal", METALS),
        main_only="principal" in many, countries=chosen("pais", countries()),
        stages=chosen("fase", companies.STAGES), markets=chosen("mercado", watch.MARKETS),
        ownership=one("mias", OWNERSHIP), trend=one("tendencia", TRENDS), news=one("nota", NEWS),
        buyers=int(buyers or 0), old="antiguas" in many, limits=tuple(limits),
    ), wrong


METALS = [*companies.METALS, *companies.FUELS]


def countries() -> list[str]:
    """Países con algún proyecto en el catálogo."""
    found = {p.country for c in companies.catalog().values() for p in c.projects}
    return sorted(found, key=companies.plain)


def _text(row: Row, text: str) -> bool:
    if text.lower() in {s.lower() for _, s in row.company.listings}:
        return True
    have = companies.words(" ".join([
        row.name, *(s for _, s in row.company.listings), *row.profile.metals,
        *row.profile.countries, *(p.name for p in row.profile.visible),
    ]))
    wanted = companies.words(text)
    return bool(wanted) and all(any(h.startswith(w) for h in have) for w in wanted)


def _project(row: Row, c: Criteria) -> bool | None:
    """Algún proyecto cumple a la vez metal, país y fase."""
    unknown = False
    for p in row.profile.visible:
        if c.metals and not set(p.metals[:1] if c.main_only else p.metals) & set(c.metals):
            continue
        if c.countries and p.country not in c.countries:
            continue
        if not c.stages or p.stage in c.stages:
            return True
        unknown = unknown or p.stage == "Sin dato"
    return None if unknown else False


def _limit(row: Row, c: Criteria, key: str, side: str, wanted: Decimal) -> bool | None:
    r = RANGES[key]
    value = r.get(row)
    if value is None or (r.dated and not row.fresh and not c.old):
        return None
    return value >= wanted * r.scale if side == "min" else value <= wanted * r.scale


def check(row: Row, c: Criteria) -> bool | None:
    """Si cumple todo. None: no incumple nada, pero falta algún dato para saberlo."""
    owned, followed = row.held, row.followed is not None
    tests: list[bool | None] = [
        not c.text or _text(row, c.text), _project(row, c),
        not c.markets or any(m in c.markets for m, _ in row.company.listings),
        {"": True, "cartera": owned, "sigo": followed, "mias": owned or followed,
         "nuevas": not owned and not followed}[c.ownership],
    ]
    if c.trend:
        tests.append(None if row.trend is None else row.trend == c.trend)
    if c.news:
        tests.append(c.news in row.kinds if row.covered else None)
    if c.buyers:
        tests.append(None if row.buyers is None else row.buyers >= c.buyers)
    tests += [_limit(row, c, *x) for x in c.limits]
    if False in tests:
        return False
    return None if None in tests else True


@dataclass
class Result:
    rows: list[Row]
    unknown: list[Row]  # no incumplen nada, pero les falta algún dato pedido
    everything: list[Row]


def apply(rows: list[Row], c: Criteria) -> Result:
    found = [(check(r, c), r) for r in rows]
    return Result(
        [r for ok, r in found if ok], [r for ok, r in found if ok is None], rows
    )


def matches(session: Session, user: User, c: Criteria, today: date) -> list[Row]:
    """Las que cumplen, para quien solo necesite la lista."""
    return apply(build(session, user, today), c).rows


# --- Orden --------------------------------------------------------------------------------------

_WAYS = {market.ta.UP: 2, market.ta.FLAT: 1, market.ta.DOWN: 0}
# Columna: qué se compara y si lo normal es ver primero lo más grande.
SORTS: dict[str, tuple[Callable[[Row], object], bool]] = {
    "nombre": (lambda r: r.name.lower(), False),
    "metal": (lambda r: r.metal, False),
    "pais": (lambda r: companies.plain(r.country), False),
    "fase": (lambda r: None if r.stage == "Sin dato" else -STAGE_ORDER.index(r.stage), True),
    "proyectos": (lambda r: len(r.profile.visible), True),
    "participacion": (lambda r: r.main.stake, True),
    "precio": (lambda r: r.price, True),
    "dia": (lambda r: r.quote.change if r.quote else None, True),
    "valor": (lambda r: r.size, True),
    "liquidez": (lambda r: r.traded, True),
    "caja": (lambda r: r.cash, True),
    "respaldo": (lambda r: r.backed, True),
    "meses": (lambda r: r.lasts, True),
    "dilucion": (lambda r: r.dilution, False),
    "tendencia": (lambda r: _WAYS.get(r.trend or ""), True),
    "compras": (lambda r: r.buyers, True),
    "ventas": (lambda r: r.sellers, True),
    "nota": (lambda r: r.news.filed_on if r.news else None, True),
    "margen": (lambda r: r.gap, True),
    "puntos": (lambda r: r.points, True),
}
DEFAULT_SORT = "valor"


def order(rows: list[Row], key: str, down: bool) -> list[Row]:
    """Lo que no tiene el dato va siempre al final, en cualquier sentido."""
    get = SORTS[key][0]
    named = sorted(rows, key=lambda r: r.name.lower())
    have = [r for r in named if get(r) is not None]
    return sorted(have, key=get, reverse=down) + [  # type: ignore[arg-type]
        r for r in named if get(r) is None]


# --- Búsquedas preparadas -----------------------------------------------------------------------

READY = (
    ("Productoras con caja", "Producen y la caja es al menos el 10 % de su valor en bolsa",
     "fase=Producción&respaldo_min=10&orden=respaldo&vista=dinero"),
    ("En obras con el metal a favor", "Un proyecto en construcción y su metal principal al alza",
     "fase=Construcción&tendencia=up&orden=puntos"),
    ("Insiders comprando", "Dos o más personas han comprado en mercado en 90 días",
     "compras=2&orden=compras&vista=senales"),
    ("Riesgo de ampliación", "Les queda dinero para menos de un año",
     "meses_max=12&orden=meses&sentido=asc&vista=dinero"),
    ("Pequeñas con respaldo", "Valen menos de 500 millones y la caja es al menos la cuarta parte",
     "valor_max=500&respaldo_min=25&orden=respaldo&vista=dinero"),
    ("Por debajo de tu valoración", "Tu último análisis les da más valor que su precio",
     "margen_min=0&orden=margen&vista=senales"),
)


# --- Búsquedas guardadas ------------------------------------------------------------------------

MAX_SAVED = 30
MAX_COMPARED = 5


@dataclass
class Saved:
    """Una búsqueda guardada y lo que ha cambiado desde que se dio por vista."""

    screen: Screen
    total: int
    new: list[Row]
    gone: list[str]  # nombres

    @property
    def changed(self) -> bool:
        return bool(self.new or self.gone)


def matching(rows: list[Row], query: str) -> list[Row]:
    """Las que cumplen una búsqueda guardada."""
    return apply(rows, read(parse_qsl(query))[0]).rows


def saved(session: Session, user: User, rows: list[Row]) -> list[Saved]:
    """`rows` es el catálogo entero, como lo da `build`: así se calcula una sola vez."""
    out, names = [], companies.catalog()
    for s in session.scalars(
        select(Screen).where(Screen.user_id == user.id).order_by(Screen.name)
    ):
        found = matching(rows, s.query)
        now, before = {r.key for r in found}, set(s.seen)
        out.append(Saved(
            s, len(found), [r for r in found if r.key not in before],
            [names[k].name if k in names else k for k in s.seen if k not in now],
        ))
    return out


# --- Cobertura y ficha -------------------------------------------------------------------------


def coverage(rows: list[Row]) -> dict[str, int]:
    return {
        "quoted": sum(r.quote is not None for r in rows),
        "live": sum(r.quote is not None and r.quote.live for r in rows),
        "traded": sum(r.traded is not None for r in rows),
        "sized": sum(r.size is not None for r in rows),
        "fresh": sum(r.fresh for r in rows),
        "covered": sum(r.covered for r in rows),
        "changed": sum(r.quote is not None and r.quote.change is not None for r in rows),
        "studied": sum(r.study is not None for r in rows),
    }


def one(session: Session, user: User, key: str, today: date) -> Row | None:
    return next(iter(build(session, user, today, [key])), None)


def workbook(rows: list[Row]) -> bytes:
    """Las filas en Excel, con todas las columnas y la fecha de cada dato."""
    text, number, day, rate = xlsx.PLAIN, xlsx.MONEY, xlsx.DAY, xlsx.RATE
    columns: list[tuple[str, int, int, Callable[[Row], str | int | Decimal | date | None]]] = [
        ("Compañía", 30, text, lambda r: r.name),
        ("Cotiza en", 24, text, lambda r: ", ".join(f"{s} ({m})" for m, s in r.company.listings)),
        ("Metal principal", 16, text, lambda r: r.metal),
        ("Metales", 28, text, lambda r: ", ".join(r.profile.metals)),
        ("Países", 28, text, lambda r: ", ".join(r.profile.countries)),
        ("Fase más avanzada", 18, text, lambda r: r.stage),
        ("Proyectos", 10, text, lambda r: len(r.profile.visible)),
        ("Precio", 12, number, lambda r: r.quote.price if r.quote else None),
        ("Divisa", 8, text, lambda r: r.quote.currency if r.quote else None),
        ("Fecha del precio", 12, day, lambda r: r.quote.day if r.quote else None),
        ("Valor en bolsa (USD)", 20, number, lambda r: r.size),
        ("Se negocia al día (USD)", 18, number, lambda r: r.traded),
        ("Fecha de lo negociado", 12, day,
         lambda r: r.close.day if r.close and r.traded is not None else None),
        ("Caja (USD)", 18, number, lambda r: r.cash),
        ("Fecha de las cuentas", 12, day, lambda r: r.accounts.cash_on if r.accounts else None),
        ("Caja / valor en bolsa", 12, rate, lambda r: r.backed),
        ("Meses de dinero", 14, text, lambda r: "Genera dinero" if r.earns else r.months),
        ("Acciones nuevas en un año", 14, rate, lambda r: r.dilution),
        ("Tendencia de su metal", 14, text, lambda r: TRENDS.get(r.trend or "")),
        ("Insiders que compran", 12, text, lambda r: r.buyers),
        ("Insiders que venden", 12, text, lambda r: r.sellers),
        ("Tu valoración / precio − 1", 14, rate, lambda r: r.gap),
        ("Puntos de «Ideas»", 10, text, lambda r: r.points),
    ]
    sheet = xlsx.Sheet("Screener", [w for _, w, _, _ in columns], frozen=1)
    sheet.rows.append([xlsx.Cell(i18n.tr(name), xlsx.HEADER) for name, *_ in columns])
    sheet.rows += [
        [xlsx.Cell(i18n.tr(get(r)), style) for _, _, style, get in columns] for r in rows
    ]
    return xlsx.write([sheet])
