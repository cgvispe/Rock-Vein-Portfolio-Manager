"""Los capítulos de un análisis y su semáforo.

El color lo pone el programa con reglas fijas sobre lo que ya dicen las cuentas y los agentes: no se
pide otra respuesta a la IA ni cuesta nada. Están explicadas en `docs/agentes.md` y en la ayuda.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from . import agents, outlook, remarks, report
from .models import Analysis

GOOD, CARE, BAD, NONE = "bien", "atención", "mal", "sin datos"
WORST = (BAD, CARE, GOOD)  # de peor a mejor
VERDICTS = {
    "resiste": (GOOD, "La tesis resiste"),
    "resiste con condiciones": (CARE, "La tesis resiste con condiciones"),
    "no resiste": (BAD, "La tesis no resiste"),
}
AUDITS = {
    "aprobado": (GOOD, "Aprobado por el auditor"),
    "aprobado con salvedades": (CARE, "Aprobado con salvedades"),
    "rechazado": (BAD, "Rechazado por el auditor"),
}


@dataclass(frozen=True)
class Chapter:
    name: str
    tone: str
    text: str

    @property
    def light(self) -> str:
        """El color con su nombre, para quien no lo ve."""
        return {GOOD: "Verde", CARE: "Ámbar", BAD: "Rojo"}.get(self.tone, "Gris")


def balance(answer: Mapping[str, Any]) -> tuple[str, str]:
    """Lo que un especialista ve a favor y en contra, sin contar lo que no tiene respaldo."""
    effects = [c.get("efecto") for c in answer["afirmaciones"] if not c.get("sin_respaldo")]
    good, bad = effects.count("a favor"), effects.count("en contra")
    if not good and not bad:
        return NONE, "Sin datos para decidir"
    text = f"{good} a favor y {bad} en contra"
    if good > bad and answer.get("confianza") != "baja":
        return GOOD, text
    return (BAD if not good and bad > 1 else CARE), text


def _worth(a: Analysis) -> tuple[str, str]:
    if found := report.worth(a):
        gap = round((found.base / found.price - 1) * 100)
        sign = "+" if gap > 0 else "−" if gap else ""
        return found.tone, f"{sign}{abs(gap)} % frente al precio"
    if guess := agents.guess(a):
        tone = BAD if a.share_price > guess.high else GOOD if a.share_price < guess.low else CARE
        return tone, "Solo una estimación por supuestos"
    return NONE, "Sin valorar"


def _company(steps: Mapping[str, Any]) -> tuple[str, str]:
    answer = steps.get(agents.COMPANY.key)
    score = outlook.team(answer).score if answer else None
    if score is None:
        return NONE, "Sin nota de la dirección"
    return GOOD if score >= 7 else CARE if score >= 4 else BAD, f"Dirección: {score} de 10"


def _money(steps: Mapping[str, Any], front: Mapping[str, Any] | None) -> tuple[str, str]:
    if not front:
        return balance(steps["finanzas"]) if "finanzas" in steps else (NONE, "Sin datos")
    # La peor de las dos respuestas de la portada: si genera dinero y si puede pagar.
    known = [front[k] for k in ("pagos", "dinero") if front[k]["tono"] in WORST]
    if not known:
        return NONE, "Sin datos para decidir"
    worst = min(known, key=lambda x: WORST.index(x["tono"]))
    if worst["tono"] == GOOD and any(
        x["probabilidad"] == "alta" and x["impacto"] == "alto" for x in front.get("riesgos") or []
    ):
        return CARE, "Con un riesgo alto y probable"
    return worst["tono"], worst["respuesta"]


def build(
    a: Analysis, front: Mapping[str, Any] | None, shown: Iterable[str] = remarks.PARTS
) -> dict[str, Chapter]:
    """Cada capítulo con su color y una frase. `front` es la portada en el idioma que se lee."""
    steps = a.steps
    found = {
        "resumen": VERDICTS.get((steps.get("contrario") or {}).get("veredicto", "")),
        "valoracion": _worth(a), "compania": _company(steps),
        "geologia": balance(steps["geologia"]) if "geologia" in steps else None,
        "finanzas": _money(steps, front),
        "comprobaciones": AUDITS.get((steps.get("auditor") or {}).get("veredicto", "")),
    }
    return {
        k: Chapter(remarks.PARTS[k], *(found[k] or (NONE, "Sin datos para decidir")))
        for k in remarks.PARTS if k in shown
    }


def present(a: Analysis) -> list[str]:
    """Los capítulos que tienen algo que enseñar. Terminado, todos; a medias, los que haya."""
    if a.status == agents.DONE:
        return list(remarks.PARTS)
    needs = {
        "valoracion": ("valoracion", "caja"), "compania": (agents.COMPANY.key, "historico"),
        "geologia": ("geologia",), "finanzas": ("finanzas", "riesgos"),
        "comprobaciones": ("datos", "contrario", "auditor"),
    }
    return [k for k, steps in needs.items() if any(x in a.steps for x in steps)]


def confidence(a: Analysis) -> str:
    """La menor de las que declaran los especialistas."""
    found = {a.steps[k]["confianza"] for k in ("geologia", "finanzas", "riesgos") if k in a.steps}
    return next((x for x in ("baja", "media", "alta") if x in found), "")

