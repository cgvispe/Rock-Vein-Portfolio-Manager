"""El valor por acción según el metal que se saque y lo que cueste sacarlo. Sin IA.

Las reservas van en las filas y el AISC en las columnas: todo lo que cuesta producir una onza o una
libra, con regalías, mantenimiento y gastos generales. Si hay estudio económico, parte de los
supuestos del caso base. Si la compañía solo explora, parte de una mina supuesta, y lo que sale es
lo que valdría la acción si esa mina llega a existir: no es una valoración.
"""

from dataclasses import dataclass, replace
from decimal import Decimal
from typing import Any

from .valuation import MAX_YEARS, ONE, ZERO, Inputs, value
from .venture import PRECIOUS, Funds

SIZES = tuple(Decimal(s) for s in ("0.5", "0.75", "1", "1.25", "1.5"))
COSTS = tuple(Decimal(s) for s in ("-0.2", "-0.1", "0", "0.1", "0.2"))
SWING = Decimal("0.2")  # lo que se mueve el precio del metal en la comprobación final
# Una planta el doble de grande no cuesta el doble: regla habitual en ingeniería de costes.
SCALE = Decimal("0.6")
DEPRECIATION = 10  # años, como mucho: supuesto fijo de la mina supuesta


@dataclass(frozen=True)
class Table:
    kind: str  # «estudio» o «supuesto»
    metal: str  # vacío si no se sabe
    price: Decimal
    sizes: list[Decimal]  # millones de onzas o de libras que se venden, o que serían reservas
    costs: list[Decimal]
    rows: list[list[Decimal]]  # por acción, en su divisa
    swing: tuple[Decimal, Decimal]  # la casilla central con el metal más barato y más caro
    share_price: Decimal
    # Solo en la mina supuesta.
    held: Decimal | None = None  # metal en el suelo del que se parte
    after: Decimal | None = None  # si toda la obra se pagara con acciones nuevas al precio de hoy
    risked: Decimal | None = None  # la casilla central, contando la probabilidad de que salga

    @property
    def base(self) -> Decimal:
        return self.rows[SIZES.index(ONE)][COSTS.index(ZERO)]


def aisc(x: Inputs) -> Decimal:
    """Todo lo que cuesta vender una unidad, de media en la vida de la mina."""
    made = sum(x.production, ZERO)
    spent = sum((m * c for m, c in zip(x.production, x.cost, strict=True)), ZERO) + sum(
        x.sustaining, ZERO) + x.corporate * len(x.production)
    return spent / made + x.price * x.royalty / 100


def _dearer(x: Inputs, by: Decimal) -> Inputs:
    return replace(x, cost=tuple(c + by for c in x.cost))


def resized(x: Inputs, times: Decimal) -> Inputs:
    """La misma planta con más o menos reservas: cambia los años que dura la mina.

    Con menos, cierra antes. Con más, sigue a la producción y al coste medios de su vida.
    """
    if times == ONE:
        return x
    left = sum(x.production, ZERO) * times
    production, cost, sustaining = [], [], []
    for made, unit, upkeep in zip(x.production, x.cost, x.sustaining, strict=True):
        if left <= 0:
            break
        part = min(left / made, ONE) if made else ONE
        production.append(made * part)
        cost.append(unit)
        sustaining.append(upkeep * part)
        left -= made
    count, total = Decimal(len(x.production)), sum(x.production, ZERO)
    mean = total / count
    unit = sum((m * c for m, c in zip(x.production, x.cost, strict=True)), ZERO) / total
    while left > 0 and len(production) < MAX_YEARS:
        part = min(left / mean, ONE)
        production.append(mean * part)
        cost.append(unit)
        sustaining.append(sum(x.sustaining, ZERO) / count * part)
        left -= mean
    return replace(x, production=tuple(production), cost=tuple(cost), sustaining=tuple(sustaining))


def of_mine(x: Inputs, metal: str) -> Table:
    unit, sold = aisc(x), sum(x.production, ZERO)
    return Table(
        "estudio", "" if metal == "otro" else metal, x.price, [sold * s for s in SIZES],
        [unit * (1 + c) for c in COSTS],
        [[value(_dearer(y, unit * c)).per_share for c in COSTS]
         for y in (resized(x, s) for s in SIZES)],
        _swing(x), x.share_price)


def _swing(x: Inputs) -> tuple[Decimal, Decimal]:
    low, high = (value(replace(x, price=x.price * (1 + s))).per_share for s in (-SWING, SWING))
    return low, high


# --- La mina supuesta de quien solo explora ----------------------------------------------------


def problem(answer: dict[str, Any] | None) -> str:
    """Por qué no se puede calcular, para que el agente lo corrija."""
    if not answer or answer["aplica"] != "sí":
        return ""
    limits = {"convertible": 100, "recuperacion": 100, "aisc": 1e6, "inversion": 1e5,
              "probabilidad": 100, "vida": MAX_YEARS / 2, "obra": 10}
    for key, top in limits.items():
        if not 0 < answer[key] <= top:
            return f"En `mina`, `{key}` debe ser mayor que 0 y no pasar de {top:g}."
    for key, top in {"espera": 30, "impuesto": 90, "descuento": 30}.items():
        if not 0 <= answer[key] <= top:
            return f"En `mina`, `{key}` debe estar entre 0 y {top:g}."
    return ""


def supposed(
    answer: dict[str, Any] | None, f: Funds | None, held: Decimal | None, spend: Decimal,
    share_price: Decimal, rate: Decimal,
) -> Table | None:
    """`held` es el metal en el suelo que toca a la compañía, y `spend`, lo que gastará hasta el
    primer recurso. None si no hay con qué calcular."""
    mine = (answer or {}).get("mina")
    if not answer or not mine or f is None or not held or mine["aplica"] != "sí" or problem(mine):
        return None
    price = (answer.get("precios") or {}).get(mine["metal"])
    if not price:
        return None
    n = {k: Decimal(str(v)) for k, v in mine.items() if isinstance(v, int | float)}
    reserves, unit, life = held * n["convertible"] / 100, n["aisc"], int(n["vida"])

    def plant(times: Decimal) -> Inputs:
        """Aquí la planta no existe: se haría del tamaño del yacimiento."""
        yearly = reserves * times * n["recuperacion"] / 100 / life
        return Inputs(
            price=Decimal(price["precio"]), production=(yearly,) * life, cost=(unit,) * life,
            royalty=ZERO, capex=n["inversion"] * times ** SCALE, sustaining=(ZERO,) * life,
            closure=ZERO, build=int(n["obra"]), wait=n["espera"], tax=n["impuesto"], losses=ZERO,
            depreciation=min(life, DEPRECIATION), discount=n["descuento"],
            cash=f.net + f.sure - spend, corporate=ZERO, shares=f.shares, share_price=share_price,
            fx=rate, debt=ZERO, interest=ZERO, issue_discount=ZERO)

    base = value(plant(ONE))
    # Si la mina no sale, queda la caja; una pérdida tampoco se construye.
    rest = f.net + f.sure - spend
    risked = max(base.project, ZERO) * n["probabilidad"] / 100 + rest
    return Table(
        "supuesto", mine["metal"], Decimal(price["precio"]), [reserves * s for s in SIZES],
        [unit * (1 + c) for c in COSTS],
        [[value(_dearer(y, unit * c)).per_share for c in COSTS] for y in map(plant, SIZES)],
        _swing(plant(ONE)), share_price, held, base.per_share_after,
        risked / f.shares * rate)


def unit(metal: str) -> str:
    return "" if not metal else "oz" if metal in PRECIOUS else "lb"


def summary(t: Table) -> dict[str, Any]:
    """Lo que reciben los agentes que revisan y quien escribe la portada."""
    return {
        "nota": "Valor por acción si la mina supuesta llega a existir, sin contar la probabilidad "
        "de que no salga. No es una valoración." if t.kind == "supuesto" else
        "Caso base, según las reservas y el AISC.",
        "metal": t.metal, "precio_usd": f"{t.price:.2f}",
        "reservas_millones": f"{t.sizes[2]:.2f}", "aisc_usd": f"{t.costs[2]:.2f}",
        "casilla_central": f"{t.base:.2f}",
        "peor_y_mejor_casilla": [f"{t.rows[0][-1]:.2f}", f"{t.rows[-1][0]:.2f}"],
        **({} if t.risked is None else {"contando_la_probabilidad": f"{t.risked:.2f}"}),
    }
