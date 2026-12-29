"""La caja de quien aún no produce: cuánto le dura y cuánto le falta.

Vale para una petrolera sin producción ni reservas y para una minera sin mina ni estudio económico.
No hay flujos que descontar, y un valor por acción sería inventado. En su lugar se mira lo que sí se
puede contar: el dinero que tiene, el que debe gastar en dos años, el que espera cobrar y lo que el
mercado paga por las prospecciones o los recursos. No se llama a la IA ni se envía nada.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from .prospects import Case
from .valuation import ISSUE_COST, ZERO

YEARS = 2  # lo que suele tardar una prospección en perforarse y saberse el resultado
GAS_TO_OIL = 6  # miles de millones de pies cúbicos por millón de barriles equivalentes
PRECIOUS = ("oro", "plata", "platino", "paladio")  # en onzas; los demás metales, en libras
GRAMS_PER_OUNCE = Decimal("31.1035")
POUNDS_PER_TONNE = Decimal("2204.62")


@dataclass
class Ground:
    """La parte de la compañía en un metal, sin extraer: millones de onzas o de libras."""

    total: Decimal = ZERO
    inferred: Decimal = ZERO

    @property
    def share(self) -> Decimal:
        return self.inferred / self.total


@dataclass(frozen=True)
class Funds:
    """Importes en millones de USD."""

    cash: Decimal
    debt: Decimal
    yearly: Decimal  # gastos generales y de mantener las licencias
    duties: Decimal  # pozos, pagos y vencimientos comprometidos en el plazo
    sure: Decimal  # lo que va a cobrar con seguridad
    hoped: Decimal  # lo que cobrará si se cumple alguna condición
    shares: Decimal  # millones
    price: Decimal  # USD por acción
    weighted: float | None  # millones de barriles equivalentes, por su probabilidad
    ground: dict[str, Ground] | None = None  # por metal; None en una petrolera
    left: int = 0  # recursos sin contar, porque no coinciden con las cifras o son de otro metal
    unknown: bool = False  # hay gastos que no se publican: lo que falta es, como poco, lo que sale

    @property
    def net(self) -> Decimal:
        return self.cash - self.debt

    @property
    def months(self) -> int | None:
        """Lo que dura la caja solo con los gastos fijos. None si no se conocen."""
        return int(self.cash / self.yearly * 12) if self.yearly else None

    def lacks(self, hoped: bool) -> Decimal:
        """Lo que falta para los dos años, contando o no con lo que aún no es seguro."""
        spend = self.yearly * YEARS + self.duties
        return max(spend - self.cash - self.sure - (self.hoped if hoped else ZERO), ZERO)

    def dilution(self, amount: Decimal) -> Decimal:
        """Qué parte de la compañía tendrían las acciones nuevas, vendidas al precio de hoy."""
        new = amount / (1 - ISSUE_COST) / self.price
        return new / (self.shares + new)

    @property
    def market(self) -> Decimal:
        return self.price * self.shares

    @property
    def paid(self) -> Decimal:
        """Lo que el mercado paga por encima de la caja neta: el precio de las prospecciones."""
        return self.market - self.net

    @property
    def per_barrel(self) -> Decimal | None:
        if not self.weighted or self.paid <= 0:
            return None
        return self.paid / Decimal(self.weighted)

    @property
    def per_unit(self) -> tuple[str, Decimal] | None:
        """USD por onza o libra en el suelo, solo si todo es de un metal: el precio no se reparte
        entre varios."""
        if self.left or not self.ground or len(self.ground) > 1 or self.paid <= 0:
            return None
        (metal, held), = self.ground.items()
        return metal, self.paid / held.total


def weighted(cases: Iterable[Case]) -> float | None:
    """La parte de la compañía en todo lo que falta por perforar. None si falta algún porcentaje."""
    total = 0.0
    for c in cases:
        if c.drilled:
            continue
        own = c.own(c.risked)
        if own is None:
            return None
        total += own / GAS_TO_OIL if c.fluid == "gas" else own
    return total or None


def _amounts(answer: dict[str, Any]) -> list[dict]:
    return [answer["caja"], answer["deuda"], answer["gasto_anual"], *answer["compromisos"],
            *answer["ingresos"]]


def _digits(text: str) -> str:
    """Las cifras que significan algo: 1.250.000 toneladas y 1,25 millones son el mismo dato."""
    return re.sub(r"\D", "", text).strip("0")


def missing(x: dict[str, Any], debt: bool = False) -> bool:
    """Un importe a cero es un dato que falta, no un gasto de cero. La deuda sí puede ser cero, si
    una cifra lo dice."""
    return not x["valor"] and not (debt and x["cifras"])


def check(answer: dict[str, Any], figures: dict[str, dict]) -> dict[str, Any]:
    """Quita las referencias que no existen y dice qué recursos coinciden con sus cifras."""
    for x in (*_amounts(answer), *answer.get("recursos", [])):
        x["cifras"] = [c for c in x["cifras"] if c in figures]
    for x in answer.get("recursos", []):
        text = " ; ".join(f"{figures[c]['valor']} ; {figures[c].get('cita', '')}"
                          for c in x["cifras"])
        # Con y sin espacios en los millares: en una tabla, el espacio separa columnas.
        seen = {_digits(n) for form in (r"\d+(?:[.,]\d+)*", r"\d{1,3}(?: \d{3})+(?!\d)")
                for n in re.findall(form, text)}
        x["comprobado"] = all(
            _digits(str(Decimal(str(x[k])))) in seen for k in ("toneladas", "ley"))
    return answer


def contained(x: dict[str, Any]) -> Decimal | None:
    """Metal en el suelo que toca a la compañía, en millones. None si no se sabe en qué medirlo."""
    if x["metal"] == "otro":
        return None
    grams = Decimal(str(x["ley"])) * (10_000 if x["medida"] == "%" else 1)
    metal = Decimal(str(x["toneladas"])) * grams * Decimal(str(x["participacion"])) / 100
    return metal / GRAMS_PER_OUNCE if x["metal"] in PRECIOUS else metal * POUNDS_PER_TONNE / 10**6


def _held(rows: list[dict]) -> tuple[dict[str, Ground], int]:
    out: dict[str, Ground] = {}
    left = 0
    for x in rows:
        amount = contained(x) if x.get("comprobado") else None
        if amount is None:
            left += 1
            continue
        held = out.setdefault(x["metal"], Ground())
        held.total += amount
        held.inferred += amount if x["clase"] == "inferidos" else ZERO
    return out, left


def problem(answer: dict[str, Any]) -> str:
    """Por qué no se pueden hacer las cuentas, para que el agente lo corrija."""
    if any(not 0 <= x["valor"] < 1e6 for x in _amounts(answer)):
        return "Los importes van en millones de USD y no pueden ser negativos."
    if not 0 < answer["acciones"] < 1e6:
        return "Las acciones van en millones y deben ser más de cero."
    for x in answer.get("recursos", []):
        if not (0 < x["toneladas"] < 1e5 and 0 < x["ley"] < (100 if x["medida"] == "%" else 1e5)
                and 0 < x["participacion"] <= 100):
            return ("Los recursos llevan millones de toneladas, una ley mayor que cero y una "
                    "participación de hasta 100.")
    return ""


def study(
    answer: dict[str, Any] | None, cases: Iterable[Case], share_price: Decimal, rate: Decimal,
) -> Funds | None:
    """`rate` son las unidades de la divisa de la acción por cada USD."""
    if not answer or problem(answer):
        return None

    def total(items: list[dict]) -> Decimal:
        return sum((Decimal(str(x["valor"])) for x in items), ZERO)

    ground, left = _held(answer["recursos"]) if "recursos" in answer else (None, 0)
    return Funds(
        total([answer["caja"]]), total([answer["deuda"]]), total([answer["gasto_anual"]]),
        total(answer["compromisos"]), total([x for x in answer["ingresos"] if x["seguro"] == "sí"]),
        total([x for x in answer["ingresos"] if x["seguro"] != "sí"]),
        Decimal(str(answer["acciones"])), share_price / rate, weighted(cases), ground, left,
        any(missing(x) for x in (answer["gasto_anual"], *answer["compromisos"])),
    )


def summary(f: Funds) -> dict[str, Any]:
    """Lo que reciben los agentes que revisan y quien escribe la portada."""
    sure, hoped = f.lacks(False), f.lacks(True)
    out: dict[str, Any] = {
        "nota": "Cuentas del programa, en millones de USD. No hay reservas ni un estudio económico "
        "que valorar: no hay valor por acción ni se puede decir si está cara o barata.",
        "caja_menos_deuda": f"{f.net:.1f}",
        "meses_que_dura_la_caja_solo_con_gastos_fijos": f.months,
        "falta_para_dos_años_con_lo_seguro": f"{sure:.1f}",
        "falta_para_dos_años_si_llega_todo": f"{hoped:.1f}",
        "dilucion_con_lo_seguro_pct": f"{f.dilution(sure) * 100:.0f}",
        "dilucion_si_llega_todo_pct": f"{f.dilution(hoped) * 100:.0f}",
        "hay_gastos_sin_publicar": "Sí: lo que falta es un mínimo. No digas que la caja llega."
        if f.unknown else "No",
        "valor_en_bolsa": f"{f.market:.1f}",
        "lo_que_paga_el_mercado_sobre_la_caja_neta": f"{f.paid:.1f}",
    }
    if f.ground is None:
        out["usd_por_barril_equivalente_ponderado"] = (
            None if f.per_barrel is None else f"{f.per_barrel:.2f}")
        return out
    out["metal_en_el_suelo"] = [
        {"metal": metal, "millones_de_onzas" if metal in PRECIOUS else "millones_de_libras":
            f"{held.total:.2f}", "inferido_pct": f"{held.share * 100:.0f}"}
        for metal, held in f.ground.items()
    ]
    out["recursos_sin_contar"] = f.left
    out["usd_por_onza_o_libra_en_el_suelo"] = (
        None if f.per_unit is None else f"{f.per_unit[1]:.3f}")
    return out
