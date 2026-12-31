"""Alertas: reglas del usuario, avisos y la revisión periódica.

Solo lee lo que otras partes ya han descargado, así que una regla no revela nada fuera del equipo.
Cada aviso lleva una marca del hecho que lo causa; la base de datos impide guardarla dos veces.
Los avisos se guardan con cifras, no con frases: el texto se escribe al enseñarlos.
"""

import logging
import threading
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from functools import cached_property
from math import floor, log2

import httpx
from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from . import (
    closes,
    companies,
    i18n,
    ideas,
    market,
    metals,
    panel,
    portfolio,
    prices,
    refresh,
    screener,
    sec,
    stream,
    tickers,
    videos,
    watch,
    wires,
)
from .db import describe, engine
from .models import (
    Alert,
    AlertRule,
    CompanyPrice,
    InsiderTrade,
    Instrument,
    Screen,
    SecAccounts,
    SecFiling,
    SecRun,
    User,
)

LOCK = 7_625_006
EVERY = 60  # segundos entre revisiones
SEC_EVERY = timedelta(hours=6)  # la SEC publica su índice una vez al día
KEEP = 200  # avisos que enseña la pantalla

LEVEL, MOVE, INSIDER, NEWS, CASH, WEIGHT = "nivel", "salto", "insider", "nota", "caja", "peso"
SEARCH = "busca"
KINDS = {
    LEVEL: "Precio", MOVE: "Movimiento brusco", INSIDER: "Insiders", NEWS: "Nota de prensa",
    CASH: "Caja", WEIGHT: "Concentración", SEARCH: "Búsqueda del screener",
}
ABOVE, BELOW, BUY, SELL = "above", "below", "buy", "sell"
OWN, QUOTE, SERIES, METAL, COUNTRY = "valor:", "cotiza:", "serie:", "metal:", "pais:"
GROUPS = {METAL: "Metal", COUNTRY: "País del proyecto"}
# Lo que la cartera agrupa junto a los metales y países sin serlo.
NOT_A_GROUP = {
    "Efectivo", companies.UNKNOWN, companies.NOT_APPLICABLE, companies.OTHER_CLASS,
    *companies.CLASSES.values(), *companies.NOT_A_COMPANY,
}

# Para volver a avisar, el dato tiene que alejarse antes esta parte del límite.
MARGIN = Decimal("0.02")
SHOWN = 5  # compañías que nombra el aviso de una búsqueda
RECENT = 4  # días: un movimiento más viejo ya no es noticia. Cubre un fin de semana largo
APART = 5  # y dos precios más separados que esto no miden un movimiento brusco
OLD = {market.ta.DAILY: 10, market.ta.MONTHLY: 100}
FIRST_DAYS = 7  # al empezar, avisa también de los documentos de la última semana
LATE = timedelta(days=30)

# Lo que se vigila sin tener que configurar nada: tipo, objetivo, lado y límite.
STANDARD: tuple[tuple[str, str, str, int | None], ...] = (
    (MOVE, "", "", 10),
    (MOVE, SERIES + "oro", "", 3),
    (INSIDER, "", BUY, 10_000),
    (INSIDER, "", SELL, 250_000),
    (NEWS, "", "", None),
    (CASH, "", "", 12),
    (WEIGHT, "", "", 20),
    (SEARCH, "", "", None),
)

log = logging.getLogger(__name__)
checked_at: datetime | None = None  # última revisión completa de este proceso


@dataclass(frozen=True)
class Quote:
    """Un precio o índice del que se puede avisar."""

    target: str
    subject: str  # clave de la compañía, o el propio objetivo si es un índice
    name: str
    where: str
    unit: str
    price: Decimal
    day: date
    old: int  # días a partir de los que ya no sirve
    decimals: int = 3
    before: Decimal | None = None
    before_on: date | None = None  # vacío: el cierre anterior, según la fuente
    points: bool = False  # un tipo de interés: su variación no se mide en porcentaje


def _decimal(value: float) -> Decimal:
    return Decimal(repr(value))


class World:
    """Lo que el usuario tiene y sigue, con sus precios. Cada parte se lee solo si hace falta."""

    def __init__(self, session: Session, user: User, today: date) -> None:
        self.session, self.user, self.today = session, user, today

    @cached_property
    def portfolio(self) -> portfolio.Portfolio:
        return portfolio.build(self.session, self.user, self.today)

    @cached_property
    def book(self) -> panel.Book:
        return panel.Book(self.session, self.user)

    @cached_property
    def _mine(self) -> tuple[dict[str, str], dict[str, str], dict[int, tuple[str, Instrument]]]:
        """Nombre y ficha de cada compañía, y a cuál pertenece cada valor."""
        names: dict[str, str] = {}
        links: dict[str, str] = {}
        instruments: dict[int, tuple[str, Instrument]] = {}
        for row in self.portfolio.rows:
            inst, profile = row.instrument, row.profile
            if inst.asset_class == "FUND" or profile is None:
                continue
            company = profile.company
            names.setdefault(profile.key, company.name if company else inst.name or inst.symbol)
            links.setdefault(profile.key, f"/compania/{inst.id}")
            instruments[inst.id] = (profile.key, inst)
        held = {r.instrument.id for r in self.portfolio.rows}
        for f in watch.build(self.session, self.user, held):
            names.setdefault(f.profile.key, f.name)
            links.setdefault(f.profile.key, f.link)
            if f.instrument is not None:
                instruments.setdefault(f.instrument.id, (f.profile.key, f.instrument))
        return names, links, instruments

    @property
    def names(self) -> dict[str, str]:
        return self._mine[0]

    @property
    def links(self) -> dict[str, str]:
        return self._mine[1]

    @cached_property
    def _listed(self) -> dict[str, CompanyPrice]:
        """Cotizaciones del catálogo, si este usuario puede verlas."""
        if not prices.allowed(self.user):
            return {}
        return {
            f"{QUOTE}{p.company_key}:{p.market}": p
            for p in self.session.scalars(select(CompanyPrice))
        }

    @cached_property
    def series(self) -> dict[str, Quote]:
        out = {}
        for x in market.indicators(self.session, self.today):
            s, target = x.series, SERIES + x.series.key
            before = x.chart[-2] if len(x.chart) > 1 else None
            out[target] = Quote(
                target, target, s.name, "dato mensual" if s.freq is market.ta.MONTHLY else "",
                s.unit, _decimal(x.reading.last), x.reading.day, OLD[s.freq], s.decimals,
                _decimal(before[1]) if before else None,
                date.fromisoformat(before[0]) if before else None, s.points,
            )
        return out

    def _own(self, key: str, inst: Instrument) -> Quote | None:
        # Sin los precios de las operaciones propias, que no son un cierre.
        closes = {day for day, _ in self.book.closes[inst.id]}
        found = [p for p in self.book.series(inst.id) if p[0] in closes]
        if not found:
            return None
        before = found[-2] if len(found) > 1 else None
        return Quote(
            f"{OWN}{inst.id}", key, self.names.get(key) or inst.name or inst.symbol,
            tickers.join(inst.symbol, tickers.place(inst) if inst.exchange else ""), inst.currency,
            found[-1][1], found[-1][0], OLD[market.ta.DAILY],
            before=before[1] if before else None, before_on=before[0] if before else None,
        )

    def _catalog(self, target: str) -> Quote | None:
        found = self._listed.get(target)
        company = companies.catalog().get(found.company_key) if found else None
        if found is None or company is None:
            return None
        symbol = next((s for m, s in company.listings if m == found.market), "")
        return Quote(
            target, company.key, company.name,
            f"{symbol} · {watch.MARKETS.get(found.market, found.market)}", found.currency,
            found.price, found.day, OLD[market.ta.DAILY], before=getattr(found, "previous", None),
        )

    def quote(self, target: str) -> Quote | None:
        """El precio de un objetivo. Un valor que ya se vendió se puede seguir vigilando."""
        if target.startswith(SERIES):
            return self.series.get(target)
        if target.startswith(QUOTE):
            return self._catalog(target)
        inst = self.instrument(target)
        if inst is None:
            return None
        edits = companies.edits(self.session, self.user)
        return self._own(companies.profile(inst, edits).key, inst)

    def instrument(self, target: str) -> Instrument | None:
        number = target.removeprefix(OWN)
        if not target.startswith(OWN) or not number.isdecimal():
            return None
        return self.book.instruments.get(int(number))

    @cached_property
    def quotes(self) -> list[Quote]:
        """Todos los precios de las compañías en cartera o en seguimiento."""
        found = [
            self._own(key, inst) for key, inst in self._mine[2].values()
            if inst.asset_class == "STK"
        ]
        found += [
            self._catalog(target) for target, p in self._listed.items()
            if p.company_key in self.names
        ]
        return sorted((q for q in found if q), key=lambda q: (q.name.lower(), q.where))


# --- Reglas ------------------------------------------------------------------------------------


@dataclass
class Found:
    """Un hecho del que avisar."""

    mark: str
    subject: str
    day: date
    facts: dict


def _priced(q: Quote) -> dict:
    return {
        "name": q.name, "where": q.where, "unit": q.unit, "price": str(q.price),
        "decimals": q.decimals,
    }


def _beyond(rule: AlertRule, price: Decimal, was: bool) -> bool:
    """Si el precio está al otro lado del nivel. Una vez allí, tiene que volver con un margen."""
    level = rule.threshold or Decimal(0)
    slack = abs(level) * MARGIN if was else Decimal(0)
    return price >= level - slack if rule.side == ABOVE else price <= level + slack


def arm(rule: AlertRule, quote: Quote, today: date) -> bool:
    """Empieza a vigilar un nivel desde el precio de ahora. Cierto si ya se había alcanzado."""
    met = _beyond(rule, quote.price, False)
    rule.state = {"met": met, "from": today.isoformat()}
    return met


def _level(world: World, rule: AlertRule) -> Iterator[Found]:
    quote = world.quote(rule.target)
    if quote is None or (world.today - quote.day).days > quote.old:
        return
    if "met" not in rule.state:
        arm(rule, quote, world.today)
        return
    inst = world.instrument(rule.target)
    if inst is not None and world.book.split_factor(
        inst.id, date.fromisoformat(rule.state["from"])
    ) != 1:
        # El nivel se puso para otro número de acciones: ya no significa lo mismo.
        rule.enabled = False
        yield Found(
            f"nivel:{rule.id}:split:{quote.day}", quote.subject, quote.day,
            _priced(quote) | {"split": True, "level": str(rule.threshold)},
        )
        return
    was = rule.state["met"]
    met = _beyond(rule, quote.price, was)
    if met != was:
        rule.state = rule.state | {"met": met}
    if met and not was:
        yield Found(
            f"nivel:{rule.id}:{quote.day}", quote.subject, quote.day,
            _priced(quote) | {"level": str(rule.threshold), "side": rule.side},
        )


def _move(world: World, rule: AlertRule) -> Iterator[Found]:
    if rule.target:
        one = world.quote(rule.target)
        quotes = [one] if one else []
    else:
        quotes = world.quotes
    for q in quotes:
        if not q.before or q.points:
            continue
        monthly = q.old > OLD[market.ta.DAILY]
        if (world.today - q.day).days > (q.old if monthly else RECENT):
            continue
        if q.before_on and not monthly and (q.day - q.before_on).days > APART:
            continue
        change = q.price / q.before - 1
        if not change or abs(change) * 100 < (rule.threshold or 0):
            continue
        # Al pasar de 5, 10, 20, 40 %… el mismo día, se avisa otra vez: ya es otra noticia.
        band = floor(log2(float(abs(change)) * 20))
        yield Found(
            f"salto:{q.subject}:{q.day}:{'+' if change > 0 else '-'}{band}", q.subject, q.day,
            _priced(q) | {
                "change": str(round(change, 6)),
                "before": q.before_on.isoformat() if q.before_on else None,
            },
        )


def _since(world: World, rule: AlertRule) -> date:
    return max(rule.since, world.today - LATE)


def _insider(world: World, rule: AlertRule) -> Iterator[Found]:
    code = "P" if rule.side == BUY else "S"
    query = (
        select(InsiderTrade, SecFiling).join(
            SecFiling, SecFiling.accession == InsiderTrade.accession
        ).where(
            SecFiling.company_key.in_(world.names), SecFiling.filed_on >= _since(world, rule),
            # Una corrección repite lo que ya se avisó con el formulario original.
            SecFiling.form.not_like("%/A"), InsiderTrade.code == code,
            InsiderTrade.derivative.is_(False),
        ).order_by(SecFiling.filed_on, SecFiling.accession, InsiderTrade.id)
    )
    if code == "S":
        query = query.where(InsiderTrade.planned.is_(False))
    rows: dict[str, tuple[SecFiling, list[InsiderTrade]]] = {}
    for trade, filing in world.session.execute(query):
        rows.setdefault(filing.accession, (filing, []))[1].append(trade)
    for accession, (filing, trades) in rows.items():
        priced = [(t.shares, t.shares * t.price) for t in trades if t.shares and t.price]
        value = sum((v for _, v in priced), Decimal(0))
        if not priced or value < (rule.threshold or 0):
            continue
        yield Found(
            f"insider:{accession}:{code}", filing.company_key, filing.filed_on,
            {
                "name": world.names[filing.company_key], "side": rule.side,
                "person": trades[0].person, "role": trades[0].role, "value": str(round(value)),
                "shares": str(sum((s for s, _ in priced), Decimal(0))),
                "traded": max(t.trade_date for t in trades).isoformat(),
                "link": sec.original(filing),
            },
        )


def _news(world: World, rule: AlertRule) -> Iterator[Found]:
    for filing in world.session.scalars(
        select(SecFiling).where(
            SecFiling.company_key.in_(world.names), SecFiling.form.in_(sec.NEWS),
            SecFiling.filed_on >= _since(world, rule),
        ).order_by(SecFiling.filed_on, SecFiling.accession)
    ):
        topic = next((k for k, _, r in ideas.NEWS if r.search(filing.title)), "")
        yield Found(
            f"nota:{filing.accession}", filing.company_key, filing.filed_on,
            {
                "name": world.names[filing.company_key], "title": filing.title, "topic": topic,
                "link": f"/noticias/{filing.accession}",
            },
        )


def _cash(world: World, rule: AlertRule) -> Iterator[Found]:
    for a in world.session.scalars(
        select(SecAccounts).where(SecAccounts.company_key.in_(world.names))
    ):
        months = a.months
        # Con cuentas viejas no se avisa: lo normal es que ya haya buscado dinero.
        if months is None or a.cash_on is None or months >= (rule.threshold or 0):
            continue
        if (world.today - a.cash_on).days > ideas.OLD_CASH:
            continue
        yield Found(
            f"caja:{a.company_key}:{a.cash_on}", a.company_key, a.cash_on,
            {
                "name": world.names[a.company_key], "months": months, "unit": a.currency,
                "cash": str((a.cash or 0) + (a.investments or 0)), "pace": str(a.pace),
                "invested": a.invested, "link": sec.original(a),
            },
        )


def _weights(world: World, target: str) -> dict[str, tuple[str, Decimal, bool]]:
    """Nombre, peso y si una parte es compartida con otros metales o países."""
    out: dict[str, tuple[str, Decimal, bool]] = {}
    for prefix, group in GROUPS.items():
        if target.startswith(prefix):
            for e in world.portfolio.groups[group]:
                if prefix + e.name == target:
                    out[target] = (e.name, e.only_weight + e.shared_weight, bool(e.shared))
            return out
    for row in world.portfolio.rows:
        # Un fondo ya reparte el riesgo: su peso no se compara con el de una compañía.
        if row.weight is None or row.profile is None:
            continue
        if companies.is_fund(row.instrument, row.profile) or companies.FUND in row.metals:
            continue
        key = row.profile.key
        before = out[key][1] if key in out else Decimal(0)
        out[key] = (world.names[key], before + row.weight, False)
    return out


def _weight(world: World, rule: AlertRule) -> Iterator[Found]:
    limit = (rule.threshold or Decimal(0)) / 100
    was = set(rule.state.get("over", []))
    unpriced = sum(r.value_base is None for r in world.portfolio.rows)
    over = []
    for key, (name, weight, shared) in _weights(world, rule.target).items():
        if weight < (limit * (1 - MARGIN) if key in was else limit):
            continue
        over.append(key)
        if key not in was:
            yield Found(
                f"peso:{rule.id}:{key}:{world.today}", key, world.today,
                {
                    "name": name, "weight": str(round(weight, 4)), "limit": str(rule.threshold),
                    "group": rule.target.partition(":")[0], "shared": shared,
                    "unpriced": unpriced,
                },
            )
    if set(over) != was:
        rule.state = {"over": sorted(over)}


def _search(world: World, rule: AlertRule) -> Iterator[Found]:
    """Compañías que empiezan a cumplir una búsqueda guardada, todas en un aviso."""
    saved = list(world.session.scalars(
        select(Screen).where(Screen.user_id == rule.user_id).order_by(Screen.id)
    ))
    rows = screener.build(world.session, world.user, world.today) if saved else []
    state, today = {}, str(world.today)
    for s in saved:
        found = {r.key: r.name for r in screener.matching(rows, s.query)}
        was = rule.state.get(str(s.id))
        # Recién guardada o con otros filtros: lo que ya cumple no es una novedad.
        if was is None or was["query"] != s.query:
            state[str(s.id)] = {"query": s.query, "in": sorted(found), "day": today, "told": []}
            continue
        # La que entra y sale del límite varias veces en un día se dice una vez.
        told = was["told"] if was["day"] == today else []
        new = [k for k in found if k not in was["in"] and k not in told]
        state[str(s.id)] = {
            "query": s.query, "in": sorted(found), "day": today, "told": sorted({*told, *new}),
        }
        if new:
            yield Found(
                f"busca:{s.id}:{today}:{len(told)}", f"busca:{s.id}", world.today,
                {
                    "name": s.name, "names": [found[k] for k in new[:SHOWN]],
                    "more": len(new[SHOWN:]), "link": f"/screener?{s.query}",
                },
            )
    if state != rule.state:
        rule.state = state


CHECKS: dict[str, Callable[[World, AlertRule], Iterator[Found]]] = {
    LEVEL: _level, MOVE: _move, INSIDER: _insider, NEWS: _news, CASH: _cash, WEIGHT: _weight,
    SEARCH: _search,
}


def restart(rule: AlertRule, today: date) -> None:
    """Vuelve a vigilar desde cero: lo que pasó mientras estaba apagada no se avisa."""
    rule.enabled, rule.snoozed_until, rule.since, rule.state = True, None, today, {}


def _standard(session: Session, user: User) -> set[tuple[str, str, str]]:
    return {
        (r.kind, r.target, r.side) for r in session.scalars(
            select(AlertRule).where(AlertRule.user_id == user.id, AlertRule.standard)
        )
    }


def ensure_standard(session: Session, user: User, today: date) -> None:
    wanted = {(kind, target, side) for kind, target, side, _ in STANDARD}
    if wanted <= _standard(session, user):
        return
    # La pantalla y la revisión periódica pueden llegar a la vez: espera a que acabe la otra.
    session.execute(select(User.id).where(User.id == user.id).with_for_update())
    have = _standard(session, user)
    for kind, target, side, threshold in STANDARD:
        if (kind, target, side) not in have:
            session.add(AlertRule(
                user_id=user.id, kind=kind, target=target, side=side, standard=True,
                threshold=None if threshold is None else Decimal(threshold),
                since=today - timedelta(days=FIRST_DAYS),
            ))
    session.flush()


def rules(session: Session, user: User, lock: bool = False) -> list[AlertRule]:
    order = [(k, t, s) for k, t, s, _ in STANDARD]
    query = select(AlertRule).where(AlertRule.user_id == user.id)
    return sorted(
        session.scalars(query.with_for_update() if lock else query),
        key=lambda r: (
            r.standard, order.index((r.kind, r.target, r.side)) if r.standard else 0, -r.id,
        ),
    )


def check(session: Session, user: User, today: date) -> int:
    """Revisa las reglas de un usuario y guarda los avisos nuevos."""
    ensure_standard(session, user, today)
    session.commit()
    world, new = World(session, user, today), 0
    # Bloqueadas hasta acabar, para no pisar un cambio hecho a la vez en la pantalla.
    # Las propias van primero: ganan si coinciden con las de serie.
    for rule in rules(session, user, lock=True):
        if not rule.enabled:
            continue
        kind = rule.kind
        try:
            with session.begin_nested():
                new += _apply(world, rule)
        except Exception as exc:  # una regla que falla no deja sin avisos a las demás
            log.error("Regla de alerta sin revisar (%s): %s", kind, _message(exc))
    session.commit()
    return new


def _apply(world: World, rule: AlertRule) -> int:
    """Guarda lo que encuentra una regla. Devuelve cuántos avisos son nuevos."""
    snoozed, new = rule.snoozed_until is not None and rule.snoozed_until > world.today, 0
    for f in CHECKS[rule.kind](world, rule):
        # Lo silenciado queda en el historial, sin contar como nuevo.
        silenced = snoozed or f.subject in rule.muted
        saved = world.session.execute(
            insert(Alert).values(
                user_id=rule.user_id, rule_id=rule.id, kind=rule.kind, mark=f.mark[:200],
                subject=f.subject[:110], facts=f.facts, day=f.day, silenced=silenced,
                read_at=datetime.now(UTC) if silenced else None,
            ).on_conflict_do_nothing().returning(Alert.id)
        ).scalar()
        new += saved is not None and not silenced
    return new


# --- Revisión periódica ------------------------------------------------------------------------


def _message(exc: Exception) -> str:
    """Sin el texto del error, que puede citar datos."""
    return describe(exc) if isinstance(exc, SQLAlchemyError) else type(exc).__name__


def check_all() -> bool:
    """Revisa a todos los usuarios. Falso si otra revisión está en marcha."""
    global checked_at
    lock = refresh.acquire(LOCK)
    if lock is None:
        return False
    try:
        with Session(engine()) as session:
            for user_id in session.scalars(select(User.id).order_by(User.id)).all():
                try:
                    check(session, session.get_one(User, user_id), date.today())
                except Exception as exc:
                    session.rollback()
                    log.error("Alertas sin revisar: %s", _message(exc))
                    continue
                checked_at = datetime.now(UTC)
    finally:
        refresh.release(lock, LOCK)
    return True


def refresh_sec(now: datetime) -> bool:
    """Vuelve a pedir la SEC si hace horas de la última vez. La primera la hace el arranque."""
    if sec.contact() is None:
        return False
    with Session(engine()) as session:
        last = session.scalar(select(func.max(SecRun.created_at)))
    return last is not None and now - last > SEC_EVERY and sec.start() is not None


def refresh_prices() -> bool:
    """Para que los avisos de precio no dependan de tener una pantalla abierta."""
    with Session(engine()) as session:
        metals.keep_fresh(session)
        stream.keep_open()
        return prices.keep_fresh(session)


def start() -> threading.Event:
    """Revisa cada minuto mientras la aplicación está encendida. El evento devuelto la para."""
    stop = threading.Event()

    def work() -> None:
        while not stop.wait(EVERY):
            for task in (
                lambda: refresh_sec(datetime.now(UTC)), refresh_prices,
                closes.keep_fresh, wires.keep_fresh, videos.tidy, check_all,
            ):
                try:
                    task()
                except (SQLAlchemyError, httpx.HTTPError, OSError) as exc:
                    log.error("Alertas sin revisar: %s", _message(exc))

    threading.Thread(target=work, daemon=True, name="alertas").start()
    return stop


# --- Lo que leen las pantallas -----------------------------------------------------------------


def unread(session: Session, user: User) -> int:
    return session.scalar(
        select(func.count()).select_from(Alert)
        .where(Alert.user_id == user.id, Alert.read_at.is_(None))
    ) or 0


def latest(session: Session, user: User, kind: str = "", limit: int = KEEP) -> list[Alert]:
    query = select(Alert).where(Alert.user_id == user.id)
    if kind:
        query = query.where(Alert.kind == kind)
    return list(session.scalars(query.order_by(Alert.id.desc()).limit(limit)))


def new(session: Session, user: User, limit: int = 3) -> list[Alert]:
    return list(session.scalars(
        select(Alert).where(Alert.user_id == user.id, Alert.read_at.is_(None))
        .order_by(Alert.id.desc()).limit(limit)
    ))


def read_all(session: Session, user: User, until: int) -> None:
    """Hasta el último que se enseñó: uno que haya llegado después sigue sin leer."""
    session.execute(
        update(Alert).where(
            Alert.user_id == user.id, Alert.read_at.is_(None), Alert.id <= until
        ).values(read_at=datetime.now(UTC))
    )


@dataclass
class Text:
    title: str
    detail: str
    tone: str = ""  # up, down o warn
    link: str = ""  # dónde comprobarlo


def num(value: str | Decimal | None, decimals: int = 2) -> str:
    text = f"{Decimal(value or 0):,.{decimals}f}".translate(str.maketrans(",.", ".,"))
    return i18n.number(text).replace("-", "−")


def short(value: str | Decimal | None, decimals: int = 3) -> str:
    """Un límite, sin ceros de relleno."""
    text = num(value, decimals)
    mark = i18n.number(",")
    return text.rstrip("0").rstrip(mark) if mark in text else text


def _day(value: str) -> str:
    return i18n.day(date.fromisoformat(value))


def _big(value: str) -> str:
    size = abs(Decimal(value))
    if size >= 1_000_000:
        return f"{short(size / 1_000_000, 1)} {i18n.tr('millones')}"
    return num(size, 0)


def tell(alert: Alert) -> Text:
    """El aviso en palabras. Nunca lleva importes ni títulos de la cartera, solo porcentajes.

    Las frases salen en español y las traduce la pantalla; los números, ya en el idioma de hoy.
    """
    return {
        LEVEL: _tell_level, MOVE: _tell_move, INSIDER: _tell_insider, NEWS: _tell_news,
        CASH: _tell_cash, WEIGHT: _tell_weight, SEARCH: _tell_search,
    }[alert.kind](alert, alert.facts, alert.facts["name"])


def _now(f: dict) -> str:
    price = f"{num(f['price'], f['decimals'])} {f['unit']}".strip()
    return f"{f['where']}. Último precio: {price}." if f["where"] else f"Último precio: {price}."


def _tell_level(alert: Alert, f: dict, name: str) -> Text:
    level = f"{short(f['level'])} {f['unit']}".strip()
    if f.get("split"):
        return Text(
            f"{name}: revisa tu nivel de {level}",
            _now(f) + " Ha habido un desdoblamiento o una agrupación, así que ese nivel ya no "
            "sirve y la regla se ha apagado.", "warn",
        )
    if f["side"] == ABOVE:
        return Text(f"{name} sube hasta tu nivel de {level}", _now(f), "up")
    return Text(f"{name} baja hasta tu nivel de {level}", _now(f), "down")


def _tell_move(alert: Alert, f: dict, name: str) -> Text:
    size = num(abs(Decimal(f["change"])) * 100, 1)
    detail = _now(f) + (
        f" Se compara con el cierre del {_day(f['before'])}." if f["before"]
        else " Se compara con el cierre anterior."
    )
    if Decimal(f["change"]) > 0:
        return Text(f"{name} sube un {size} %", detail, "up")
    return Text(f"{name} baja un {size} %", detail, "down")


def _tell_insider(alert: Alert, f: dict, name: str) -> Text:
    who = f"{f['person']} ({f['role']})" if f["role"] else f["person"]
    detail = (
        f"{who}: {short(f['shares'], 0)} acciones, última operación del {_day(f['traded'])}. "
        "El importe suele estar en dólares de EE. UU."
    )
    if f["side"] == BUY:
        return Text(
            f"{name}: un insider compra acciones por {_big(f['value'])}", detail, "up", f["link"]
        )
    return Text(
        f"{name}: un insider vende acciones por {_big(f['value'])}",
        detail + " Se vende por muchos motivos.", "", f["link"],
    )


NOTES = {
    "problema": ("Parece anunciar un problema. Clasificada solo por el titular.", "down"),
    "dinero": ("Parece anunciar una ampliación de capital o deuda convertible. Clasificada solo "
               "por el titular.", "warn"),
    "hito": ("Parece anunciar un avance del proyecto. Clasificada solo por el titular.", "up"),
}


def _tell_news(alert: Alert, f: dict, name: str) -> Text:
    detail, tone = NOTES.get(f["topic"], ("", ""))
    return Text(
        f"Nota de {name}: {f['title']}" if f["title"]
        else f"Nota de {name}, sin titular reconocido", detail, tone, f["link"],
    )


def _tell_cash(alert: Alert, f: dict, name: str) -> Text:
    months, day = f["months"], i18n.day(alert.day)
    title = (
        f"{name}: caja para menos de un mes" if months < 1
        else f"{name}: caja para un mes" if months == 1
        else f"{name}: caja para unos {months} meses"
    )
    cash, pace, unit = _big(f["cash"]), _big(f["pace"]), f["unit"]
    detail = (
        f"El {day} tenía {cash} de {unit}. Gastaba {pace} al año, contando lo invertido en minas."
        if f["invested"] else
        f"El {day} tenía {cash} de {unit}. Gastaba {pace} al año, sin contar lo invertido en minas."
    )
    return Text(
        title, detail + " No ve préstamos ni ampliaciones posteriores.", "warn", f["link"]
    )


def _tell_weight(alert: Alert, f: dict, name: str) -> Text:
    weight = num(Decimal(f["weight"]) * 100, 1)
    title = {
        "metal": f"Tus valores de {name} pesan un {weight} % de tu cartera",
        "pais": f"Las compañías con proyectos en {name} pesan un {weight} % de tu cartera",
    }.get(f["group"], f"{name} pesa un {weight} % de tu cartera")
    detail = f"Tu límite es el {short(f['limit'])} %."
    if f["shared"]:
        detail += " Cuenta enteras las que lo combinan con otros."
    if f["unpriced"]:
        detail += f" Hay valores sin precio ({f['unpriced']}), así que el peso real será menor."
    return Text(title, detail, "warn")


def _tell_search(alert: Alert, f: dict, name: str) -> Text:
    who, more = ", ".join(f["names"]), f["more"]
    if more:
        title = f"{who} y {more} más entran en tu búsqueda «{name}»"
    elif len(f["names"]) == 1:
        title = f"{who} entra en tu búsqueda «{name}»"
    else:
        title = f"{who} entran en tu búsqueda «{name}»"
    return Text(
        title, "Puede ser por la compañía o porque ha llegado un dato que faltaba.", "", f["link"]
    )


def explain(rule: AlertRule, name: str) -> str:
    """La regla en una frase. `name`: el de su objetivo, si tiene uno."""
    limit = short(rule.threshold)
    if rule.kind == LEVEL:
        return f"{name} sube hasta {limit}" if rule.side == ABOVE else f"{name} baja hasta {limit}"
    if rule.kind == MOVE:
        return (
            f"{name} se mueve un {limit} % o más frente al cierre anterior" if name
            else f"Una de tus compañías se mueve un {limit} % o más frente al cierre anterior"
        )
    if rule.kind == INSIDER:
        return (
            f"Un insider compra por {limit} o más" if rule.side == BUY
            else f"Un insider vende por {limit} o más"
        )
    if rule.kind == NEWS:
        return "Una de tus compañías publica una nota de prensa"
    if rule.kind == CASH:
        return f"A una de tus compañías le queda caja para menos de {limit} meses"
    if rule.kind == SEARCH:
        return "Una compañía empieza a cumplir una búsqueda guardada del screener"
    return (
        f"Lo relacionado con {name} pesa un {limit} % o más de tu cartera" if name
        else f"Una compañía pesa un {limit} % o más de tu cartera"
    )


def target_name(world: World, target: str) -> str:
    if target.startswith(tuple(GROUPS)):
        return target.partition(":")[2]
    if not target:
        return ""
    quote = world.quote(target)
    if quote:
        return f"{quote.name} ({quote.where}, {quote.unit})" if quote.where else quote.name
    inst = world.instrument(target)
    if inst:
        return inst.name or inst.symbol
    if target.startswith(SERIES) and (series := market.SERIES.get(target.removeprefix(SERIES))):
        return series.name
    company = companies.catalog().get(target.removeprefix(QUOTE).rpartition(":")[0])
    return company.name if company else "Un valor sin datos"


def coverage(world: World) -> dict[str, str]:
    """Por qué un tipo de alerta puede no saltar, según lo que hay descargado."""
    session, total = world.session, len(world.names)
    saved = session.scalar(select(func.count(Screen.id)).where(Screen.user_id == world.user.id))
    searches = {SEARCH: "" if saved else "Todavía no has guardado ninguna búsqueda."}
    if not total:
        nothing = "No tienes compañías en cartera ni en seguimiento."
        return searches | dict.fromkeys((MOVE, INSIDER, NEWS, CASH, WEIGHT), nothing)
    fresh = {
        q.subject for q in world.quotes
        if q.before and (world.today - q.day).days <= RECENT
        and (q.before_on is None or (q.day - q.before_on).days <= APART)
    }
    out = searches | {
        MOVE: f"Hay precios de dos sesiones recientes de {len(fresh)} de {total} compañías."
    }
    state = sec.status(session)
    if not state["last"]:
        off = "Todavía no se ha descargado nada." if state["configured"] else (
            "Apagada: falta el correo de contacto de la SEC.")
        return out | dict.fromkeys((INSIDER, NEWS, CASH), off)
    covered = sum(sec.covered(session, key) for key in world.names)
    readable = sum(
        a.months is not None or (a.pace is not None and a.cash is not None)
        for a in session.scalars(
            select(SecAccounts).where(SecAccounts.company_key.in_(world.names))
        ) if a.cash_on and (world.today - a.cash_on).days <= ideas.OLD_CASH
    )
    documents = f"La SEC cubre {covered} de {total} compañías."
    return out | {
        INSIDER: documents, NEWS: documents,
        CASH: f"Hay cuentas recientes que se pueden leer de {readable} de {total} compañías.",
    }
