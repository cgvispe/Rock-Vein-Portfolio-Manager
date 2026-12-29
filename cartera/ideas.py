"""Buscador de ideas: repasa el catálogo con reglas a la vista y propone pocas compañías.

Lee lo que ya está guardado (catálogo, pulso del mercado y documentos de la SEC). No se conecta a
nada ni usa IA. Los puntos ordenan qué mirar primero: no son una previsión, y sus valores son un
criterio nuestro sin comprobar. Por eso cada búsqueda se guarda con la puntuación de todas las
compañías, para medir después si las elegidas lo hicieron mejor que el resto.
"""

import re
from collections import Counter, defaultdict
from collections.abc import Collection
from dataclasses import asdict, dataclass, field
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import accounts, closes, companies, fx, market, prices, sec, studies
from . import technical as ta
from .models import (
    Analysis,
    CompanyClose,
    CompanyPrice,
    IdeaSearch,
    InsiderTrade,
    SecAccounts,
    SecCompany,
    SecDay,
    SecFiling,
    User,
)

# Súbelo al cambiar una regla o un punto: solo se pueden comparar búsquedas con las mismas reglas.
RULES = 3
SHOWN = 5
PER_METAL = 2  # para que un solo metal no ocupe toda la lista
APART = 3
ENOUGH = 4  # desde aquí los motivos a favor pesan claramente más que los de en contra
INSIDER_DAYS, NEWS_DAYS = 90, 60
OLD_CATALOG = 180
OLD_CASH = 200  # días: una caja más vieja se enseña, pero no puntúa
LOST_CASH = 550  # y una más vieja que esto ya no se enseña
SHORT, LONG = 12, 24  # meses de dinero que restan o suman
DILUTION = Decimal("0.15")  # acciones nuevas en un año que restan
BACKED = Decimal("0.25")  # caja sobre el valor en bolsa que suma

METAL_SERIES = {
    "Oro": "oro", "Plata": "plata", "Cobre": "cobre", "Platino y paladio": "platino",
    "Níquel": "niquel",
}
COUNTRY_SERIES = {
    "Canadá": "cad", "Australia": "aud", "México": "mxn", "Brasil": "brl", "Sudáfrica": "zar",
}
WORK, PLAN, RUNNING = "Construcción", "Desarrollo", "Producción"

# Se buscan en el titular, que casi siempre está en inglés. El orden importa: gana la primera.
NEWS = (
    ("problema", -1, re.compile(
        r"suspen|halt|going concern|default|force majeure|fatal|delay|strike action|terminat"
        r"|lower(s|ed)? guidance|cuts? guidance|cease", re.I)),
    ("dinero", -1, re.compile(
        r"private placement|bought deal|(public|equity|share|unit) offering|at.the.market"
        r"|convertible (note|debenture)", re.I)),
    ("hito", 1, re.compile(
        r"feasibility study|first (gold|silver|copper|ore|pour|production|concentrate)"
        r"|commercial production|construction decision|final investment decision"
        r"|(receives|granted|obtains|secures|approv).{0,60}permit|permit.{0,40}(approved|granted)"
        r"|record of decision|breaks ground", re.I)),
)
NEWS_TEXT = {
    "problema": "Una nota de prensa reciente parece anunciar un problema",
    "dinero": "Una nota de prensa reciente parece anunciar una ampliación de capital o deuda "
              "convertible, que suele diluir al accionista",
    "hito": "Una nota de prensa reciente parece anunciar un avance del proyecto",
}


@dataclass
class Reason:
    points: int
    text: str
    source: str
    url: str = ""  # vacía si el dato está en la propia aplicación
    breaks: str = ""  # qué la invalidaría


@dataclass
class Idea:
    key: str
    name: str
    listings: list[list[str]]
    metal: str
    country: str
    points: int = 0
    reasons: list[Reason] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    own: bool = False  # tiene un motivo propio y no solo el viento del mercado
    priced: bool = False  # se ha podido mirar el precio de su metal
    projects: int = 0

    def add(self, reason: Reason) -> None:
        self.reasons.append(reason)
        self.points += reason.points


@dataclass
class Context:
    """Lo guardado que hace falta para puntuar, leído de una vez."""

    today: date
    market: dict[str, market.Indicator]
    since: date | None  # primer día leído de la SEC; vacío si no se ha descargado nada
    covered: set[str]
    trades: dict[str, list[tuple[InsiderTrade, SecFiling]]]
    news: dict[str, list[SecFiling]]
    accounts: dict[str, SecAccounts]
    studies: dict[str, Analysis]  # el último análisis terminado de cada compañía
    prices: dict[str, CompanyPrice]
    closes: dict[str, CompanyClose]  # más viejos; no entran en las reglas
    rate: fx.Rates


def context(session: Session, user: User, today: date) -> Context:
    trades: dict[str, list[tuple[InsiderTrade, SecFiling]]] = defaultdict(list)
    for trade, filing in session.execute(
        select(InsiderTrade, SecFiling)
        .join(SecFiling, SecFiling.accession == InsiderTrade.accession)
        .where(
            InsiderTrade.code.in_(("P", "S")), InsiderTrade.derivative.is_(False),
            InsiderTrade.trade_date > today - timedelta(days=INSIDER_DAYS),
            InsiderTrade.trade_date <= today,
        ).order_by(InsiderTrade.trade_date.desc(), InsiderTrade.id.desc())
    ):
        trades[filing.company_key].append((trade, filing))
    news: dict[str, list[SecFiling]] = defaultdict(list)
    for filing in session.scalars(
        select(SecFiling).where(
            SecFiling.form.in_(sec.NEWS), SecFiling.title != "",
            SecFiling.filed_on > today - timedelta(days=NEWS_DAYS), SecFiling.filed_on <= today,
        ).order_by(SecFiling.filed_on.desc(), SecFiling.accession.desc())
    ):
        news[filing.company_key].append(filing)
    return Context(
        today,
        # Un dato antiguo no dice cómo está el mercado hoy: cuenta como no mirado.
        {x.series.key: x for x in market.indicators(session, today)
         if not x.stale and x.reading.trend},
        session.scalar(select(func.min(SecDay.day))),
        set(session.scalars(select(SecCompany.company_key))), trades, news,
        # Con dos registros de la misma compañía, el de cuentas más recientes.
        {a.company_key: a for a in session.scalars(
            select(SecAccounts).where(SecAccounts.cash_on > today - timedelta(days=LOST_CASH))
            .order_by(SecAccounts.cash_on, SecAccounts.cik)
        )},
        {a.company_key: a for a in session.scalars(
            select(Analysis).where(
                Analysis.user_id == user.id, Analysis.status == "done", Analysis.company_key != ""
            ).order_by(Analysis.id)
        )},
        prices.recent(session, today) if prices.allowed(user) else {},
        closes.recent(session, today) if closes.allowed(session, user) else {},
        fx.Rates(session),
    )


def _focus(projects: list[companies.Project]) -> companies.Project | None:
    """El proyecto más cerca de empezar a producir; si hay varios, el de mayor participación."""
    near = [p for p in projects if p.stage in (WORK, PLAN)]
    return min(near, key=lambda p: (p.stage != WORK, -(p.stake or 0)), default=None)


def _day(value: date) -> str:
    return value.strftime("%d/%m/%Y")


def _stage(
    idea: Idea, project: companies.Project, projects: list[companies.Project], today: date
) -> None:
    building = project.stage == WORK
    idea.own = True
    idea.add(Reason(
        2 if building else 1,
        f"Tiene {project.name} ({project.country}) en construcción: el gasto grande está en marcha "
        "y lo siguiente es producir." if building else
        f"Tiene {project.name} ({project.country}) en desarrollo, el paso anterior a producir.",
        f"Web de la compañía, consultada el {_day(project.checked)}", project.source,
        "Un retraso, un sobrecoste o una ampliación de capital para terminar la obra." if building
        else "Que no consiga los permisos o el dinero para construir.",
    ))
    if any(p.stage == RUNNING for p in projects):
        idea.missing.append("Cuánto pesa ese proyecto frente a las minas que ya producen.")
    elif unknown := [p.name for p in projects if p.stage == "Sin dato"]:
        idea.missing.append(f"Si ya produce en otra mina: no hay fase de {', '.join(unknown)}.")
    else:
        idea.add(Reason(
            1, "En el catálogo no consta ninguna mina suya en producción, así que ese proyecto "
            "puede cambiar la compañía entera.", "Catálogo de la aplicación",
            breaks="Que ya produzca en otra mina que el catálogo no recoge.",
        ))
    if project.stake is None:
        idea.missing.append(f"Qué parte de {project.name} es suya.")
    elif project.stake < 50:
        idea.add(Reason(
            -1, f"Solo tiene el {project.stake.normalize():f}".replace(".", ",")
            + f" % de {project.name}: no lo controla.",
            "Catálogo de la aplicación", project.source,
        ))
    if project.checked < today - timedelta(days=OLD_CATALOG):
        idea.missing.append(f"Si {project.name} sigue en esa fase: se consultó hace meses.")


def _wind(idea: Idea, ctx: Context) -> None:
    x = ctx.market.get(METAL_SERIES.get(idea.metal, ""))
    if x is None:
        idea.missing.append(
            f"Hacia dónde va el precio de su metal ({idea.metal.lower()}): no hay dato reciente."
        )
    else:
        idea.priced = True
        change = {ta.UP: 2, ta.DOWN: -2, ta.FLAT: 0}[x.reading.trend or ta.FLAT]
        when = (
            f"dato mensual, {x.reading.day:%m/%Y}" if x.series.freq is ta.MONTHLY
            else _day(x.reading.day)
        )
        idea.add(Reason(
            change, {
                2: f"Su metal principal es {idea.metal.lower()} y el precio está en tendencia "
                   "alcista.",
                -2: f"Su metal principal es {idea.metal.lower()} y el precio está en tendencia "
                    "bajista.",
                0: f"El precio de su metal principal, {idea.metal.lower()}, no tiene dirección.",
            }[change],
            f"{x.series.source.rstrip('.')}, {when}", "/mercado",
            "Que el precio caiga por debajo de su media larga." if change > 0 else "",
        ))
    y = ctx.market.get(COUNTRY_SERIES.get(idea.country, ""))
    if y is not None and y.wind:
        falls = y.wind > 0
        idea.add(Reason(
            y.wind,
            f"{y.series.name}: baja frente al dólar, lo que abarata los costes en {idea.country}."
            if falls else
            f"{y.series.name}: sube frente al dólar, lo que encarece los costes en {idea.country}.",
            f"{y.series.source}, {_day(y.reading.day)}", "/mercado",
            "Que la moneda local cambie de tendencia." if falls else "",
        ))


def _insiders(idea: Idea, ctx: Context) -> None:
    rows = ctx.trades.get(idea.key, [])
    buys = [(t, f) for t, f in rows if t.code == "P" and not t.planned]
    sellers = {t.person for t, _ in rows if t.code == "S"}
    if buys:
        people = {t.person for t, _ in buys}
        last, filing = buys[0]
        idea.own = True
        idea.add(Reason(
            2 if len(people) > 1 else 1,
            (f"{len(people)} insiders han comprado acciones" if len(people) > 1
             else "Un insider ha comprado acciones")
            + f" en el mercado en los últimos {INSIDER_DAYS} días. La última compra es del "
            f"{_day(last.trade_date)}.",
            "SEC de EE. UU.", sec.original(filing),
            "Que las compras sean simbólicas frente a su sueldo, o que empiecen a vender.",
        ))
    if sellers:
        idea.missing.append(
            (f"Por qué han vendido {len(sellers)} insiders" if len(sellers) > 1
             else "Por qué ha vendido 1 insider")
            + f" en {INSIDER_DAYS} días. No resta puntos: se vende por muchos motivos."
        )


def headline(title: str) -> tuple[str, int]:
    """Qué parece anunciar un titular, y sus puntos. Vacío si no se reconoce."""
    return next(((k, p) for k, p, r in NEWS if r.search(title)), ("", 0))


def _news(idea: Idea, ctx: Context) -> None:
    seen = set()
    for filing in ctx.news.get(idea.key, []):
        kind, points = headline(filing.title)
        if not kind or kind in seen:
            continue
        seen.add(kind)
        idea.own = idea.own or points > 0
        idea.add(Reason(
            points, f"{NEWS_TEXT[kind]}: «{filing.title}».",
            f"SEC de EE. UU., {_day(filing.filed_on)}. Clasificada solo por el titular",
            f"/noticias/{filing.accession}",
            "Que la nota, leída entera, diga otra cosa." if points > 0 else "",
        ))


def _millions(value: Decimal) -> str:
    size = abs(value) / 1_000_000
    return f"{size:,.{0 if size >= 10 else 1}f}".translate(str.maketrans(",.", ".,"))


def _money(idea: Idea, ctx: Context) -> None:
    a = ctx.accounts.get(idea.key)
    if a is None or a.cash is None or a.cash_on is None:
        idea.missing.append(
            "Cuánto dinero le queda y cuántas acciones ha emitido: "
            + ("la SEC no tiene cuentas suyas recientes que el programa sepa leer."
               if ctx.accounts else "faltan las cuentas de la SEC.")
        )
        return
    source, url = f"Cuentas en la SEC, a {_day(a.cash_on)}", sec.original(a)
    fresh = (ctx.today - a.cash_on).days <= OLD_CASH
    points, breaks = 0, ""
    text = f"Tenía {_millions(a.cash)} millones de {a.currency} en caja el {_day(a.cash_on)}"
    if a.investments:
        text += f", más {_millions(a.investments)} en inversiones a corto plazo"
    text += "."
    includes = "contando lo invertido en minas" if a.invested else "sin contar la inversión"
    months = a.months
    if a.pace is not None and months is not None:
        text += (
            f" Gastaba unos {_millions(a.pace)} millones al año, {includes}: "
            + (f"le daba para unos {months} meses." if months <= 60 else "le daba para años.")
        )
        if fresh and months < SHORT:
            points = -1
        elif fresh and months >= LONG and a.invested:
            points, breaks = 1, "Que el gasto se dispare al avanzar la obra."
    elif a.pace is not None:
        text += f" Su actividad daba más dinero del que gastaba, {includes}."
        if fresh and a.invested:
            points, breaks = 1, "Que baje el metal o suban los costes y deje de generar dinero."
    if not fresh:
        text += " Es un dato antiguo y no puntúa."
        idea.missing.append("Cuánto dinero le queda hoy: sus últimas cuentas en la SEC son viejas.")
    idea.missing.append(
        "Deudas y créditos sin usar. Una mina en obras suele pagarse con préstamos, y aquí no se "
        "ven."
    )
    idea.add(Reason(points, text, source, url, breaks))
    if a.shares is None or a.shares_on is None:
        idea.missing.append("Cuántas acciones ha emitido.")
        return
    text = f"Tiene {_millions(a.shares)} millones de acciones, a {_day(a.shares_on)}."
    points = 0
    if (grown := accounts.growth(a)) is not None:
        if accounts.regrouped(grown):
            idea.missing.append(
                "Por qué ha cambiado tanto su número de acciones: puede ser un "
                "desdoblamiento, una agrupación o una fusión."
            )
        else:
            size = f"{abs(grown) * 100:.0f}"
            text += (f" En un año han crecido un {size} %." if grown >= 0
                     else f" En un año han bajado un {size} %.")
            if grown >= DILUTION and (ctx.today - a.shares_on).days <= OLD_CASH:
                points = -1
                text += " Puede ser por pedir dinero o por comprar otra compañía."
    idea.add(Reason(points, text, "Cuentas en la SEC", url))


def _size(idea: Idea, company: companies.Company, ctx: Context) -> None:
    """Cuánto vale en bolsa y cuánto de eso es dinero."""
    p, a = ctx.prices.get(idea.key), ctx.accounts.get(idea.key)
    if p is None:
        return
    text = f"Cotiza a {_price(p.price)} {p.currency}."
    points, breaks = 0, ""
    if not prices.one_to_one(company, p.market):
        idea.missing.append(
            "Cuánto vale en bolsa: su título en EE. UU. puede equivaler a varias acciones."
        )
    elif a is None or not a.shares or a.cash is None or a.cash_on is None:
        idea.missing.append("Cuánto vale en bolsa: falta saber cuántas acciones tiene.")
    else:
        size = p.price * a.shares
        worth, coin = _millions(size), p.currency
        sentence = f" Con las acciones de sus últimas cuentas vale unos {worth} millones de {coin}."
        rate = ctx.rate(a.currency, p.currency, ctx.today)
        if rate:
            part = (accounts.liquid(a) or 0) * rate / size
            fresh = (ctx.today - a.cash_on).days <= OLD_CASH
            cash = f"{part * 100:.0f}"
            sentence = (
                f" Con las acciones de sus últimas cuentas vale unos {worth} millones de {coin}, "
                f"y su caja es el {cash} %."
                if fresh else
                f" Con las acciones de sus últimas cuentas vale unos {worth} millones de {coin}, "
                f"y su caja de entonces era el {cash} %."
            )
            if fresh and part >= BACKED:
                points = 1
                breaks = "Que gaste la caja sin que avancen sus proyectos, o que tenga deudas."
        text += sentence
    idea.add(Reason(points, text, f"{p.source}, {_day(p.day)}", "", breaks))


def _price(value: Decimal) -> str:
    return f"{value:,.{2 if value >= 1 else 3}f}".translate(str.maketrans(",.", ".,"))


def _study(idea: Idea, company: companies.Company, ctx: Context) -> None:
    """Lo que valía en el último análisis. No puntúa: es de otro día y con supuestos propios."""
    a = ctx.studies.get(idea.key)
    found = studies.summary(a) if a else None
    p = ctx.prices.get(idea.key)
    if a is None or found is None or found.base is None or found.gap is None:
        idea.missing.append(
            "Si está cara o barata: nadie ha valorado aquí sus minas, y el precio solo no lo dice."
            if p else
            "Si está cara o barata: la aplicación no tiene su cotización ni una valoración."
        )
        return
    value = f"{found.base.per_share:.2f}".replace(".", ",")
    price = f"{a.share_price:.2f}".replace(".", ",")
    idea.add(Reason(
        0, f"Tu último análisis le daba un valor base de {value} {a.currency} por acción, frente a "
        f"los {price} a los que cotizaba entonces ({found.gap * 100:+.0f} %)."
        .replace("-", "−"), f"Análisis del {_day(a.created_at.date())}", f"/analisis/{a.id}",
    ))
    rate = ctx.rate(a.currency, p.currency, ctx.today) if p else None
    if p and rate and prices.one_to_one(company, p.market):
        gap = found.base.per_share * rate / p.price - 1
        change = f"{gap * 100:+.0f}".replace("-", "−")
        idea.reasons[-1].text += f" Frente a la cotización de ahora es un {change} %."
        return
    idea.missing.append("Si sigue igual de cara o barata: el precio es el del día del análisis.")


def evaluate(profile: companies.Profile, ctx: Context) -> Idea | None:
    """Puntúa una compañía del catálogo. Lo que no se ha podido mirar no suma ni resta."""
    projects, company = profile.visible, profile.company
    if company is None or not projects:
        return None
    focus = _focus(projects)
    # Sin un proyecto destacado manda lo que más se repite. El primer metal es el principal.
    metal = focus.metals[0] if focus else Counter(
        p.metals[0] for p in projects).most_common(1)[0][0]
    country = focus.country if focus else Counter(
        p.country for p in projects).most_common(1)[0][0]
    idea = Idea(
        company.key, company.name, [list(x) for x in company.listings], metal, country,
        projects=len(projects),
    )
    if focus:
        _stage(idea, focus, projects, ctx.today)
    _wind(idea, ctx)
    _insiders(idea, ctx)
    _news(idea, ctx)
    _money(idea, ctx)
    _size(idea, company, ctx)
    _study(idea, company, ctx)
    if ctx.since is None or company.key not in ctx.covered:
        idea.missing.append(
            "Notas de prensa e insiders: " + (
                "todavía no se ha descargado nada de la SEC." if ctx.since is None
                else "no publica en la SEC. Mira los registros de su país."
            )
        )
    return idea


def _order(idea: Idea) -> tuple:
    # A igualdad de puntos, antes la que tiene menos proyectos: cada uno pesa más en ella.
    return -idea.points, idea.projects, idea.name.lower()


def _pick(ranked: list[Idea], size: int, per_metal: int) -> list[Idea]:
    out: list[Idea] = []
    for idea in ranked:
        if len(out) < size and sum(x.metal == idea.metal for x in out) < per_metal:
            out.append(idea)
    return out


def search(
    session: Session, user: User, today: date, metal: str = "", where: str = "",
    skip: Collection[str] = (),
) -> IdeaSearch:
    """Busca y guarda. `skip` son las compañías que el usuario ya tiene o sigue."""
    ctx = context(session, user, today)
    edits = companies.edits(session, user)
    found = [
        idea for key in companies.catalog()
        # Las reglas son para mineras.
        if companies.is_miner(key) and (idea := evaluate(companies.known(key, edits), ctx))
    ]
    fits = [
        x for x in found
        if (not metal or x.metal == metal) and (not where or any(m == where for m, _ in x.listings))
    ]
    ranked = sorted((x for x in fits if x.own and x.key not in skip), key=_order)
    per_metal = SHOWN if metal else PER_METAL
    # Con tanto en contra como a favor no hay idea. Sin el precio del metal la puntuación no se
    # puede comparar con las demás: van aparte.
    best = _pick([x for x in ranked if x.priced and x.points > 0], SHOWN, per_metal)
    apart = _pick([x for x in ranked if not x.priced and x.points > 0], APART, per_metal)
    chosen = {x.key for x in best}
    result = IdeaSearch(
        user_id=user.id, day=today, rules=RULES, filters={"metal": metal, "market": where},
        ideas=[asdict(x) for x in best], apart=[asdict(x) for x in apart],
        scores={x.key: x.points for x in found},
        coverage={
            "total": len(found), "fits": len(fits), "skipped": sum(x.key in skip for x in fits),
            "own": len(ranked),
            "sec": sum(x.key in ctx.covered for x in fits) if ctx.since else 0,
            "sec_since": ctx.since.isoformat() if ctx.since else None,
            "accounts": sum(x.key in ctx.accounts for x in fits),
            "quoted": sum(x.key in ctx.prices for x in fits),
            "studied": sum(x.key in ctx.studies for x in fits),
            "priced": sum(x.priced for x in fits),
            "tied": sum(
                x.priced and x.key not in chosen and x.points >= best[-1].points for x in ranked
            ) if best else 0,
            "trends": {k: x.reading.trend for k, x in ctx.market.items()},
        },
    )
    last = session.scalar(
        select(IdeaSearch).where(IdeaSearch.user_id == user.id)
        .order_by(IdeaSearch.id.desc()).limit(1)
    )
    # Repetir la misma búsqueda no añade información, y falsearía el recuento de aciertos.
    same = ("day", "rules", "filters", "ideas", "apart", "scores", "coverage")
    if last and all(getattr(last, k) == getattr(result, k) for k in same):
        last.created_at = datetime.now(UTC)  # así consta que ya cuenta con la última descarga
        session.commit()
        return last
    session.add(result)
    session.commit()
    return result
