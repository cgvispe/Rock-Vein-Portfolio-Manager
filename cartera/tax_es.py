"""IRPF de España: ganancias por FIFO, recompras y base del ahorro.

Aquí no hay base de datos: entran operaciones y salen resultados en euros. Las reglas y las
consultas de la Dirección General de Tributos (DGT) en que se apoyan están en docs/fiscalidad.md,
que distingue lo que dice Hacienda de lo que es interpretación de esta aplicación. Lo que cambia en
Navarra y el País Vasco está en `tax_zones`.
"""

from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from decimal import Decimal

from .tax_zones import COMMON, ZONES, Brackets, Zone

ZERO = Decimal(0)
# Restos de dividir títulos en desdoblamientos y agrupaciones.
DUST = Decimal("0.000001")

# Mercados de EE. UU. con decisión de equivalencia (UE) 2017/2320, según la DGT en V0778-25.
US_MARKETS = {"NYSE", "NASDAQ", "AMEX", "ARCA", "BATS", "IEX"}
# Decisión (UE) 2017/2318, del mismo tipo que la de EE. UU. La DGT no se ha pronunciado.
AU_MARKETS = {"ASX", "CXA"}
EU_MARKETS = {"BM", "IBIS", "SBF", "AEB", "ENEXT.BE", "BVME", "BVL", "VSE", "HEX", "CPH"}

CARRY_YEARS = 4

# Unidades de la segunda divisa por una de la primera, o None si no hay tipo.
Rate = Callable[[str, str, date], Decimal | None]
COMMON_ZONE = ZONES[COMMON]


# --- Calendario -------------------------------------------------------------------------------

MARKET_BY_CURRENCY = {"USD": "EE. UU.", "CAD": "Canadá", "GBP": "Reino Unido", "AUD": "Australia"}
OTHER_MARKET = "Unión Europea"


def market(currency: str) -> str:
    return MARKET_BY_CURRENCY.get(currency, OTHER_MARKET)


def _holidays(year: int, where: str) -> set[date]:
    """Festivos de fin de año. Los demás no cambian el ejercicio de una venta."""
    days = [date(year, 1, 1), date(year, 12, 25)]
    if where != "EE. UU.":
        days.append(date(year, 12, 26))
    out: set[date] = set()
    for day in days:
        if where != OTHER_MARKET:
            if where == "EE. UU." and day.weekday() == 5 and day.month == 12:
                day -= timedelta(days=1)
            while day.weekday() > 4 or day in out:
                day += timedelta(days=1)
        out.add(day)
    return out


def is_session(day: date, where: str) -> bool:
    return day.weekday() < 5 and day not in _holidays(day.year, where)


def next_session(day: date, where: str) -> date:
    while not is_session(day, where):
        day += timedelta(days=1)
    return day


def settlement(day: date, where: str) -> date:
    """Fecha estimada en que la venta queda liquidada y anotada."""
    if where in ("EE. UU.", "Canadá"):
        lag = 1 if day >= date(2024, 5, 27) else 2
    else:
        lag = 1 if day >= date(2027, 10, 11) else 2
    for _ in range(lag):
        day = next_session(day + timedelta(days=1), where)
    return day


def last_safe_day(year: int, where: str) -> date:
    """Último día para vender y que la venta se liquide dentro del año."""
    day = date(year, 12, 31)
    while not is_session(day, where) or settlement(day, where).year > year:
        day -= timedelta(days=1)
    return day


def add_months(day: date, months: int) -> date:
    """El mismo día de otro mes, o el último si ese mes es más corto."""
    index = day.year * 12 + day.month - 1 + months
    year, month = index // 12, index % 12 + 1
    following = date(year + month // 12, month % 12 + 1, 1)
    return min(following - timedelta(days=1), date(year, month, 1) + timedelta(days=day.day - 1))


# --- Operaciones ------------------------------------------------------------------------------


@dataclass
class Window:
    months: int
    basis: str
    certain: bool


def window_for(asset_class: str, exchanges: set[str]) -> Window:
    """Plazo de recompra. En la duda, el año, que es el que puede bloquear más pérdidas."""
    if asset_class in ("FUND", "PRIV"):
        return Window(12, "No cotiza en un mercado regulado.", True)
    if exchanges & US_MARKETS:
        return Window(2, "Bolsa de EE. UU. reconocida como equivalente (V0778-25).", True)
    if exchanges & EU_MARKETS:
        return Window(2, "Mercado regulado de la Unión Europea.", True)
    if exchanges & AU_MARKETS:
        return Window(2, "Australia tiene una equivalencia como la de EE. UU.", False)
    return Window(
        12, "Sin criterio publicado para esta bolsa: se aplica el plazo más exigente.", False
    )


@dataclass
class Move:
    """Una operación. `amount` lleva signo y gastos; None si no se conoce el coste."""

    day: date
    kind: str  # buy, sell, split o remove (salida sin venta)
    quantity: Decimal  # siempre con signo
    amount: Decimal | None
    currency: str
    symbol: str
    fees: Decimal = ZERO  # en positivo; ya están dentro de `amount`


@dataclass
class Lot:
    day: date
    quantity: Decimal
    cost: Decimal | None
    currency: str
    fees: Decimal = ZERO
    update: Decimal = Decimal(1)  # coeficiente de actualización aplicado al vender


@dataclass
class Buy:
    day: date
    free: Decimal  # títulos que aún no han bloqueado ninguna pérdida


@dataclass
class Pending:
    quantity: Decimal
    loss: Decimal


@dataclass
class Sale:
    day: date
    settles: date
    symbol: str
    quantity: Decimal
    window: Window
    proceeds: Decimal | None = None
    cost: Decimal | None = None
    gain: Decimal | None = None
    # La misma ganancia convirtiendo compra y venta cada una al cambio de su día.
    gain_by_date: Decimal | None = None
    blocked_quantity: Decimal = ZERO
    blocked: Decimal = ZERO  # pérdida que no computa todavía, en negativo
    released: Decimal = ZERO  # pérdidas aplazadas que computan con esta venta, en negativo
    no_rebuy_until: date | None = None
    problem: str | None = None
    simulated: bool = False
    # Detalle para comprobar el cálculo, en la divisa de la venta.
    currency: str = ""
    amount: Decimal | None = None
    fees: Decimal = ZERO
    native_cost: Decimal | None = None
    used: list[Lot] = field(default_factory=list)
    pending_after: Decimal = ZERO  # aplazado en este valor tras la venta, en negativo

    @property
    def year(self) -> int:
        return self.settles.year

    @property
    def doubtful_year(self) -> bool:
        return self.settles.year != self.day.year

    @property
    def counted(self) -> Decimal | None:
        return None if self.gain is None else self.gain - self.blocked + self.released


@dataclass
class Result:
    sales: list[Sale] = field(default_factory=list)
    lots: list[Lot] = field(default_factory=list)
    pending: Decimal = ZERO
    # Compras que bloquearían pérdida si se vende solo una parte.
    recent_buys: Decimal = ZERO

    @property
    def quantity(self) -> Decimal:
        return sum((lot.quantity for lot in self.lots), ZERO)


def _merge(moves: list[Move]) -> list[Move]:
    """Junta las ejecuciones del mismo día: una orden partida es una sola operación."""
    merged: dict[tuple, Move] = {}
    for index, m in enumerate(moves):
        key: tuple = (m.day, m.kind, m.symbol, m.currency)
        if m.kind not in ("buy", "sell") or m.amount is None:
            key += (index,)
        old = merged.get(key)
        if old is None:
            merged[key] = replace(m)
        else:
            assert old.amount is not None and m.amount is not None
            old.quantity += m.quantity
            old.amount += m.amount
            old.fees += m.fees
    order = {"split": 0, "buy": 1, "remove": 2, "sell": 3}
    return sorted(merged.values(), key=lambda m: (m.day, order[m.kind]))


def _unsplit(moves: list[Move]) -> tuple[list[Move], date | None]:
    """Expresa todo en títulos actuales y busca la última venta sin compras suficientes."""
    held, missing = ZERO, None
    factors: list[tuple[int, Decimal]] = []
    for index, m in enumerate(moves):
        if m.kind == "split":
            if held > 0 and held + m.quantity > 0:
                factors.append((index, (held + m.quantity) / held))
                held += m.quantity
            else:
                missing = m.day
            continue
        held += m.quantity
        if held < -DUST:
            missing = m.day
        held = max(held, ZERO)
    out = []
    for index, m in enumerate(moves):
        if m.kind == "split":
            continue
        ratio = Decimal(1)
        for position, factor in factors:
            if position > index:
                ratio *= factor
        out.append(replace(m, quantity=m.quantity * ratio))
    return out, missing


def _gain(sale: Sale, move: Move, used: list[Lot], rate: Rate, zone: Zone) -> None:
    """Resultado en euros. Rellena `sale` o explica por qué no se puede."""
    if move.amount is None or any(lot.cost is None for lot in used):
        sale.problem = "No consta el coste de compra."
        return
    to_eur = rate(move.currency, "EUR", move.day)
    if to_eur is None:
        sale.problem = f"Falta el cambio de {move.currency} de ese día."
        return
    native = ZERO
    by_date: Decimal | None = ZERO
    for lot in used:
        assert lot.cost is not None
        same = rate(lot.currency, move.currency, lot.day)
        dated = rate(lot.currency, "EUR", lot.day)
        if same is None:
            sale.problem = f"Falta el cambio de {lot.currency} del día de la compra."
            return
        update = zone.update(lot.day.year, sale.year)
        if update is None:
            sale.problem = f"Faltan los coeficientes de actualización de {sale.year}."
            return
        lot.update = update
        cost = lot.cost * update
        native += cost * same
        by_date = None if by_date is None or dated is None else by_date + cost * dated
    sale.proceeds = move.amount * to_eur
    sale.gain_by_date = None if by_date is None else sale.proceeds - by_date
    sale.native_cost = native
    sale.cost, sale.gain = native * to_eur, (move.amount - native) * to_eur


def compute(
    moves: list[Move], window: Window, rate: Rate, today: date, *,
    fund: bool = False, broken: bool = False, simulated: date | None = None,
    zone: Zone = COMMON_ZONE,
) -> Result:
    """Recorre las operaciones de un valor en todas las cuentas del contribuyente.

    `broken` indica que los títulos no cuadran con el bróker: no se da ningún resultado.
    `simulated` marca como hipotéticas las ventas de ese día.
    """
    moves, missing = _unsplit(_merge(moves))
    result = Result()
    buys = [Buy(m.day, m.quantity) for m in moves if m.kind == "buy"]
    pending: list[Pending] = []
    balance: list[tuple[date, Decimal]] = []

    def held_before(day: date) -> Decimal:
        return next((q for d, q in reversed(balance) if d < day), ZERO)

    for m in moves:
        if m.kind == "buy":
            result.lots.append(Lot(m.day, m.quantity, None if m.amount is None else -m.amount,
                                   m.currency, m.fees))
            balance.append((m.day, result.quantity))
            continue
        used, left = [], -m.quantity
        while left > DUST and result.lots:
            lot = result.lots[0]
            take = min(left, lot.quantity)
            cost = None if lot.cost is None else lot.cost * take / lot.quantity
            fees = lot.fees * take / lot.quantity
            used.append(replace(lot, quantity=take, cost=cost, fees=fees))
            lot.fees -= fees
            if lot.cost is not None and cost is not None:
                lot.cost -= cost
            lot.quantity -= take
            left -= take
            if lot.quantity <= DUST:
                result.lots.pop(0)
        remaining = result.quantity
        balance.append((m.day, remaining))
        if m.kind == "remove":
            continue

        sale = Sale(
            m.day, settlement(m.day, market(m.currency)), m.symbol, -m.quantity, window,
            simulated=simulated == m.day, currency=m.currency, amount=m.amount, used=used,
            fees=m.fees,
            pending_after=sum((p.loss for p in pending), ZERO),
        )
        result.sales.append(sale)
        if broken:
            sale.problem = "Los títulos no cuadran. Míralo en Cuadre."
        elif missing and m.day <= missing:
            sale.problem = "Falta registrar una compra anterior."
        else:
            _gain(sale, m, used, rate, zone)
            if fund and sale.gain is not None:
                # Para fondos, la DGT convierte compra y venta cada una a su fecha (V0775-21).
                sale.gain = sale.gain_by_date
                if sale.gain is None or sale.proceeds is None:
                    sale.gain, sale.problem = None, "Falta el cambio del día de la compra."
                else:
                    sale.cost = sale.proceeds - sale.gain
        if sale.gain is None:
            continue

        loss = sale.gain < 0
        if not loss and not pending:
            continue
        start, end = add_months(m.day, -window.months), add_months(m.day, window.months)
        before = [b for b in buys if start <= b.day <= m.day]
        after = [b for b in buys if m.day < b.day <= end]
        # Única compra del periodo y ningún título antes: la norma no se aplica a esa compra.
        only_buy = len(before) == 1 and held_before(start) <= DUST
        room = ZERO if only_buy else remaining
        blocked, wanted = ZERO, sale.quantity
        for group, limit in ((before, room), (after, wanted)):
            for b in group:
                take = min(b.free, limit, wanted - blocked)
                if take > 0:
                    b.free -= take
                    limit -= take
                    blocked += take
        final = wanted - blocked

        if final > DUST and pending:
            if blocked <= DUST and remaining <= DUST:
                sale.released = sum((p.loss for p in pending), ZERO)
                pending = []
            quota = final
            while quota > DUST and pending:
                first = pending[0]
                take = min(quota, first.quantity)
                part = first.loss * take / first.quantity
                sale.released += part
                first.loss -= part
                first.quantity -= take
                quota -= take
                if first.quantity <= DUST:
                    pending.pop(0)
        if loss:
            sale.blocked_quantity = blocked
            sale.blocked = sale.gain * blocked / wanted
            if blocked > DUST:
                pending.append(Pending(blocked, sale.blocked))
            if end >= today and final > DUST:
                sale.no_rebuy_until = end
        sale.pending_after = sum((p.loss for p in pending), ZERO)

    result.pending = sum((p.loss for p in pending), ZERO)
    start = add_months(today, -window.months)
    result.recent_buys = min(
        sum((b.free for b in buys if b.day >= start), ZERO), result.quantity
    )
    return result


# --- Base del ahorro --------------------------------------------------------------------------


@dataclass
class Carry:
    year: int
    amount: Decimal  # en positivo

    @property
    def expires(self) -> int:
        return self.year + CARRY_YEARS


@dataclass
class YearTax:
    year: int
    gains: Decimal
    income: Decimal
    zone: Zone = COMMON_ZONE
    exempt: Decimal = ZERO  # dividendos que no tributan, ya dentro de `income`
    crossed: Decimal = ZERO  # pérdidas restadas de dividendos e intereses
    carried: Decimal = ZERO  # pérdidas de años anteriores restadas de ganancias
    gains_left: Decimal = ZERO
    income_left: Decimal = ZERO
    carries: list[Carry] = field(default_factory=list)  # lo que queda para los años siguientes

    @property
    def base(self) -> Decimal:
        return self.gains_left + self.income_left

    @property
    def tax(self) -> Decimal | None:
        return None if self.scale is None else tax_on(self.base, self.scale)

    @property
    def scale(self) -> Brackets | None:
        return self.zone.scale(self.year)

    @property
    def cross_cap(self) -> Decimal:
        """Lo máximo que las pérdidas pueden rebajar de dividendos e intereses."""
        return (self.income - self.exempt) * self.zone.cross

    @property
    def losses_left(self) -> Decimal:
        """Pérdidas sin usar. Es también la ganancia que se puede añadir sin que suba la cuota."""
        return sum((c.amount for c in self.carries), ZERO)

    @property
    def expiring(self) -> Decimal:
        """Pérdidas que se pierden si no se usan en este ejercicio."""
        return sum((c.amount for c in self.carries if c.expires <= self.year), ZERO)

    @property
    def gain_to_use_expiring(self) -> Decimal:
        """Ganancia que falta para gastarlas: antes se consume la pérdida del propio año."""
        own = sum((c.amount for c in self.carries if c.year == self.year), ZERO)
        return own + self.expiring

    @property
    def useful_loss(self) -> Decimal:
        """Pérdida nueva que aún bajaría la cuota de este ejercicio."""
        return self.gains_left + self.cross_cap - self.crossed

    @property
    def useful_loss_saving(self) -> Decimal:
        if self.scale is None:
            return ZERO
        return tax_on(self.base, self.scale) - tax_on(self.base - self.useful_loss, self.scale)


def tax_on(base: Decimal, scale: Brackets) -> Decimal:
    total, floor = ZERO, ZERO
    for ceiling, rate in scale:
        top = base if ceiling is None else min(base, ceiling)
        if top > floor:
            total += (top - floor) * rate
            floor = top
    return total


def settle_years(
    gains: dict[int, Decimal], income: dict[int, Decimal], last: int,
    zone: Zone = COMMON_ZONE, dividends: dict[int, Decimal] | None = None,
) -> YearTax:
    """Encadena los años hasta `last`, compensando en el orden que marca la ley.

    `dividends` es la parte de `income` que puede estar exenta en la zona.
    """
    carries: list[Carry] = []
    out = YearTax(last, ZERO, ZERO, zone)
    for year in range(min([*gains, *income, last]), last + 1):
        carries = [c for c in carries if c.expires >= year]
        out = YearTax(
            year, gains.get(year, ZERO), max(income.get(year, ZERO), ZERO), zone,
            max(min((dividends or {}).get(year, ZERO), zone.exempt_dividends), ZERO),
        )
        gain, cap = out.gains, out.cross_cap
        if gain < 0:
            out.crossed = min(-gain, cap)
            if -gain > out.crossed:
                carries.append(Carry(year, -gain - out.crossed))
            gain = ZERO
        for c in carries:
            if c.year == year:
                continue
            take = min(c.amount, gain)
            gain -= take
            c.amount -= take
            out.carried += take
        for c in carries:
            if c.year == year:
                continue
            take = min(c.amount, cap - out.crossed)
            c.amount -= take
            out.crossed += take
        carries = [c for c in carries if c.amount > 0]
        out.gains_left, out.income_left = gain, out.income - out.exempt - out.crossed
        out.carries = [replace(c) for c in carries]
    return out


def by_year(sales: list[Sale]) -> dict[int, Decimal]:
    out: dict[int, Decimal] = defaultdict(lambda: ZERO)
    for s in sales:
        if s.counted is not None:
            out[s.year] += s.counted
    return dict(out)
