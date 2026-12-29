"""Los ajustes de cada persona para sus análisis: qué puede cambiar y qué no.

Hay dos clases, y se tratan de forma distinta:

- Los supuestos con número (rentabilidad exigida, precio de los metales) los pone el programa en las
  cuentas, después de que conteste la IA. No dependen de que haga caso.
- La prudencia y las instrucciones escritas van en el encargo de los agentes que opinan. Los que
  copian cifras y los que revisan no las reciben: así no se puede pedir que se inventen un dato ni
  que se calle una pega. Las citas y las cuentas las sigue comprobando el programa.

Cada análisis guarda en `steps["criterios"]` los ajustes con los que se hizo.
"""

from collections.abc import Mapping
from decimal import Decimal
from typing import Any

from . import i18n, manual

LONGEST = 1500
CAUTION = {
    "": "Equilibrado",
    "alta": "Muy prudente",
    "baja": "Más abierto al potencial",
}
# Nombre y límites razonables, en USD por onza o por libra. Un precio por tonelada queda fuera.
METALS: dict[str, tuple[str, int, int]] = {
    "oro": ("Oro", 200, 50_000), "plata": ("Plata", 2, 2_000), "cobre": ("Cobre", 1, 50),
    "platino": ("Platino", 100, 50_000), "niquel": ("Níquel", 1, 200),
    "estano": ("Estaño", 1, 300),
}
RATES = {
    "descuento": "Rentabilidad exigida a una minera",
    "descuento_petroleo": "Rentabilidad exigida a una petrolera",
}
MARGIN = Decimal(15)

OPINION = ("geologia", "finanzas", "riesgos", "valoracion", "caja")


def unit(metal: str) -> str:
    return "USD por libra" if metal in ("cobre", "niquel", "estano") else "USD por onza"


class CriteriaError(Exception):
    """El mensaje se enseña al usuario."""


# --- Lo que se guarda --------------------------------------------------------------------------


def _number(raw: str, label: str, low: int, high: int) -> str:
    try:
        value = manual.number(raw, label)
    except manual.ManualError as exc:
        raise CriteriaError(str(exc)) from exc
    if not low <= value <= high:
        raise CriteriaError(f"{label}: tiene que estar entre {low} y {high}.")
    return f"{value.normalize():f}"


def read(form: Mapping[str, str]) -> dict[str, Any]:
    """Lo escrito en el formulario. Lo vacío no se guarda: lo decide la IA, como siempre."""
    out: dict[str, Any] = {}
    for key, label in RATES.items():
        if raw := form.get(key, "").strip():
            out[key] = _number(raw, label, 1, 40)
    prices = {
        key: _number(raw, name, low, high) for key, (name, low, high) in METALS.items()
        if (raw := form.get(f"precio_{key}", "").strip())
    }
    if prices:
        out["precios"] = prices
        raw = form.get("margen", "").strip()
        out["margen"] = _number(raw, "Diferencia entre escenarios", 0, 60) if raw else str(MARGIN)
    caution = form.get("prudencia", "")
    if caution not in CAUTION:
        raise CriteriaError("Elige una prudencia de la lista.")
    if caution:
        out["prudencia"] = caution
    text = form.get("instrucciones", "").replace("\x00", "").replace("\r\n", "\n").strip()
    if len(text) > LONGEST:
        raise CriteriaError(f"Las instrucciones pasan de {LONGEST} caracteres.")
    if text:
        out["instrucciones"] = text
    return out


def typed(c: Mapping[str, Any]) -> dict[str, str]:
    """Lo guardado, con los nombres del formulario y los números del idioma de la pantalla."""
    def shown(value: str) -> str:
        return i18n.decimals(value.replace(".", ","))

    return {
        **{k: shown(c[k]) for k in (*RATES, "margen") if k in c},
        **{f"precio_{k}": shown(v) for k, v in (c.get("precios") or {}).items()},
        **{k: c[k] for k in ("prudencia", "instrucciones") if k in c},
    }


# --- Lo que hace el programa -------------------------------------------------------------------


def rate(c: Mapping[str, Any], oil: bool) -> str | None:
    return c.get("descuento_petroleo" if oil else "descuento")


def price(c: Mapping[str, Any], metal: str, scenario: str = "base") -> Decimal | None:
    """El precio de ese metal en un escenario. None si la persona no lo ha fijado."""
    fixed = (c.get("precios") or {}).get(metal)
    if fixed is None:
        return None
    step = Decimal(c.get("margen", MARGIN)) / 100
    return Decimal(fixed) * (1 + {"prudente": -step, "favorable": step}.get(scenario, Decimal(0)))


def impose(answer: dict[str, Any], c: Mapping[str, Any], oil: bool) -> dict[str, Any]:
    """Pone los supuestos de la persona en lo que propuso la IA para valorar o para la caja."""
    wanted = rate(c, oil)
    if (mine := answer.get("mina")) and wanted and mine["aplica"] == "sí":
        answer = {**answer, "mina": {**mine, "descuento": float(wanted)}}
    if "base" not in answer:
        return answer
    out = dict(answer)
    for name in ("prudente", "base", "favorable"):
        change: dict[str, float] = {"discount": float(wanted)} if wanted else {}
        if not oil and (fixed := price(c, answer.get("metal", ""), name)):
            change["price"] = float(fixed)
        out[name] = {**answer[name], **change}
    return out


def imposed(steps: Mapping[str, Any]) -> dict[str, str]:
    """Supuestos del caso base que ha fijado la persona, con el nombre que tienen en las cuentas."""
    c, answer = steps.get("criterios") or {}, steps.get("valoracion") or {}
    oil = steps.get("negocio") == "petroleo"
    out = {}
    if wanted := rate(c, oil):
        out["discount"] = wanted
    if not oil and (fixed := price(c, answer.get("metal", ""))):
        out["price"] = f"{fixed.normalize():f}"
    return out


# --- Lo que se enseña --------------------------------------------------------------------------


def lines(c: Mapping[str, Any]) -> list[tuple[str, str, str]]:
    """Nombre, número y unidad de cada supuesto fijado."""
    out = [(label, c[key], "% al año") for key, label in RATES.items() if key in c]
    for key, value in (c.get("precios") or {}).items():
        out.append((METALS[key][0], value, unit(key)))
    if c.get("precios"):
        out.append(("Diferencia entre escenarios", c["margen"], "%"))
    return out


def _guidance(c: Mapping[str, Any]) -> tuple[Any, Any]:
    return c.get("prudencia"), c.get("instrucciones")


def origin(steps: Mapping[str, Any]) -> dict[str, Any]:
    """Los ajustes con los que opinaron los especialistas, si no se repitieron con los de ahora."""
    if "criterios_informes" in steps:
        return steps["criterios_informes"]
    base = steps.get("base")
    if base and any((steps.get(r) or {}).get("heredado") for r in OPINION):
        return origin(base)
    return steps.get("criterios") or {}


def mixed(steps: Mapping[str, Any]) -> bool:
    """Algún especialista trabajó con otra prudencia u otras instrucciones."""
    return _guidance(origin(steps)) != _guidance(steps.get("criterios") or {})


def again(steps: Mapping[str, Any], c: Mapping[str, Any]) -> dict[str, Any]:
    """Los pasos de un análisis del que se van a repetir los últimos agentes con otros ajustes."""
    before = origin(steps)
    out = {k: v for k, v in steps.items() if k != "criterios_informes"}
    out["criterios"] = dict(c)
    if _guidance(before) != _guidance(c):
        out["criterios_informes"] = before
    return out
