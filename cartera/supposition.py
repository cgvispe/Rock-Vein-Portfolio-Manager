"""Una estimación por supuestos para la minera que solo explora. No es una valoración.

Sin estudio económico no hay flujos que descontar. Lo que se hace aquí es lo que hacen los peritos
con un proyecto temprano: suponer cuánto metal podría haber, ponerle un tanto por ciento pequeño del
precio de mercado y multiplicar por la probabilidad de que salga. Con recursos publicados se usan
esos recursos y no se supone el tamaño. No se llama a la IA ni se envía nada.
"""

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from .geology import Study
from .valuation import ISSUE_COST, ZERO
from .venture import GRAMS_PER_OUNCE, POUNDS_PER_TONNE, PRECIOUS, Funds

CASES = ("prudente", "base", "favorable")
INFERRED, INDICATED = "inferidos", "medidos e indicados"
# Parte del precio del metal que se paga por un recurso sin extraer. Es la regla que usan informes
# periciales de Australia: SRK, «Valuation of Mineral Assets» (smedg.org.au), y la valoración de
# Pani que Lion Selection publicó en la ASX el 4 de agosto de 2020. A los medidos se les aplica la
# de los indicados, más baja, porque los documentos suelen darlos juntos.
YARDSTICK = {
    INFERRED: (Decimal("0.005"), Decimal("0.0075"), Decimal("0.01")),
    INDICATED: (Decimal("0.01"), Decimal("0.015"), Decimal("0.02")),
}
SYMBOLS = {"oro": "au", "plata": "ag", "platino": "pt", "paladio": "pd", "cobre": "cu",
           "zinc": "zn", "plomo": "pb", "niquel": "ni", "estano": "sn"}


@dataclass(frozen=True)
class Case:
    """Un escenario. Importes en millones de USD y metal en millones de onzas o de libras."""

    name: str
    asset: Decimal  # lo que valdría el metal si sale, ya multiplicado por la probabilidad
    raised: Decimal
    per_share: Decimal  # en la divisa de la acción
    metal: Decimal | None = None
    tonnes: Decimal | None = None  # millones


@dataclass(frozen=True)
class Estimate:
    kind: str  # «supuesto», si el tamaño se supone; «recursos», si está publicado
    metal: str  # vacío si hay varios
    price: Decimal | None
    cases: list[Case]
    needed: Decimal | None  # metal que haría falta para justificar el precio de hoy, sin riesgo
    warnings: list[str] = field(default_factory=list)
    drilled: float | None = None  # ley media de los tramos, si se compara

    @property
    def low(self) -> Decimal:
        return self.cases[0].per_share

    @property
    def base(self) -> Decimal:
        return self.cases[1].per_share

    @property
    def high(self) -> Decimal:
        return self.cases[2].per_share


def tonnes(x: dict[str, float]) -> Decimal:
    """Millones de toneladas: superficie por espesor, por densidad y por la parte con mineral."""
    area, thick, density, part = (
        Decimal(str(x[k])) for k in ("area", "espesor", "densidad", "continuidad"))
    return area * thick * density * part / 100


def metal(answer: dict[str, Any], x: dict[str, float]) -> Decimal:
    """Millones de onzas o de libras que tocan a la compañía."""
    grams = Decimal(str(x["ley"])) * (10_000 if answer["medida"] == "%" else 1)
    held = tonnes(x) * grams * Decimal(str(answer["participacion"])) / 100
    return held / GRAMS_PER_OUNCE if answer["metal"] in PRECIOUS else (
        held * POUNDS_PER_TONNE / 10**6)


def problem(answer: dict[str, Any] | None) -> str:
    """Por qué no se puede calcular, para que el agente lo corrija."""
    if not answer or answer["aplica"] != "sí":
        return ""
    if not 0 < answer["participacion"] <= 100:
        return "La participación va en tanto por ciento, de más de 0 a 100."
    limits = {"area": 1000, "espesor": 2000, "densidad": 8, "continuidad": 100,
              "ley": 100 if answer["medida"] == "%" else 1e4, "probabilidad": 100}
    rows = [answer[name] for name in CASES]
    for x in rows:
        for key, top in limits.items():
            if not 0 < x[key] <= top:
                return f"En `estimacion`, `{key}` debe ser mayor que 0 y no pasar de {top:g}."
        if not 0 <= x["gasto"] < 1e4:
            return "En `estimacion`, `gasto` va en millones de USD y no puede ser negativo."
    worth = [metal(answer, x) * Decimal(str(x["probabilidad"])) for x in rows]
    spend = [x["gasto"] for x in rows]
    if worth != sorted(worth) or spend != sorted(spend, reverse=True):
        return ("En `estimacion`, el metal por su probabilidad debe ir de menos a más, y el gasto, "
                "de más a menos: prudente, base y favorable.")
    return ""


def _case(f: Funds, rate: Decimal, name: str, asset: Decimal, spend: Decimal, **more: Any) -> Case:
    """Reparte entre las acciones. Lo que falte para llegar se pide al precio de hoy."""
    spare = f.net + f.sure - spend
    raised = max(-spare, ZERO) if spend else ZERO
    shares = f.shares + raised / (1 - ISSUE_COST) / f.price
    return Case(name, asset, raised, (asset + spare + raised) / shares * rate, **more)


def build(
    answer: dict[str, Any] | None, f: Funds | None, rate: Decimal, drilled: Study | None = None,
) -> Estimate | None:
    """None si no hay con qué estimar. Los precios del metal son los del día del análisis."""
    if not answer or f is None or f.ground is None:
        return None
    prices = {k: Decimal(v["precio"]) for k, v in answer.get("precios", {}).items()}
    if f.ground:
        counted = {k: g for k, g in f.ground.items() if k in prices}
        if not counted:
            return None
        cases = [_case(f, rate, name, sum((
            prices[k] * (g.inferred * YARDSTICK[INFERRED][i]
                         + (g.total - g.inferred) * YARDSTICK[INDICATED][i])
            for k, g in counted.items()), ZERO), ZERO) for i, name in enumerate(CASES)]
        only = next(iter(counted)) if len(counted) == 1 else ""
        return Estimate("recursos", only, prices.get(only), cases, None,
                        ["left"] if f.left or len(counted) < len(f.ground) else [])
    idea = answer.get("estimacion")
    # Con filas de recursos que no se han podido comprobar, suponer el tamaño sería taparlo.
    if f.left or not idea or idea["aplica"] != "sí" or problem(idea) or idea["metal"] not in prices:
        return None
    price, cases = prices[idea["metal"]], []
    for i, name in enumerate(CASES):
        x = idea[name]
        held = metal(idea, x)
        asset = held * price * YARDSTICK[INFERRED][i] * Decimal(str(x["probabilidad"])) / 100
        cases.append(_case(f, rate, name, asset, Decimal(str(x["gasto"])), metal=held,
                           tonnes=tonnes(x)))
    warnings, average = [], None
    if drilled and drilled.metal.lower() == SYMBOLS[idea["metal"]] and drilled.unit == idea[
        "medida"
    ]:
        average = drilled.average
        if idea["base"]["ley"] > average:
            warnings.append("rich")
    needed = f.paid / (price * YARDSTICK[INFERRED][1]) if f.paid > 0 else None
    return Estimate("supuesto", idea["metal"], price, cases, needed, warnings, average)


def summary(e: Estimate) -> dict[str, Any]:
    """Lo que reciben los agentes que revisan y quien escribe la portada."""
    return {
        "nota": "Estimación por supuestos, no una valoración: " + (
            "el tamaño y la ley se suponen, porque no hay recursos publicados."
            if e.kind == "supuesto" else
            "aplica a los recursos publicados un tanto por ciento del precio del metal.")
        + " En la divisa de la acción.",
        **{c.name: f"{c.per_share:.2f}" for c in e.cases},
        "avisos": e.warnings,
    }
