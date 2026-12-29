"""Lo que pone a prueba una valoración, sin cambiarla. Es cálculo puro, sin IA.

El valor por acción cuenta lo que ya está demostrado. Aquí van aparte el precio de mercado, el valor
que publica la compañía, lo que queda sin valorar, su plan cumplido y lo que se paga por su flujo.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from decimal import Decimal
from typing import Any

from . import valuation
from .market import Spot
from .valuation import Inputs, Oil, ValuationError

FAR = Decimal("0.2")  # diferencia con lo publicado a partir de la cual se avisa
MWH = Decimal("0.293071")  # en un millón de BTU, casi igual que un millar de pies cúbicos
EUROPEAN = Decimal(6)  # USD: por encima, el gas se vende a precio europeo y se enseña en €/MWh
PRECIOUS = ("oro", "plata")
GAS_LEVELS = tuple(Decimal(n) for n in (20, 25, 30, 35, 40, 50, 60))  # €/MWh


@dataclass(frozen=True)
class AtMarket:
    spot: Spot
    used: Decimal
    per_share: Decimal


@dataclass(frozen=True)
class LowRate:
    rate: Decimal
    used: Decimal
    per_share: Decimal


@dataclass(frozen=True)
class Published:
    """El valor del proyecto según la compañía y según el programa, en millones de USD."""

    theirs: Decimal
    ours: Decimal
    same: Decimal  # el nuestro, con su precio, su rentabilidad y sus impuestos
    price: Decimal
    discount: Decimal
    taxed: bool
    reason: str
    figures: list[str]

    @property
    def gap(self) -> Decimal:
        return self.same / self.theirs - 1

    @property
    def far(self) -> bool:
        return abs(self.gap) > FAR


@dataclass(frozen=True)
class Aside:
    name: str
    worth: Decimal  # millones de USD, si sale bien
    chance: Decimal
    per_share: Decimal  # ya multiplicado por la probabilidad
    reason: str
    figures: list[str]


@dataclass(frozen=True)
class CompanyPlan:
    plan: valuation.Plan
    chance: Decimal
    times: Decimal
    weighted: Decimal  # el plan y el caso base, según la probabilidad
    reason: str
    figures: list[str]


@dataclass(frozen=True)
class Multiple:
    paid: Decimal
    times: Decimal | None
    per_share: Decimal | None
    reason: str
    figures: list[str]


@dataclass(frozen=True)
class PriceYear:
    label: str
    oil: Decimal
    gas: Decimal
    gas_eur: Decimal | None  # €/MWh


@dataclass
class Contrast:
    market: AtMarket | None = None
    published: Published | None = None
    low_rate: LowRate | None = None
    start: valuation.Start | None = None
    asides: list[Aside] = field(default_factory=list)
    plan: CompanyPlan | None = None
    multiple: Multiple | None = None
    years: list[PriceYear] = field(default_factory=list)
    gas: list[tuple[Decimal, Decimal, list[Decimal]]] = field(default_factory=list)
    gas_spot: tuple[Spot, Decimal] | None = None

    def __bool__(self) -> bool:
        return bool(
            self.market or self.published or self.asides or self.plan or self.multiple
            or self.years or self.low_rate or self.start
        )


def _number(value: object) -> Decimal:
    return Decimal(str(value or 0))


def _aside(answer: Mapping[str, Any], x: Inputs | Oil) -> list[Aside]:
    out = []
    for item in answer.get("aparte") or []:
        worth, chance = _number(item["valor"]), _number(item["probabilidad"])
        if worth <= 0:
            continue
        if not 0 <= chance <= 100:
            raise ValuationError(f"Probabilidad de «{item['nombre']}»: entre 0 y 100 %.")
        out.append(Aside(
            item["nombre"], worth, chance, worth * chance / 100 / x.shares * x.fx, item["motivo"],
            item["cifras"],
        ))
    return out


def _published(answer: Mapping[str, Any], x: Inputs | Oil) -> Published | None:
    said = answer.get("publicado") or {}
    theirs = _number(said.get("valor"))
    if theirs <= 0:
        return None
    price = _number(said["precio"]) or x.price
    discount, taxed = _number(said["descuento"]), said["impuestos"] == "después"
    if price < 0 or not 0 <= discount < 100:
        raise ValuationError("Valor publicado: revisa su precio y su rentabilidad exigida.")
    return Published(
        theirs, valuation.value(x).project, valuation.like_published(x, price, discount, taxed),
        price, discount, taxed, said["motivo"], said["cifras"],
    )


def _plan(answer: Mapping[str, Any], x: Inputs | Oil) -> CompanyPlan | None:
    said = answer.get("plan") or {}
    if not said.get("rate") or not isinstance(x, Oil):
        return None
    chance, times = _number(said["probabilidad"]), _number(said["multiplo"])
    if not 0 <= chance <= 100 or times <= 0:
        raise ValuationError(
            "Plan de la compañía: probabilidad entre 0 y 100 %, y un múltiplo mayor que cero."
        )
    try:
        y = valuation.read({
            **valuation.write(x), **{k: said[k] for k in ("rate", "drilling", "cost")},
            "reserves": 1_000_000,  # el plan cuenta con recursos que aún no son reservas
        })
    except ValuationError as exc:
        raise ValuationError(f"Plan de la compañía: {exc}") from exc
    assert isinstance(y, Oil)
    plan = valuation.company_plan(x, y.rate, y.drilling, y.cost, times)
    base = valuation.value(x).per_share
    return CompanyPlan(
        plan, chance, times, (plan.per_share * chance + base * (100 - chance)) / 100,
        said["motivo"], said["cifras"],
    )


def _multiple(answer: Mapping[str, Any], x: Inputs | Oil) -> Multiple | None:
    paid = valuation.paid_multiple(x)
    if paid is None:
        return None
    said = answer.get("multiplo") or {}
    times = _number(said.get("valor"))
    if times <= 0:
        return Multiple(paid, None, None, "", [])
    return Multiple(paid, times, valuation.at_multiple(x, times), said["motivo"], said["cifras"])


def _euros(gas: Decimal, usd_per_eur: Decimal) -> Decimal:
    return gas / MWH / usd_per_eur


def _years(x: Oil, usd_per_eur: Decimal | None) -> list[PriceYear]:
    count = max(len(x.oil_price), len(x.gas_price))
    out = []
    for i in range(count):
        oil, gas = (s[min(i, len(s) - 1)] for s in (x.oil_price, x.gas_price))
        out.append(PriceYear(
            str(i + 1), oil, gas, _euros(gas, usd_per_eur) if usd_per_eur else None,
        ))
    return out


def build(
    answer: Mapping[str, Any], scenarios: Mapping[str, Inputs | Oil],
    spots: Mapping[str, Spot] | None = None, metal: str = "", usd_per_eur: Decimal | None = None,
) -> Contrast:
    """Los contrastes del caso base. Un dato imposible lanza `ValuationError`."""
    x, spots = scenarios["base"], spots or {}
    out = Contrast(
        published=_published(answer, x), asides=_aside(answer, x), plan=_plan(answer, x),
        multiple=_multiple(answer, x), start=valuation.at_start(x),
    )
    if isinstance(x, Oil):
        european = bool(x.gas) and x.gas_price[-1] >= EUROPEAN and usd_per_eur is not None
        out.years = _years(x, usd_per_eur if european else None)
        if european and usd_per_eur:
            for level in GAS_LEVELS:
                price = level * MWH * usd_per_eur
                out.gas.append((level, price, [
                    valuation.value(replace(y, gas_price=(price,))).per_share
                    for y in scenarios.values() if isinstance(y, Oil)
                ]))
            if spot := spots.get("gas_ue"):
                out.gas_spot = spot, _euros(spot.price, usd_per_eur)
        return out
    metal = answer.get("metal") or metal
    if metal in PRECIOUS and x.discount > valuation.LOW:
        out.low_rate = LowRate(valuation.LOW, x.discount, valuation.at_low_rate(x))
    spot = spots.get(metal)
    # Un precio de otro orden es otro metal u otra unidad: mejor no decir nada.
    if spot and Decimal("0.4") < spot.price / x.price < Decimal("2.5"):
        out.market = AtMarket(
            spot, x.price, valuation.value(valuation.at(x, spot.price)).per_share)
    return out


def summary(c: Contrast) -> dict[str, Any]:
    """Lo que leen el contrario, el auditor y quien escribe la portada."""
    out: dict[str, Any] = {}
    if p := c.published:
        out["valor_publicado_del_proyecto"] = {
            "publicado_millones_usd": f"{p.theirs:.0f}",
            "el_nuestro_con_su_precio_y_su_tasa": f"{p.same:.0f}",
            "diferencia": f"{p.gap * 100:.0f} %",
            "aviso": "Nos alejamos más de un 20 %: hay que explicar por qué." if p.far else "",
        }
    if c.low_rate:
        out["por_accion_con_la_rentabilidad_habitual_del_oro"] = f"{c.low_rate.per_share:.2f}"
    if c.start and c.start.back is not None:
        out["años_de_produccion_para_recuperar_la_inversion"] = f"{c.start.back:.1f}"
    if c.asides:
        out["sin_contar_en_el_valor"] = [
            {"nombre": a.name, "por_accion_segun_su_probabilidad": f"{a.per_share:.2f}"}
            for a in c.asides
        ]
    if c.plan:
        out["plan_de_la_compania"] = {
            "por_accion_si_se_cumple": f"{c.plan.plan.per_share:.2f}",
            "probabilidad": f"{c.plan.chance:.0f} %",
            "por_accion_ponderado_con_el_caso_base": f"{c.plan.weighted:.2f}",
        }
    if c.multiple:
        out["veces_que_se_paga_el_flujo_del_primer_año"] = f"{c.multiple.paid:.1f}"
        if c.multiple.per_share is not None:
            out["por_accion_con_el_multiplo_de_comparables"] = f"{c.multiple.per_share:.2f}"
    return out


def check(answer: Mapping[str, Any], scenarios: Mapping[str, Inputs | Oil]) -> str:
    """Por qué no se pueden calcular los contrastes, para que el valorador los corrija."""
    try:
        build(answer, scenarios)
    except ValuationError as exc:
        return str(exc)
    return ""

