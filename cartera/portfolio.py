"""Cálculo de la cartera: lotes, posiciones, concentración y cuadre con el bróker.

Regla general: lo que no se puede calcular se devuelve como None y se avisa. Un total al que le
falta algo nunca se presenta como completo.
"""

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from . import companies, fx
from .models import (
    Account,
    BrokerCash,
    BrokerPosition,
    BrokerReport,
    Entry,
    Instrument,
    Price,
    User,
)

ZERO = Decimal(0)
STALE_PRICE = timedelta(days=7)
# Los fondos y las participaciones privadas se valoran con mucha menos frecuencia.
STALE_BY_CLASS = {"FUND": timedelta(days=35), "PRIV": timedelta(days=370)}


@dataclass
class Lot:
    day: date
    quantity: Decimal
    cost: Decimal | None


@dataclass
class Holding:
    quantity: Decimal = ZERO
    cost: Decimal | None = ZERO
    lots: list[Lot] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def build_holding(entries: list[Entry]) -> Holding:
    """Aplica los apuntes de un valor por orden, vendiendo primero lo más antiguo."""
    lots: list[Lot] = []
    warnings: list[str] = []
    short = ZERO
    for e in sorted(entries, key=lambda x: (x.trade_date, x.quantity < 0, x.id or 0)):
        held = sum((lot.quantity for lot in lots), ZERO)
        # Si cambia el ISIN, el bróker retira unos títulos y entrega otros: no hay proporción.
        if e.kind == "split" and held > 0 and held + e.quantity > 0:
            ratio = (held + e.quantity) / held
            for lot in lots:
                lot.quantity *= ratio
        elif e.quantity > 0:
            quantity = e.quantity
            cost = -e.amount if e.kind == "buy" else None
            if short < 0:
                used = min(quantity, -short)
                short += used
                if cost is not None:
                    cost -= cost * used / quantity
                quantity -= used
            if quantity:
                lots.append(Lot(e.trade_date, quantity, cost))
        elif e.quantity < 0:
            left = -e.quantity
            while left and lots:
                lot = lots[0]
                used = min(left, lot.quantity)
                if lot.cost is not None:
                    lot.cost -= lot.cost * used / lot.quantity
                lot.quantity -= used
                left -= used
                if not lot.quantity:
                    lots.pop(0)
            if left:
                short -= left
                warnings.append(f"Salida del {e.trade_date} sin compra previa registrada")
    quantity = sum((lot.quantity for lot in lots), ZERO) + short
    known = [lot.cost for lot in lots if lot.cost is not None]
    complete = len(known) == len(lots) and not short
    return Holding(quantity, sum(known, ZERO) if complete else None, lots, warnings)


@dataclass
class Row:
    account: Account
    instrument: Instrument
    quantity: Decimal
    cost: Decimal | None
    price: Decimal | None
    price_date: date | None
    value: Decimal | None = None
    value_base: Decimal | None = None
    weight: Decimal | None = None
    profile: companies.Profile | None = None

    @property
    def metals(self) -> list[str]:
        if self.profile is None:
            return []
        return companies.label(self.instrument, self.profile, "metal").names

    @property
    def gain(self) -> Decimal | None:
        return None if self.value is None or self.cost is None else self.value - self.cost

    @property
    def gain_pct(self) -> Decimal | None:
        return self.gain / abs(self.cost) if self.gain is not None and self.cost else None


@dataclass
class CashRow:
    account: Account
    currency: str
    amount: Decimal
    amount_base: Decimal | None


@dataclass
class Exposure:
    """Peso de una etiqueta (un metal, un país…) en la cartera.

    `only` suma lo que solo tiene esa etiqueta. `shared`, las compañías que la combinan con otras:
    no se sabe qué parte de su valor le toca, así que no se reparte. Los `shared` no suman 100 %.
    """

    name: str
    only: Decimal = ZERO
    shared: Decimal = ZERO
    total: Decimal = ZERO  # de toda la cartera

    @property
    def only_weight(self) -> Decimal:
        return self.only / self.total if self.total > 0 else ZERO

    @property
    def shared_weight(self) -> Decimal:
        return self.shared / self.total if self.total > 0 else ZERO


@dataclass
class Portfolio:
    rows: list[Row]
    cash: list[CashRow]
    total: Decimal
    warnings: list[str]
    groups: dict[str, list[Exposure]]


def _accounts(session: Session, user: User) -> list[Account]:
    return list(
        session.scalars(select(Account).where(Account.user_id == user.id).order_by(Account.name))
    )


def ledger(
    session: Session, account: Account, on: date = date.max
) -> dict[int, Holding]:
    """Lo que hay de cada valor según los apuntes, hasta ese día incluido."""
    grouped: dict[int, list[Entry]] = defaultdict(list)
    for e in session.scalars(
        select(Entry).where(
            Entry.account_id == account.id,
            Entry.trade_date <= on,
            Entry.voided_at.is_(None),
            Entry.instrument_id.is_not(None),
        )
    ):
        assert e.instrument_id is not None
        grouped[e.instrument_id].append(e)
    return {key: build_holding(items) for key, items in grouped.items()}


def last_report(session: Session, account: Account) -> BrokerReport | None:
    return session.scalar(
        select(BrokerReport)
        .where(BrokerReport.account_id == account.id)
        .order_by(BrokerReport.report_date.desc())
        .limit(1)
    )


def coverage(session: Session, account: Account) -> tuple[date, date] | None:
    """Periodo sin huecos, hasta el último informe, del que hay operaciones importadas."""
    start: date | None = None
    end: date | None = None
    for report in session.scalars(
        select(BrokerReport)
        .where(BrokerReport.account_id == account.id, BrokerReport.from_date.is_not(None))
        .order_by(BrokerReport.report_date.desc())
    ):
        assert report.from_date is not None
        if start is None:
            start, end = report.from_date, report.report_date
        # El bróker recorta el periodo a días hábiles: un fin de semana o un puente no es un hueco.
        elif report.report_date >= start - timedelta(days=5):
            start = min(start, report.from_date)
        else:
            break
    return (start, end) if start and end else None


def _price(session: Session, instrument: Instrument, on: date) -> Price | None:
    return session.scalar(
        select(Price)
        .where(Price.instrument_id == instrument.id, Price.price_date <= on)
        .order_by(Price.price_date.desc())
        .limit(1)
    )


def labels(row: Row, attr: str) -> list[str]:
    inst, profile = row.instrument, row.profile
    if attr == "currency":
        return [inst.currency]
    assert profile is not None
    return companies.label(inst, profile, attr).names or [companies.UNKNOWN]


def _group(rows: list[Row], cash: list[CashRow], total: Decimal) -> dict[str, list[Exposure]]:
    out = {}
    for label, attr in (
        ("Metal", "metal"), ("País del proyecto", "country"),
        ("Fase", "stage"), ("Divisa", "currency"),
    ):
        found: dict[str, Exposure] = {}
        for r in rows:
            if r.value_base is None:
                continue
            names = labels(r, attr)
            for name in names:
                item = found.setdefault(name, Exposure(name, total=total))
                if len(names) == 1:
                    item.only += r.value_base
                else:
                    item.shared += r.value_base
        for c in cash:
            if c.amount_base is not None:
                name = c.currency if attr == "currency" else "Efectivo"
                found.setdefault(name, Exposure(name, total=total)).only += c.amount_base
        out[label] = sorted(
            (e for e in found.values() if e.only or e.shared),
            key=lambda e: -(e.only + e.shared),
        )
    return out


def build(session: Session, user: User, today: date) -> Portfolio:
    rows: list[Row] = []
    cash: list[CashRow] = []
    warnings: list[str] = []
    base = user.base_currency

    for account in _accounts(session, user):
        if account.kind == "ibkr":
            report = last_report(session, account)
            if report is None:
                continue
            if today - report.report_date > timedelta(days=5):
                warnings.append(f"{account.name}: el último informe es del {report.report_date}.")
            for bp in session.scalars(
                select(BrokerPosition).where(
                    BrokerPosition.account_id == account.id,
                    BrokerPosition.report_date == report.report_date,
                )
            ):
                inst = session.get_one(Instrument, bp.instrument_id)
                rows.append(Row(account, inst, bp.quantity, bp.cost, None, None))
            if not report.has_cash:
                warnings.append(
                    f"{account.name}: el informe no incluye el efectivo (sección Cash Report)."
                )
            for bc in session.scalars(
                select(BrokerCash).where(
                    BrokerCash.account_id == account.id,
                    BrokerCash.report_date == report.report_date,
                )
            ):
                cash.append(CashRow(account, bc.currency, bc.amount, None))
        else:
            for inst_id, holding in ledger(session, account).items():
                inst = session.get_one(Instrument, inst_id)
                warnings += [f"{account.name}, {inst.symbol}: {w}." for w in holding.warnings]
                if holding.quantity:
                    rows.append(Row(account, inst, holding.quantity, holding.cost, None, None))

    edits = companies.edits(session, user)
    for r in rows:
        r.profile = companies.profile(r.instrument, edits)
        name = r.instrument.symbol
        price = _price(session, r.instrument, today)
        if price is None:
            warnings.append(f"{name}: sin precio. No está sumado en el total.")
            continue
        r.price, r.price_date = price.close, price.price_date
        limit = STALE_BY_CLASS.get(r.instrument.asset_class, STALE_PRICE)
        if today - price.price_date > limit:
            warnings.append(f"{name}: el precio es del {price.price_date}.")
        r.value = r.quantity * price.close * r.instrument.multiplier
        rate = fx.rate(session, r.instrument.currency, base, today)
        if rate is None:
            warnings.append(
                f"{name}: sin cambio reciente de {r.instrument.currency}. No está en el total."
            )
        else:
            r.value_base = r.value * rate
    for c in cash:
        rate = fx.rate(session, c.currency, base, today)
        if rate is None:
            warnings.append(f"Efectivo en {c.currency}: sin cambio reciente. No está en el total.")
        else:
            c.amount_base = c.amount * rate

    total = sum((r.value_base for r in rows if r.value_base is not None), ZERO) + sum(
        (c.amount_base for c in cash if c.amount_base is not None), ZERO
    )
    for r in rows:
        if r.value_base is not None and total > 0:
            r.weight = r.value_base / total
    rows.sort(key=lambda r: -(r.value_base or ZERO))
    pending = session.scalar(
        select(func.count())
        .select_from(Entry)
        .join(Account)
        .where(
            Account.user_id == user.id, Entry.voided_at.is_(None), Entry.review.is_not(None)
        )
    )
    if pending:
        noun = "apunte" if pending == 1 else "apuntes"
        warnings.append(f"Hay {pending} {noun} por revisar en Operaciones.")
    return Portfolio(rows, cash, total, warnings, _group(rows, cash, total))


@dataclass
class Check:
    account: Account
    instrument: Instrument
    ledger: Decimal
    broker: Decimal

    @property
    def ok(self) -> bool:
        return abs(self.ledger - self.broker) < Decimal("0.0001")


def reconcile(session: Session, user: User) -> list[Check]:
    """Compara los títulos que salen de los apuntes con los que declara el bróker."""
    out = []
    instruments = {
        i.id: i for i in session.scalars(select(Instrument).where(Instrument.user_id == user.id))
    }
    for account in _accounts(session, user):
        report = last_report(session, account) if account.kind == "ibkr" else None
        if report is None:
            continue
        declared = {
            bp.instrument_id: bp.quantity
            for bp in session.scalars(
                select(BrokerPosition).where(
                    BrokerPosition.account_id == account.id,
                    BrokerPosition.report_date == report.report_date,
                )
            )
        }
        held = {k: h.quantity for k, h in ledger(session, account).items()}
        for key in declared.keys() | held.keys():
            check = Check(
                account, instruments[key],
                held.get(key, ZERO), declared.get(key, ZERO),
            )
            if check.ledger or check.broker:
                out.append(check)
    return sorted(out, key=lambda c: (c.ok, c.instrument.symbol))


PAGE_SIZE = 200


@dataclass
class EntryFilter:
    symbol: str = ""
    since: date | None = None
    until: date | None = None
    review: bool = False
    page: int = 1
    kinds: tuple[str, ...] = ()


@dataclass
class EntryPage:
    entries: list[Entry]
    total: int
    oldest: date | None
    pages: int


def list_entries(session: Session, user: User, wanted: EntryFilter) -> EntryPage:
    """Una página de apuntes, con el total y el más antiguo de todos los que cumplen el filtro."""
    where = [Account.user_id == user.id]
    if wanted.symbol:
        where.append(Instrument.symbol.icontains(wanted.symbol, autoescape=True))
    if wanted.since:
        where.append(Entry.trade_date >= wanted.since)
    if wanted.until:
        where.append(Entry.trade_date <= wanted.until)
    if wanted.kinds:
        where.append(Entry.kind.in_(wanted.kinds))
    if wanted.review:
        where += [Entry.review.is_not(None), Entry.voided_at.is_(None)]
    total, oldest = session.execute(
        select(func.count(), func.min(Entry.trade_date))
        .select_from(Entry).join(Entry.account).outerjoin(Entry.instrument).where(*where)
    ).one()
    pages = max(1, -(-total // PAGE_SIZE))
    # Al revisar lo que quedaba en la última página, esa página deja de existir.
    wanted.page = min(wanted.page, pages)
    entries = session.scalars(
        select(Entry)
        .join(Entry.account).outerjoin(Entry.instrument).where(*where)
        .options(joinedload(Entry.account), joinedload(Entry.instrument))
        .order_by(Entry.trade_date.desc(), Entry.id.desc())
        .limit(PAGE_SIZE).offset((wanted.page - 1) * PAGE_SIZE)
    )
    return EntryPage(list(entries), total, oldest, pages)
