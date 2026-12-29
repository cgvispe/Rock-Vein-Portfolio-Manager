"""Evolución de la cartera y ficha de cada compañía, con lo que ya hay guardado.

Los valores pasados solo se conocen en las fechas de los informes: entre dos informes no se
inventa nada. Si a una cifra le falta un precio, un tipo de cambio o una operación, no se da.
"""

from bisect import bisect_right
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import fx, technical, tickers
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
from .portfolio import ZERO, Portfolio, Row, build_holding, coverage, labels

# Días hacia atrás y margen: si no hay un informe en ese margen, el periodo no se ofrece.
PERIODS = {
    "1M": ("1 mes", 30, 15), "3M": ("3 meses", 91, 30), "1A": ("1 año", 365, 45),
}
YEAR = "YTD"
ALL = "Todo"
# El año empieza en el último informe del anterior; si no hay ninguno así de cerca, no se ofrece.
YEAR_SLACK = 10
# Si entre dos informes pasan más días y entra o sale más de esta parte de la cartera, no se sabe
# cuánto rindió cada tramo.
MAX_GAP = 10
LARGE_FLOW = Decimal("0.1")
LABELS = {"Metal": "metal", "País del proyecto": "country", "Fase": "stage", "Divisa": "currency"}
# Un precio más viejo que esto no representa el valor de ese día.
MAX_PRICE_AGE = timedelta(days=10)
SAME = Decimal("0.0001")
# No son entradas ni salidas de dinero de una cuenta manual, que no lleva saldo.
NOT_FLOWS = {"deposit", "withdrawal", "fx", "split"}


def _last(series: list[tuple[date, Decimal]], on: date) -> tuple[date, Decimal] | None:
    i = bisect_right(series, on, key=lambda p: p[0])
    return series[i - 1] if i else None


@dataclass
class Move:
    """Lo que un valor ha aportado en un periodo, con ventas, dividendos y divisa."""

    instrument: Instrument
    amount: Decimal


@dataclass
class Period:
    key: str
    label: str
    since: date | None  # None: desde la primera operación
    until: date
    moves: list[Move] = field(default_factory=list)
    unknown: list[Instrument] = field(default_factory=list)
    # Variación del precio de cada valor, en su divisa.
    changes: dict[int, Decimal] = field(default_factory=dict)
    change: Decimal | None = None
    flows: Decimal | None = None
    # Rentabilidad del periodo: ponderada por tiempo o, si faltan informes, la de tu dinero.
    time_weighted: Decimal | None = None
    money_weighted: Decimal | None = None

    @property
    def result(self) -> Decimal | None:
        return None if self.change is None or self.flows is None else self.change - self.flows


class Book:
    """Todo lo del usuario, leído de una vez: calcular cien fechas no hace cien consultas."""

    def __init__(self, session: Session, user: User):
        self.base = user.base_currency
        self.accounts = list(session.scalars(select(Account).where(Account.user_id == user.id)))
        ids = [a.id for a in self.accounts]
        self.instruments = {
            i.id: i
            for i in session.scalars(select(Instrument).where(Instrument.user_id == user.id))
        }
        self.entries: dict[int, list[Entry]] = defaultdict(list)
        self._own: dict[tuple[int, int], list[Entry]] = defaultdict(list)
        for e in session.scalars(
            select(Entry)
            .where(Entry.account_id.in_(ids), Entry.voided_at.is_(None))
            .order_by(Entry.trade_date, Entry.id)
        ):
            self.entries[e.account_id].append(e)
            if e.instrument_id is not None:
                self._own[e.account_id, e.instrument_id].append(e)
        self.reports: dict[int, list[date]] = defaultdict(list)
        self.without_cash: set[tuple[int, date]] = set()
        for r in session.scalars(
            select(BrokerReport)
            .where(BrokerReport.account_id.in_(ids))
            .order_by(BrokerReport.report_date)
        ):
            self.reports[r.account_id].append(r.report_date)
            if not r.has_cash:
                self.without_cash.add((r.account_id, r.report_date))
        self.positions: dict[tuple[int, date], dict[int, Decimal]] = defaultdict(dict)
        # Si la consulta Flex separa por días hay miles de filas: se leen sin crear objetos.
        for account_id, day, instrument_id, quantity in session.execute(
            select(
                BrokerPosition.account_id, BrokerPosition.report_date,
                BrokerPosition.instrument_id, BrokerPosition.quantity,
            ).where(BrokerPosition.account_id.in_(ids))
        ):
            self.positions[account_id, day][instrument_id] = quantity
        self.cash: dict[tuple[int, date], dict[str, Decimal]] = defaultdict(dict)
        for bc in session.scalars(select(BrokerCash).where(BrokerCash.account_id.in_(ids))):
            self.cash[bc.account_id, bc.report_date][bc.currency] = bc.amount
        self.covered = {
            a.id: period[0]
            for a in self.accounts
            if a.kind == "ibkr" and (period := coverage(session, a))
        }
        self.closes: dict[int, list[tuple[date, Decimal]]] = defaultdict(list)
        for instrument_id, day, close in session.execute(
            select(Price.instrument_id, Price.price_date, Price.close)
            .where(Price.instrument_id.in_(self.instruments)).order_by(Price.price_date)
        ):
            self.closes[instrument_id].append((day, close))
        self.prices = {k: self._with_trades(k) for k in self.instruments}
        self._rates = fx.Rates(session)
        self._splits: dict[int, list[tuple[date, Decimal]]] = {}
        self._series: dict[int, list[tuple[date, Decimal]]] = {}
        self._flows: list[tuple[date, Decimal | None]] | None = None

    def _with_trades(self, instrument_id: int) -> list[tuple[date, Decimal]]:
        """Cierres de los informes y, los días sin cierre, el precio de una operación propia."""
        known = {
            e.trade_date: e.price
            for e in self.of(instrument_id)
            if e.kind in ("buy", "sell") and e.price and e.price > 0
        }
        known.update(self.closes[instrument_id])
        return sorted(known.items())

    def of(self, instrument_id: int) -> list[Entry]:
        return [e for a in self.entries for e in self._own.get((a, instrument_id), ())]

    def rate(self, currency: str, on: date) -> Decimal | None:
        return self._rates(currency, self.base, on)

    def in_base(self, amount: Decimal, currency: str, on: date) -> Decimal | None:
        if not amount:
            return ZERO
        rate = self.rate(currency, on)
        return None if rate is None else amount * rate

    def value(self, instrument_id: int, quantity: Decimal, on: date) -> Decimal | None:
        """Valor de unos títulos ese día, en la divisa base."""
        if not quantity:
            return ZERO
        inst = self.instruments[instrument_id]
        price = _last(self.prices[instrument_id], on)
        # Los fondos y las participaciones privadas se valoran pocas veces al año.
        if price is None or (inst.asset_class == "STK" and on - price[0] > MAX_PRICE_AGE):
            return None
        return self.in_base(quantity * price[1] * inst.multiplier, inst.currency, on)

    def report(self, account: Account, on: date) -> date | None:
        dates = self.reports[account.id]
        i = bisect_right(dates, on)
        return dates[i - 1] if i else None

    def held(self, account: Account, on: date) -> dict[int, Decimal]:
        if account.kind == "ibkr":
            day = self.report(account, on)
            return dict(self.positions.get((account.id, day), {})) if day else {}
        out: dict[int, Decimal] = defaultdict(lambda: ZERO)
        for e in self.entries[account.id]:
            if e.trade_date <= on and e.instrument_id is not None:
                out[e.instrument_id] += e.quantity
        return {k: v for k, v in out.items() if v}

    def total(self, on: date) -> Decimal | None:
        """Valor de la cartera ese día, o None si falta algo que hoy sí se sabe valorar."""
        total = ZERO
        for account in self.accounts:
            for inst_id, quantity in self.held(account, on).items():
                if not self.prices[inst_id]:
                    continue  # nunca ha tenido precio: tampoco está en el total de hoy
                value = self.value(inst_id, quantity, on)
                if value is None:
                    return None
                total += value
            day = self.report(account, on) if account.kind == "ibkr" else None
            if day is None:
                continue
            if (account.id, day) in self.without_cash:
                return None
            for currency, amount in self.cash.get((account.id, day), {}).items():
                value = self.in_base(amount, currency, on)
                if value is None:
                    return None
                total += value
        return total

    def dates(self) -> list[date]:
        """Fechas con datos de todas las cuentas de Interactive Brokers."""
        firsts = [dates[0] for dates in self.reports.values() if dates]
        if firsts:
            return sorted({d for dates in self.reports.values() for d in dates if d >= max(firsts)})
        return sorted({d for k in self.instruments for d, _ in self.closes[k]})

    def _ratios(self, instrument_id: int) -> list[tuple[date, Decimal]]:
        """Fecha y proporción de cada desdoblamiento."""
        if instrument_id not in self._splits:
            out: list[tuple[date, Decimal]] = []
            for account_id in self.entries:
                mine = self._own.get((account_id, instrument_id), [])
                if not any(e.kind == "split" for e in mine):
                    continue
                held = ZERO
                for e in mine:
                    if e.kind == "split" and held > 0 and held + e.quantity > 0:
                        out.append((e.trade_date, (held + e.quantity) / held))
                    held += e.quantity
                break  # el desdoblamiento es el mismo en todas las cuentas
            self._splits[instrument_id] = out
        return self._splits[instrument_id]

    def split_factor(self, instrument_id: int, on: date) -> Decimal:
        """Por cuánto se dividió el precio desde ese día, para comparar precios de antes."""
        factor = Decimal(1)
        for day, ratio in self._ratios(instrument_id):
            if day > on:
                factor *= ratio
        return factor

    def complete(self, instrument_id: int) -> bool:
        """Si las operaciones guardadas explican los títulos que hay."""
        return all(
            abs(
                sum((e.quantity for e in self._own.get((a.id, instrument_id), ())
                     if e.trade_date <= day), ZERO)
                - self.held(a, day).get(instrument_id, ZERO)
            ) <= SAME
            for a in self.accounts
            if (day := self.report(a, date.max) if a.kind == "ibkr" else date.max)
        )

    def series(self, instrument_id: int) -> list[tuple[date, Decimal]]:
        """Precios comparables entre sí, corregidos por desdoblamientos."""
        if instrument_id not in self._series:
            self._series[instrument_id] = self._comparable(instrument_id)
        return self._series[instrument_id]

    def _comparable(self, instrument_id: int) -> list[tuple[date, Decimal]]:
        prices = self.prices[instrument_id]
        splits = [e.trade_date for e in self.of(instrument_id) if e.kind == "split"]
        if not splits:
            return prices
        if not self.complete(instrument_id):
            # Sin todas las operaciones no se sabe la proporción: solo valen los precios de después.
            return [(d, p) for d, p in prices if d > max(splits)]
        return [(d, p / self.split_factor(instrument_id, d)) for d, p in prices]

    def contribution(self, instrument_id: int, since: date | None, until: date) -> Decimal | None:
        """Valor final − valor inicial + lo cobrado − lo pagado. None si falta algún dato."""
        out = ZERO
        for account in self.accounts:
            before = self.held(account, since).get(instrument_id, ZERO) if since else ZERO
            after = self.held(account, until).get(instrument_id, ZERO)
            moved = [
                e for e in self._own.get((account.id, instrument_id), ())
                if (since is None or e.trade_date > since) and e.trade_date <= until
            ]
            if abs(before + sum((e.quantity for e in moved), ZERO) - after) > SAME:
                return None  # faltan operaciones: el resultado saldría inflado
            start = self.value(instrument_id, before, since) if since else ZERO
            end = self.value(instrument_id, after, until)
            if start is None or end is None:
                return None
            out += end - start
            for e in moved:
                if e.kind == "corporate" and e.quantity and not e.amount:
                    return None  # un canje: no se sabe qué parte del valor cambia de compañía
                cash = self.in_base(e.amount, e.currency, e.trade_date)
                # Los títulos traspasados entran con el valor de ese día, no como ganancia.
                stock = (
                    self.value(instrument_id, e.quantity, e.trade_date)
                    if e.kind == "transfer" else ZERO
                )
                if cash is None or stock is None:
                    return None
                out += cash - stock
        return out

    def _daily_flows(self) -> list[tuple[date, Decimal | None]]:
        """Lo que entra menos lo que sale cada día, o None si ese día no se puede valorar."""
        if self._flows is not None:
            return self._flows
        days: dict[date, Decimal | None] = {}
        for account in self.accounts:
            broker = account.kind == "ibkr"
            for e in self.entries[account.id]:
                stock: Decimal | None = ZERO
                if e.kind == "transfer" and e.instrument_id is not None:
                    stock = self.value(e.instrument_id, e.quantity, e.trade_date)
                if broker:
                    amount = e.amount if e.kind in ("deposit", "withdrawal", "transfer") else ZERO
                elif e.kind in NOT_FLOWS:
                    amount = ZERO
                else:
                    # Sin saldo en la cuenta, una compra es dinero que entra en la cartera.
                    amount = -e.amount
                cash = self.in_base(amount, e.currency, e.trade_date)
                before = days.get(e.trade_date, ZERO)
                if cash is None or stock is None or before is None:
                    days[e.trade_date] = None
                elif cash + stock:
                    days[e.trade_date] = before + cash + stock
        self._flows = sorted(days.items())
        return self._flows

    def flow_days(self, since: date, until: date) -> list[tuple[date, Decimal]] | None:
        """Entradas y salidas de un periodo, sin contar el primer día. None si falta alguna."""
        for account in self.accounts:
            if account.kind == "ibkr" and (
                self.covered.get(account.id, date.max) > since + timedelta(days=5)
            ):
                return None
        daily = self._daily_flows()
        first, last = (bisect_right(daily, d, key=lambda f: f[0]) for d in (since, until))
        out = [(d, f) for d, f in daily[first:last] if f is not None]
        return out if len(out) == last - first else None

    def flows(self, since: date, until: date) -> Decimal | None:
        """Dinero y títulos que han entrado en la cartera, menos los que han salido."""
        days = self.flow_days(since, until)
        return None if days is None else sum((f for _, f in days), ZERO)


@dataclass
class Panel:
    points: list[tuple[date, Decimal]]
    skipped: int
    periods: dict[str, Period]
    # Valor de 1 invertido al principio, sin que cuenten aportaciones ni retiradas.
    index: list[tuple[date, Decimal]] = field(default_factory=list)


def _price_change(book: Book, instrument_id: int, since: date, until: date) -> Decimal | None:
    series = book.series(instrument_id)
    first, last = _last(series, since), _last(series, until)
    if not first or not last or since - first[0] > MAX_PRICE_AGE or not first[1]:
        return None
    return last[1] / first[1] - 1 if last[0] > first[0] else None


def _share(day: date, flow: Decimal, since: date, until: date) -> Decimal:
    """Parte del periodo que ha estado dentro ese dinero: entra al abrir y sale al cerrar."""
    inside = (until - day).days + (1 if flow > 0 else 0)
    return Decimal(inside) / (until - since).days


def _growth(
    start: tuple[date, Decimal], end: tuple[date, Decimal], flows: list[tuple[date, Decimal]] | None
) -> Decimal | None:
    """Por cuánto se multiplica el dinero entre dos informes seguidos (Dietz modificado)."""
    if flows is None or start[1] <= 0:
        return None
    moved = sum((abs(f) for _, f in flows), ZERO)
    if (end[0] - start[0]).days > MAX_GAP and moved > start[1] * LARGE_FLOW:
        return None
    invested = start[1] + sum((f * _share(d, f, start[0], end[0]) for d, f in flows), ZERO)
    if invested <= 0:
        return None
    growth = 1 + (end[1] - start[1] - sum((f for _, f in flows), ZERO)) / invested
    return growth if growth > 0 else None


def _index(book: Book, points: list[tuple[date, Decimal]]) -> list[tuple[date, Decimal]]:
    """Rentabilidad ponderada por tiempo, desde la fecha más antigua sin ningún hueco."""
    growths: list[Decimal] = []
    for i in range(len(points) - 1, 0, -1):
        flows = book.flow_days(points[i - 1][0], points[i][0])
        growth = _growth(points[i - 1], points[i], flows)
        if growth is None:
            break
        growths.append(growth)
    if not growths:
        return []
    known = points[-len(growths) - 1:]
    out = [(known[0][0], Decimal(1))]
    for (day, _), growth in zip(known[1:], reversed(growths), strict=True):
        out.append((day, out[-1][1] * growth))
    return out


def _own_return(
    start: tuple[date, Decimal], end: tuple[date, Decimal], flows: list[tuple[date, Decimal]] | None
) -> Decimal | None:
    """TIR del periodo, sin anualizar. None si no hay una única solución."""
    if flows is None or start[1] <= 0 or end[1] <= 0:
        return None
    parts = [(float(start[1]), 1.0)]
    parts += [(float(f), float(_share(d, f, start[0], end[0]))) for d, f in flows]

    def excess(growth: float) -> float:
        return sum(amount * growth ** share for amount, share in parts) - float(end[1])

    grid = [1.1 ** k for k in range(-60, 61)]
    signs = [excess(g) > 0 for g in grid]
    changes = [i for i in range(1, len(grid)) if signs[i] != signs[i - 1]]
    if len(changes) != 1:
        return None
    low, high = grid[changes[0] - 1], grid[changes[0]]
    for _ in range(60):
        middle = (low + high) / 2
        if (excess(middle) > 0) == signs[changes[0]]:
            high = middle
        else:
            low = middle
    return Decimal(str(round(high - 1, 8)))


def _returns(
    book: Book, out: Period, start: tuple[date, Decimal], end: tuple[date, Decimal],
    index: list[tuple[date, Decimal]],
) -> None:
    flows = book.flow_days(start[0], end[0])
    out.change = end[1] - start[1]
    out.flows = None if flows is None else sum((f for _, f in flows), ZERO)
    known = dict(index)
    if start[0] in known:
        out.time_weighted = known[end[0]] / known[start[0]] - 1
    else:
        out.money_weighted = _own_return(start, end, flows)


def _period(
    book: Book, key: str, label: str, start: tuple[date, Decimal] | None, end: date,
) -> Period:
    since = start[0] if start else None
    out = Period(key, label, since, end)
    for inst_id, inst in book.instruments.items():
        amount = book.contribution(inst_id, since, end)
        if amount is None:
            out.unknown.append(inst)
        elif amount:
            out.moves.append(Move(inst, amount))
        change = _price_change(book, inst_id, since, end) if since else None
        if change is not None:
            out.changes[inst_id] = change
    out.moves.sort(key=lambda m: -m.amount)
    return out


def build(book: Book, current: Portfolio) -> Panel:
    points: list[tuple[date, Decimal]] = []
    dates = book.dates()
    for day in dates:
        value = book.total(day)
        if value is not None:
            points.append((day, value))
    periods: dict[str, Period] = {}
    if not dates:
        return Panel(points, 0, periods)
    end = dates[-1]
    last = points[-1] if points and points[-1][0] == end else None
    index = _index(book, points) if last else []
    targets = {
        k: (label, end - timedelta(days=n), slack) for k, (label, n, slack) in PERIODS.items()
    }
    targets[YEAR] = (YEAR, date(end.year - 1, 12, 31), YEAR_SLACK)
    for key, (label, target, slack) in targets.items():
        start = min(points[:-1], key=lambda p: abs(p[0] - target), default=None)
        if start and abs((target - start[0]).days) <= slack:
            periods[key] = _period(book, key, label, start, end)
            if last:
                _returns(book, periods[key], start, last, index)
    whole = _period(book, ALL, ALL, None, end)
    if len(points) > 1 and last:
        _returns(book, whole, points[0], last, index)
    for row in current.rows:
        if row.gain_pct is not None:
            whole.changes[row.instrument.id] = row.gain_pct
    periods[ALL] = whole
    return Panel(points, len(dates) - len(points), periods, index)


@dataclass
class Position:
    """Un valor sumando todas las cuentas en las que está."""

    instrument: Instrument
    rows: list[Row]

    def _sum(self, values: Iterable[Decimal | None]) -> Decimal | None:
        out = ZERO
        for v in values:
            if v is None:
                return None
            out += v
        return out

    @property
    def quantity(self) -> Decimal:
        return sum((r.quantity for r in self.rows), ZERO)

    @property
    def cost(self) -> Decimal | None:
        return self._sum(r.cost for r in self.rows)

    @property
    def value(self) -> Decimal | None:
        return self._sum(r.value for r in self.rows)

    @property
    def value_base(self) -> Decimal | None:
        return self._sum(r.value_base for r in self.rows)

    @property
    def weight(self) -> Decimal | None:
        return self._sum(r.weight for r in self.rows)

    @property
    def gain(self) -> Decimal | None:
        return None if self.value is None or self.cost is None else self.value - self.cost

    @property
    def gain_pct(self) -> Decimal | None:
        return self.gain / abs(self.cost) if self.gain is not None and self.cost else None

    @property
    def average(self) -> Decimal | None:
        units = self.quantity * self.instrument.multiplier
        return self.cost / units if self.cost is not None and units else None

    @property
    def name(self) -> str:
        profile = self.rows[0].profile if self.rows else None
        if profile and profile.company:
            return profile.company.name
        return self.instrument.name or self.instrument.symbol


def positions(current: Portfolio) -> list[Position]:
    grouped: dict[int, Position] = {}
    for row in current.rows:
        grouped.setdefault(row.instrument.id, Position(row.instrument, [])).rows.append(row)
    return sorted(grouped.values(), key=lambda p: -(p.value_base or ZERO))


@dataclass
class Breakdown:
    """De dónde sale el resultado de una compañía, en la divisa base."""

    total: Decimal | None = None
    dividends: Decimal | None = None
    sales: Decimal | None = None
    price: Decimal | None = None
    currency: Decimal | None = None


def breakdown(book: Book, instrument: Instrument, today: date) -> Breakdown:
    out = Breakdown()
    dates = book.dates()
    until = dates[-1] if dates else today
    entries = book.of(instrument.id)
    paid = [
        book.in_base(e.amount, e.currency, e.trade_date)
        for e in entries if e.kind in ("dividend", "withholding") and e.trade_date <= until
    ]
    if None not in paid:
        out.dividends = sum((p for p in paid if p is not None), ZERO)
    out.total = book.contribution(instrument.id, None, until)
    rate, price = book.rate(instrument.currency, until), _last(book.prices[instrument.id], until)
    if out.total is None or out.dividends is None or rate is None:
        return out
    then = now = value = ZERO
    for account in book.accounts:
        holding = build_holding([
            e for e in book.entries[account.id]
            if e.instrument_id == instrument.id and e.trade_date <= until
        ])
        if not holding.quantity:
            continue
        if holding.cost is None or price is None:
            return out
        for lot in holding.lots:
            bought = book.rate(instrument.currency, lot.day)
            if bought is None or lot.cost is None:
                return out
            then += lot.cost * bought
            now += lot.cost * rate
        value += holding.quantity * price[1] * instrument.multiplier * rate
    cent = Decimal("0.01")
    out.price, out.currency = (value - now).quantize(cent), (now - then).quantize(cent)
    out.sales = (out.total - out.dividends - (value - then)).quantize(cent)
    return out


def payload(
    book: Book, panel: Panel, current: Portfolio, held: list[Position], hidden: bool = False
) -> dict:
    """Lo que dibuja panel.js. Viaja dentro de la propia página, no a ningún otro sitio.

    Con los importes ocultos no van en la página, ni siquiera en su código: solo el signo, los
    pesos y la forma de la línea, llevada a una escala de 0 a 1.
    """
    def number(value: Decimal | None) -> float | None:
        return None if value is None else float(value)

    def money(value: Decimal | None) -> float | None:
        if hidden and value is not None:
            return 0.0 if abs(value) < 1 else 1.0 if value > 0 else -1.0
        return number(value)

    def points() -> list[list]:
        values = [v for _, v in panel.points]
        if not hidden or not values:
            return [[d.isoformat(), number(v)] for d, v in panel.points]
        low, size = min(values), max(values) - min(values)
        return [
            [d.isoformat(), round(float((v - low) / size), 3) if size else 0.5]
            for d, v in panel.points
        ]

    def moves(p: Period) -> list[dict]:
        top = max((abs(m.amount) for m in p.moves), default=ZERO) if hidden else Decimal(1)
        return [
            {"id": m.instrument.id, "amount": number(m.amount / top),
             "name": names.get(m.instrument.id) or m.instrument.name or m.instrument.symbol,
             "ticker": tickers.own(m.instrument)}
            for m in p.moves
        ]

    names = {p.instrument.id: p.name for p in held}
    return {
        "base": book.base,
        "hidden": hidden,
        "points": points(),
        "index": [[d.isoformat(), number(v)] for d, v in panel.index],
        "skipped": panel.skipped,
        "periods": {
            key: {
                "since": p.since.isoformat() if p.since else None,
                "until": p.until.isoformat(),
                "change": money(p.change), "flows": money(p.flows), "result": money(p.result),
                "time": number(p.time_weighted), "own": number(p.money_weighted),
                "moves": moves(p),
                "unknown": [i.symbol for i in p.unknown],
                "changes": {str(k): number(v) for k, v in p.changes.items()},
            }
            for key, p in panel.periods.items()
        },
        "companies": [
            {
                "id": p.instrument.id, "name": p.name, "ticker": tickers.own(p.instrument),
                "value": number(p.weight if hidden else p.value_base),
                "weight": number(p.weight),
                "labels": {name: labels(p.rows[0], attr) for name, attr in LABELS.items()},
                "projects": [
                    {"name": x.name, "country": x.country, "stage": x.stage,
                     "metals": list(x.metals)}
                    for x in (p.rows[0].profile.visible if p.rows[0].profile else [])
                ],
            }
            for p in held
        ],
        "groups": {
            name: [
                {"name": e.name, "only": number(e.only_weight), "shared": number(e.shared_weight)}
                for e in items
            ]
            for name, items in current.groups.items()
        },
    }


def company_payload(
    book: Book, instrument: Instrument, average: Decimal | None, hidden: bool = False
) -> dict:
    trades = []
    for e in book.of(instrument.id):
        if e.kind in ("buy", "sell") and e.price:
            factor = book.split_factor(instrument.id, e.trade_date)
            trades.append({
                "day": e.trade_date.isoformat(), "kind": e.kind,
                "quantity": None if hidden else float(abs(e.quantity) * factor),
                "price": float(e.price / factor),
            })
    return {
        "currency": instrument.currency,
        "average": None if average is None else float(average),
        "points": technical.chart([(d, float(p)) for d, p in book.series(instrument.id)]),
        "trades": trades,
    }
