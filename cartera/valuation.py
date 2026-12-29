"""Valoración de una mina o de una petrolera por flujos de caja. Es cálculo puro, sin IA.

Importes en millones de USD reales, sin inflación. La producción va en millones de unidades
(libras, onzas o barriles equivalentes), y el precio y el coste, en USD por unidad.

Una petrolera se describe de otra manera (`Oil`): un plan de unos años y, después, el declive
natural de los pozos hasta agotar las reservas o dejar de ganar dinero. De ahí salen la producción,
el precio y el coste de cada año, y desde ese punto las cuentas son las mismas.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, fields, replace
from decimal import Decimal
from functools import cached_property, lru_cache

from . import manual

ZERO, ONE, HALF = Decimal(0), Decimal(1), Decimal("0.5")
MAX_YEARS = 60


class ValuationError(Exception):
    """El mensaje se enseña al usuario."""


@dataclass(frozen=True)
class Inputs:
    price: Decimal
    production: tuple[Decimal, ...]
    cost: tuple[Decimal, ...]
    royalty: Decimal
    capex: Decimal
    sustaining: tuple[Decimal, ...]
    closure: Decimal
    build: int
    wait: Decimal
    tax: Decimal
    losses: Decimal
    depreciation: int
    discount: Decimal
    cash: Decimal
    corporate: Decimal
    shares: Decimal
    share_price: Decimal
    fx: Decimal
    debt: Decimal
    interest: Decimal
    issue_discount: Decimal
    other: Decimal = ZERO
    exercise: Decimal = ZERO
    working: Decimal = ZERO

    @property
    def producing(self) -> bool:
        """La mina ya funciona: no hay obra, ni inversión inicial, ni dinero que reunir."""
        return not self.build and not self.wait and not self.capex


MCF = Decimal(6)  # millares de pies cúbicos de gas en un barril equivalente
YEAR = Decimal("0.365")  # de miles de barriles al día a millones al año


Series = tuple[Decimal, ...]


@dataclass(frozen=True)
class Year:
    """Un año de producción de una petrolera."""

    volume: Decimal  # millones de barriles equivalentes
    price: Decimal
    cost: Decimal
    hedge: Decimal  # lo que ganan o pierden las coberturas, en millones de USD
    drilling: Decimal
    closure: Decimal


@dataclass(frozen=True)
class Oil:
    """Los supuestos de una petrolera que ya produce.

    El último precio de cada serie vale para todos los años siguientes. Después del último año con
    cobertura, ya no hay ninguna.
    """

    oil_price: Series
    gas_price: Series
    gas: Decimal
    rate: Series
    decline: Decimal
    reserves: Decimal
    cost: Series
    fixed: Decimal
    royalty: Decimal
    drilling: Series
    closure: Decimal
    tax: Decimal
    losses: Decimal
    discount: Decimal
    cash: Decimal
    other: Decimal
    corporate: Decimal
    shares: Decimal
    share_price: Decimal
    fx: Decimal
    spread: Decimal = ZERO
    oil_hedged: Series = (ZERO,)
    oil_hedge: Series = (ZERO,)
    gas_hedged: Series = (ZERO,)
    gas_hedge: Series = (ZERO,)
    exercise: Decimal = ZERO

    producing = True
    capex = ZERO

    @property
    def price(self) -> Decimal:
        """Lo que se cobra a largo plazo por barril equivalente, con su mezcla."""
        return self.price_in(MAX_YEARS)

    def price_in(self, year: int) -> Decimal:
        gas = self.gas / 100
        return _in(self.oil_price, year) * (1 - gas) + _in(self.gas_price, year) * MCF * gas

    def _hedge(self, year: int) -> Decimal:
        """Lo que añaden las coberturas a cada barril, con el mismo precio que el resto."""
        gas = self.gas / 100
        out = ZERO
        if year < len(self.oil_hedged):
            out += (1 - gas) * self.oil_hedged[year] / 100 * (
                self.oil_hedge[year] - _in(self.oil_price, year))
        if year < len(self.gas_hedged):
            out += gas * MCF * self.gas_hedged[year] / 100 * (
                self.gas_hedge[year] - _in(self.gas_price, year))
        return out

    def by_year(self) -> list[Year]:
        """El plan y, sin perforar más, el declive hasta el final."""
        volumes, costs = [r * YEAR for r in self.rate], list(self.cost)
        last = rate = self.rate[-1]
        left = self.reserves - sum(volumes, ZERO)
        fixed, kept = self.fixed / 100, 1 - self.royalty / 100
        while left > 0 and len(volumes) < MAX_YEARS:
            rate *= 1 - self.decline / 100
            # La parte fija se reparte entre menos barriles, pero también se cierran pozos y
            # plantas: con la cuarta parte de la producción queda la mitad del coste fijo.
            cost = self.cost[-1] * (1 - fixed + fixed * (last / rate).sqrt())
            if cost >= self.price_in(len(volumes)) * kept:
                break
            volumes.append(min(rate * YEAR, left))
            costs.append(cost)
            left -= volumes[-1]
        yearly = self.closure * self.spread / 100 / len(volumes)
        return [
            Year(
                volume, self.price_in(i), costs[i], volume * self._hedge(i),
                self.drilling[i] if i < len(self.drilling) else ZERO, yearly,
            ) for i, volume in enumerate(volumes)
        ]


def _in(series: Series, year: int) -> Decimal:
    return series[min(year, len(series) - 1)]


def at(x: Inputs | Oil, price: Decimal) -> Inputs | Oil:
    """Los mismos supuestos con otro precio a largo plazo.

    En una petrolera, petróleo y gas se mueven a la vez, y los primeros años, en proporción. Las
    coberturas no cambian: su precio ya está firmado.
    """
    if isinstance(x, Oil):
        times = price / x.price
        return replace(
            x, oil_price=tuple(p * times for p in x.oil_price),
            gas_price=tuple(p * times for p in x.gas_price),
        )
    return replace(x, price=price)


def flat(x: Inputs | Oil, price: Decimal) -> Inputs | Oil:
    """Como `at`, pero con el mismo precio todos los años."""
    if isinstance(x, Oil):
        x = replace(x, oil_price=x.oil_price[-1:], gas_price=x.gas_price[-1:])
    return at(x, price)


# Nombre, explicación y límites de cada supuesto. El orden es el del formulario.
LABELS: dict[str, tuple[str, str]] = {
    "price": ("Precio del metal", "USD por libra u onza"),
    "production": ("Producción de cada año", "millones de libras u onzas; separa los años con ;"),
    "cost": ("Coste de producir una unidad", "USD por libra u onza; un valor, o uno por año"),
    "royalty": ("Regalías sobre las ventas", "% de los ingresos"),
    "capex": ("Inversión para construir la mina", "millones de USD; 0 si ya produce"),
    "sustaining": ("Inversión para mantener la mina", "millones de USD; un valor, o uno por año"),
    "closure": ("Coste de cerrarla al final", "millones de USD"),
    "working": (
        "Dinero para arrancar la mina",
        "millones de USD que se adelantan antes de cobrar las primeras ventas y vuelven al cerrar",
    ),
    "build": ("Años de obra", "años; 0 si la mina ya produce"),
    "wait": ("Años de espera antes de la obra", "años"),
    "tax": ("Impuesto sobre el beneficio", "% del beneficio"),
    "losses": ("Pérdidas anteriores que restan impuesto", "millones de USD"),
    "depreciation": ("Años para restar la inversión del beneficio", "años"),
    "discount": ("Rentabilidad exigida", "% anual real"),
    "cash": ("Caja menos deuda, hoy", "millones de USD"),
    "other": ("Valor de los otros proyectos", "millones de USD, fuera de estos flujos"),
    "corporate": ("Gastos generales", "millones de USD al año"),
    "shares": ("Acciones, contando las comprometidas", "millones"),
    "exercise": ("Dinero que pagarían esas opciones y warrants", "millones de USD al ejercerlos"),
    "share_price": ("Precio de la acción", "en su divisa"),
    "fx": ("Cambio", "unidades de la divisa de la acción por 1 USD"),
    "debt": ("Préstamo para la obra", "millones de USD"),
    "interest": ("Interés del préstamo", "% anual"),
    "issue_discount": ("Descuento al emitir acciones", "% bajo el precio de la acción"),
}
# Cómo se reparten en el formulario.
GROUPS = {
    "La mina": ("price", "production", "cost", "royalty", "sustaining", "closure"),
    "La obra, si aún no produce": (
        "capex", "working", "build", "wait", "debt", "interest", "issue_discount", "depreciation",
    ),
    "La empresa": (
        "cash", "other", "corporate", "tax", "losses", "discount", "shares", "exercise",
        "share_price", "fx",
    ),
}
OIL_LABELS: dict[str, tuple[str, str]] = {
    "oil_price": ("Precio del petróleo", "USD por barril que cobra la empresa; un valor por año, "
                  "el último vale para los demás"),
    "gas_price": ("Precio del gas", "USD por millar de pies cúbicos; un valor por año, el último "
                  "vale para los demás"),
    "gas": ("Parte de gas", "% de la producción"),
    "rate": (
        "Producción diaria de cada año del plan",
        "miles de barriles equivalentes al día; separa los años con ;",
    ),
    "decline": ("Caída de la producción después del plan", "% al año, sin perforar más"),
    "reserves": ("Reservas por extraer", "millones de barriles equivalentes"),
    "cost": (
        "Coste de producir y transportar", "USD por barril equivalente; un valor, o uno por año"
    ),
    "fixed": ("Parte fija de ese coste", "% que no baja al caer la producción, hasta cerrar pozos"),
    "royalty": LABELS["royalty"],
    "drilling": ("Inversión del plan en pozos", "millones de USD; un valor, o uno por año"),
    "closure": ("Coste de abandonar los pozos", "millones de USD, en total"),
    "spread": ("Abandono que se paga mientras produce", "% del total; el resto, al final"),
    "oil_hedged": ("Petróleo con el precio ya fijado", "% de cada año; 0 si no hay coberturas"),
    "oil_hedge": ("Precio fijado del petróleo", "USD por barril; un valor por año cubierto"),
    "gas_hedged": ("Gas con el precio ya fijado", "% de cada año; 0 si no hay coberturas"),
    "gas_hedge": (
        "Precio fijado del gas", "USD por millar de pies cúbicos; un valor por año cubierto"
    ),
    "tax": LABELS["tax"],
    "losses": ("Pérdidas e inversiones por deducir", "millones de USD"),
    "discount": LABELS["discount"],
    "cash": LABELS["cash"],
    "other": ("Valor de los otros activos", "millones de USD, fuera de estos flujos"),
    "corporate": LABELS["corporate"],
    "shares": LABELS["shares"],
    "exercise": LABELS["exercise"],
    "share_price": LABELS["share_price"],
    "fx": LABELS["fx"],
}
OIL_GROUPS = {
    "Los yacimientos": (
        "oil_price", "gas_price", "gas", "rate", "decline", "reserves", "cost", "fixed",
        "royalty", "drilling", "closure", "spread",
    ),
    "Las coberturas": ("oil_hedged", "oil_hedge", "gas_hedged", "gas_hedge"),
    "La empresa": (
        "cash", "other", "corporate", "tax", "losses", "discount", "shares", "exercise",
        "share_price", "fx",
    ),
}
HEDGES = (("oil_hedged", "oil_hedge"), ("gas_hedged", "gas_hedge"))
LISTS = (
    "production", "cost", "sustaining", "rate", "drilling", "oil_price", "gas_price",
    *(name for pair in HEDGES for name in pair),
)
OPTIONAL = ("other", "exercise", "working", "spread", *(name for pair in HEDGES for name in pair))
WHOLE = ("build", "depreciation")
PERCENT = ("royalty", "tax", "discount", "interest", "issue_discount", "decline")
SHARE = ("gas", "fixed", "spread", "oil_hedged", "gas_hedged")  # pueden ser el 100 %
POSITIVE = (
    "price", "shares", "share_price", "fx", "depreciation", "production", "rate", "decline",
    "reserves",
)
ISSUE_COST = Decimal("0.05")  # comisiones de una ampliación: supuesto fijo


def is_oil(values: Mapping[str, object]) -> bool:
    return "oil_price" in values


def labels(oil: bool) -> dict[str, tuple[str, str]]:
    return OIL_LABELS if oil else LABELS


def _decimal(value: object, label: str) -> Decimal:
    """Un agente entrega números; el formulario, texto escrito a la española o a la inglesa."""
    if isinstance(value, str):
        try:
            out = manual.number(value, label)
        except manual.ManualError as exc:
            raise ValuationError(str(exc)) from exc
    else:
        out = Decimal(str(value))
    if not out.is_finite() or abs(out) > 1_000_000:
        raise ValuationError(f"{label}: número fuera de rango.")
    return out


def read(values: Mapping[str, object]) -> Inputs | Oil:
    """Valida los supuestos, vengan del formulario o de un agente."""
    oil = is_oil(values)
    names = labels(oil)
    out: dict[str, object] = {}
    for name in names:
        raw = values.get(name)
        if name in OPTIONAL and (raw is None or raw == []):
            raw = 0  # los análisis anteriores no lo tenían
        if raw is None or raw in ("", []):
            raise ValuationError(f"Falta un supuesto: {names[name][0].lower()}.")
        label = names[name][0]
        if name in LISTS:
            items = raw if isinstance(raw, list) else str(raw).split(";")
            numbers = [_decimal(item, label) for item in items if str(item).strip()]
            if not 1 <= len(numbers) <= MAX_YEARS:
                raise ValuationError(f"{label}: indica entre 1 y {MAX_YEARS} años.")
        else:
            numbers = [_decimal(raw, label)]
        if name != "cash" and min(numbers) < 0:
            raise ValuationError(f"{label}: no puede ser negativo.")
        if name in POSITIVE and max(numbers) <= 0:
            raise ValuationError(f"{label}: debe ser mayor que cero.")
        if name in PERCENT and numbers[0] >= 100:
            raise ValuationError(f"{label}: debe ser menor que 100 %.")
        if name in SHARE and max(numbers) > 100:
            raise ValuationError(f"{label}: 100 % como máximo.")
        if name in (*WHOLE, "wait") and numbers[0] > 30:
            raise ValuationError(f"{label}: 30 años como máximo.")
        if name in WHOLE and numbers[0] % 1:
            raise ValuationError(f"{label}: escribe un número entero.")
        out[name] = (
            tuple(numbers) if name in LISTS else int(numbers[0]) if name in WHOLE else numbers[0]
        )
    years = len(out["rate" if oil else "production"])  # type: ignore[arg-type]
    for name in ("cost", "drilling" if oil else "sustaining"):
        series: tuple[Decimal, ...] = out[name]  # type: ignore[assignment]
        if len(series) == 1:
            out[name] = series * years
        elif len(series) != years:
            raise ValuationError(
                f"{names[name][0]}: pon un solo valor o {years}, uno por año de producción."
            )
    for share, fixed in HEDGES if oil else ():
        if len(out[share]) != len(out[fixed]):  # type: ignore[arg-type]
            raise ValuationError(
                f"{names[share][0]}: pon tantos años como en «{names[fixed][0].lower()}»."
            )
    if not oil:
        return Inputs(**out)  # type: ignore[arg-type]
    x = Oil(**out)  # type: ignore[arg-type]
    if not x.price:
        raise ValuationError("El precio de lo que vende debe ser mayor que cero.")
    if not x.rate[-1]:
        raise ValuationError(f"{names['rate'][0]}: el último año no puede ser cero.")
    planned = sum(x.rate, ZERO) * YEAR
    if planned > x.reserves:
        raise ValuationError(
            f"El plan extrae {planned:.0f} millones de barriles equivalentes, más que las "
            f"reservas ({x.reserves:.0f})."
        )
    return x


def write(inputs: Inputs | Oil) -> dict[str, str]:
    """Los supuestos como texto, para el formulario."""
    def plain(value: Decimal | int) -> str:
        return f"{Decimal(value):f}".replace(".", ",")

    return {
        f.name: "; ".join(map(plain, value)) if isinstance(value, tuple) else plain(value)
        for f in fields(inputs) for value in [getattr(inputs, f.name)]
    }


# Hacienda no actualiza lo que queda por deducir: cada año que pasa vale menos en dinero de hoy.
INFLATION = Decimal("0.02")  # el objetivo de los bancos centrales: supuesto fijo
BACK = 3  # años anteriores cuyo impuesto se recupera con el cierre: supuesto fijo


@dataclass(frozen=True)
class Move:
    when: Decimal  # años desde hoy, a mitad de cada año
    operating: Decimal  # lo que deja vender, después de impuestos y antes de invertir
    spent: Decimal  # inversión y cierre

    @property
    def cash(self) -> Decimal:
        return self.operating - self.spent


def _taxes(
    profits: list[tuple[Decimal, Decimal]], losses: Decimal, closure: Decimal, rate: Decimal
) -> Series:
    """El impuesto de cada año y, al final, lo que se recupera con el gasto del cierre.

    Cada beneficio va con su momento, en dinero de hoy. Las pérdidas se guardan con el importe que
    tenían, sin actualizar.
    """
    due = []
    for when, profit in profits:
        level = _growth(INFLATION, when)
        used = min(losses / level, max(profit, ZERO))
        losses += (-profit if profit < 0 else -used) * level
        due.append(max(profit - used, ZERO))
    recent = sum(due[-BACK:], ZERO)
    return (*(d * rate / 100 for d in due), -min(closure, recent) * rate / 100)


def years(x: Inputs | Oil) -> list[Move]:
    """Los años de producción y, el último, el cierre."""
    if isinstance(x, Oil):
        plan, start = x.by_year(), ZERO
        margins = [
            y.volume * (y.price * (1 - x.royalty / 100) - y.cost) + y.hedge for y in plan
        ]
        spent = [y.drilling + y.closure for y in plan]
        writeoffs = [ZERO] * len(plan)
        closure = x.closure * (1 - x.spread / 100)
    else:
        start, closure, spent = x.wait + x.build, x.closure, list(x.sustaining)
        margins = [
            made * x.price * (1 - x.royalty / 100) - made * cost
            for made, cost in zip(x.production, x.cost, strict=True)
        ]
        life = min(x.depreciation, len(margins))
        paid = x.wait + Decimal(x.build) / 2  # a mitad de la obra, de media
        writeoffs = [
            x.capex / life / _growth(INFLATION, start + i + HALF - paid) if i < life else ZERO
            for i in range(len(margins))
        ]
    profits = [
        (start + i + HALF, m - s - w)
        for i, (m, s, w) in enumerate(zip(margins, spent, writeoffs, strict=True))
    ]
    taxes = _taxes(profits, x.losses, closure, x.tax)
    return [
        Move(start + i + HALF, margin - tax, out) for i, (margin, tax, out)
        in enumerate(zip((*margins, ZERO), taxes, (*spent, closure), strict=True))
    ]


def flows(x: Inputs | Oil) -> list[tuple[Decimal, Decimal]]:
    """Momento (años desde hoy) y flujo después de impuestos."""
    made = [(m.when, m.cash) for m in years(x)]
    if isinstance(x, Oil):
        return made
    # Sin obra, lo que quede por invertir se paga al empezar.
    works = [(x.wait + i + HALF, -x.capex / x.build) for i in range(x.build)]
    moves = (works or [(x.wait, -x.capex)]) + made
    if x.working and not x.producing:  # en una mina en marcha, ese dinero ya está puesto
        end, last = moves.pop()
        moves = [
            *moves[:len(works) or 1], (x.wait + x.build, -x.working), *moves[len(works) or 1:],
            (end, last + x.working),
        ]
    return moves


@lru_cache(maxsize=4096)
def _growth(rate: Decimal, when: Decimal) -> Decimal:
    """Una potencia con decimales es lo más lento de estas cuentas, y casi siempre se repite."""
    return (1 + rate) ** when


def present(moves: list[tuple[Decimal, Decimal]], rate: Decimal) -> Decimal:
    return sum((cash / _growth(rate, when) for when, cash in moves), ZERO)


def _solve(f: Callable[[Decimal], Decimal], low: Decimal, high: Decimal) -> Decimal | None:
    """Punto donde f, creciente, cruza cero. None si no lo cruza entre los límites."""
    if f(low) > 0 or f(high) < 0:
        return None
    for _ in range(40):
        middle = (low + high) / 2
        low, high = (middle, high) if f(middle) < 0 else (low, middle)
    return (low + high) / 2


def irr(moves: list[tuple[Decimal, Decimal]]) -> Decimal | None:
    """Rentabilidad anual. None si no hay una inversión que recuperar."""
    if moves[0][1] >= 0:
        return None
    return _solve(lambda r: -present(moves, r), ZERO, Decimal(3))


@dataclass(frozen=True)
class Result:
    project: Decimal
    moves: list[tuple[Decimal, Decimal]]
    overheads: Decimal
    nav: Decimal
    per_share: Decimal  # en la divisa de la acción
    ratio: Decimal | None  # cotización entre valor
    need: Decimal
    raised: Decimal
    dilution: Decimal
    per_share_after: Decimal
    market: Decimal

    @cached_property
    def irr(self) -> Decimal | None:
        """Se calcula solo si se pide: cuesta mucho más que el valor."""
        return irr(self.moves)


def value(x: Inputs | Oil) -> Result:
    moves, rate = flows(x), x.discount / 100
    project = present(moves, rate)
    end = moves[-1][0] - HALF  # el cierre se paga a mitad del año siguiente al último
    whole = int(end)
    overheads = present(
        [(i + HALF, x.corporate) for i in range(whole)]
        + [(whole + (end - whole) / 2, x.corporate * (end - whole))], rate,
    )
    nav = project + x.cash + x.exercise + x.other - overheads
    per_share = nav / x.shares * x.fx
    ratio, market = x.share_price / per_share if per_share > 0 else None, _market(x)
    if isinstance(x, Oil) or x.producing:
        # La deuda se paga con lo que da la mina, y ya está restada del valor.
        return Result(
            project, moves, overheads, nav, per_share, ratio, ZERO, ZERO, ZERO, per_share, market,
        )
    # Durante la obra, el préstamo se dispone poco a poco: de media, la mitad del tiempo.
    interest = x.debt * x.interest / 100 * x.build / 2
    # El dinero de opciones y warrants no se cuenta aquí: nadie asegura que llegue a tiempo.
    need = x.capex + x.working + interest + x.corporate * (x.wait + x.build) - x.cash - x.debt
    net = max(need, ZERO)
    raised = net / (1 - ISSUE_COST)
    issue_price = x.share_price * (1 - x.issue_discount / 100) / x.fx
    new = raised / issue_price
    return Result(
        project, moves, overheads, nav, per_share, ratio, need, raised, new / (x.shares + new),
        (nav + net) / (x.shares + new) * x.fx, market,
    )


def _market(x: Inputs | Oil) -> Decimal:
    return x.share_price * x.shares / x.fx


# --- Contrastes: no cambian el valor, lo ponen a prueba ----------------------------------------


def like_published(
    x: Inputs | Oil, price: Decimal, discount: Decimal, taxed: bool
) -> Decimal:
    """Valor del proyecto con el precio y la rentabilidad de un estudio publicado, para comparar."""
    x = replace(flat(x, price), discount=discount, tax=x.tax if taxed else ZERO)
    if isinstance(x, Inputs):
        x = replace(x, wait=ZERO)  # los estudios cuentan desde que empieza la obra
    return present(flows(x), discount / 100)


LOW = Decimal(5)  # % que se suele exigir en los estudios de oro y plata


def at_low_rate(x: Inputs | Oil) -> Decimal:
    """Valor por acción con la rentabilidad que suele exigirse al oro."""
    return value(replace(x, discount=LOW)).per_share


@dataclass(frozen=True)
class Start:
    """El proyecto el día que empiece a producir, si todo sale como en los supuestos."""

    today: Decimal  # millones de USD
    then: Decimal
    back: Decimal | None  # años de producción hasta recuperar la inversión, sin descontar


def at_start(x: Inputs | Oil) -> Start | None:
    if isinstance(x, Oil) or x.producing:
        return None
    moves, start, rate = flows(x), Decimal(x.wait + x.build), x.discount / 100
    # El dinero para arrancar ya está gastado ese día.
    after = [(when - start, cash) for when, cash in moves if when > start]
    left, back = -sum((cash for when, cash in moves if when <= start), ZERO), None
    for when, cash in after:
        if cash >= left:
            # Dentro del año, a partes iguales. El último movimiento es un pago único.
            back = when - HALF + (left / cash if cash else ZERO)
            break
        left -= cash
    return Start(present(moves, rate), present(after, rate), back)


def paid_multiple(x: Inputs | Oil) -> Decimal | None:
    """Veces que se paga el flujo del primer año: bolsa y deuda, entre lo que deja vender."""
    flow = _first(x)
    return (_market(x) - x.cash - x.exercise) / flow if flow and flow > 0 else None


def at_multiple(x: Inputs | Oil, times: Decimal) -> Decimal | None:
    """Valor por acción si se pagara ese múltiplo por el flujo del primer año."""
    flow = _first(x)
    return (flow * times + x.cash + x.exercise) / x.shares * x.fx if flow and flow > 0 else None


def _first(x: Inputs | Oil) -> Decimal | None:
    return years(x)[0].operating - x.corporate if x.producing else None


@dataclass(frozen=True)
class Plan:
    """El plan de la compañía cumplido entero, valorado por múltiplo al acabar."""

    years: int
    flow: Decimal  # del último año, en millones de USD
    cash: Decimal  # caja menos deuda al acabar
    per_share: Decimal  # de hoy
    closure: Decimal  # abandono que quedaría sin restar, por acción y sin descontar


def company_plan(
    x: Oil, rate: Series, drilling: Series, cost: Series, times: Decimal
) -> Plan:
    count = len(rate)
    # Del abandono, solo lo que toca pagar esos años.
    paid = x.closure * x.spread / 100 * min(Decimal(count) / len(x.by_year()), ONE)
    y = replace(
        x, rate=rate, drilling=drilling, cost=cost, closure=paid, spread=Decimal(100),
        reserves=sum((r * YEAR for r in rate), ZERO),
    )
    moves = years(y)[:count]
    flow = moves[-1].operating - x.corporate
    cash = x.cash + x.exercise + sum((m.cash - x.corporate for m in moves), ZERO)
    share = x.fx / x.shares
    worth = (flow * times + cash + x.other) * share / _growth(x.discount / 100, Decimal(count))
    return Plan(count, flow, cash, worth, (x.closure - paid) * share)


def implied_price(x: Inputs | Oil) -> Decimal | None:
    """Precio de lo que vende, constante toda la vida, con el que el valor iguala la cotización."""
    return _solve(
        lambda p: value(at(x, p)).per_share - x.share_price, ZERO, x.price * 5
    )


STEPS = tuple(Decimal(s) for s in ("-0.2", "-0.1", "0", "0.1", "0.2"))


def grid(x: Inputs | Oil) -> list[tuple[Decimal, list[Decimal]]]:
    """Valor por acción según el precio de lo que vende (filas) y la inversión inicial (columnas).

    Si ya no queda inversión inicial, las columnas son el coste por unidad.
    """
    def change(by: Decimal) -> Inputs | Oil:
        if isinstance(x, Inputs) and x.capex:
            return replace(x, capex=x.capex * (1 + by))
        return replace(x, cost=tuple(c * (1 + by) for c in x.cost))

    return [
        (x.price * (1 + p), [
            value(at(change(c), x.price * (1 + p))).per_share for c in STEPS
        ])
        for p in STEPS
    ]
