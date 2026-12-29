"""La compañía por fuera de sus sondeos: fase, camino hasta producir, accionistas y dirección.

Un agente copia lo que dicen los documentos, con su cita. Aquí se comprueba esa cita y se hace lo
demás sin IA: qué pasos no ha anunciado la compañía, qué fechas no cuadran, quién podría frenar una
compra y qué nota sale de los criterios del equipo directivo. Lo que no se publica se dice; no se
rellena.
"""

import math
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any

from .geology import plain

EMPTY: dict[str, Any] = {
    "fase": {"estado": "no consta", "detalle": "", "cifras": []}, "estudios": [], "pasos": [],
    "accionistas": [], "defensas": [], "directivos": [], "criterios": [],
}
# Las etapas de la curva de Lassonde, en orden. El paso del descubrimiento a los estudios es donde
# la acción suele caer: ya no hay titulares y todavía no hay ingresos.
PHASES = ("concepto", "predescubrimiento", "descubrimiento", "viabilidad", "desarrollo",
          "arranque", "agotamiento")
STEPS = ("sondeos", "recurso", "preliminar", "previabilidad", "viabilidad", "permisos",
         "financiacion", "construccion", "produccion")
INSIDERS, MINER, STATE = "dirección", "minera", "estado"
CRITERIA = ("descubrimientos", "minas", "fase", "acciones", "financiacion", "plazos")
POINTS = {"bien": 2, "regular": 1, "mal": 0}
ENOUGH = 3  # criterios con datos para poner una nota
# Parte del capital que puede frenar una compra pactada, según la mayoría que se suele exigir: dos
# tercios de los votos en Canadá, tres cuartos en Australia y el Reino Unido, la mitad en EE. UU.
BLOCKS = {"CAD": 100 / 3, "AUD": 25.0, "GBP": 25.0}
MAJORITY = 50.0
# Con menos de estas acciones propias, la dirección gana poco si la acción sube.
OWN_GOOD, OWN_FAIR = 10, 3


def quoted(texts: Sequence[str], source: int, quote: str, amount: str | None = None) -> str:
    """Por qué no vale una cita, o vacío si está en su documento y contiene la cifra."""
    text = plain(quote)
    if not 1 <= source <= len(texts):
        return "El documento no existe."
    if len(text) < 8 or text not in texts[source - 1]:
        return "La cita no aparece en el documento."
    if amount is not None:
        value = plain(amount)
        if not re.search(r"\d", value) or not re.search(
            rf"(?<![\d.,]){re.escape(value)}(?![.,]?\d)", text
        ):
            return "La cita no contiene esa cifra."
    return ""


def percent(text: str) -> float | None:
    """«19,2» o «19.2 %». Ningún porcentaje lleva millares."""
    found = re.fullmatch(r"\s*(\d{1,3}(?:[.,]\d+)?)\s*%?\s*", text)
    value = float(found[1].replace(",", ".")) if found else None
    return value if value is not None and 0 < value <= 100 else None


def problem(answer: dict[str, Any], stage: str) -> str:
    """La fase no puede contradecir lo que el geólogo dice de la mina."""
    phase = answer["fase"]["estado"]
    if phase == "no consta" or stage not in ("sin estudio", "con estudio", "produce"):
        return ""
    allowed = {"sin estudio": PHASES[:4], "con estudio": PHASES[3:6], "produce": PHASES[5:]}[stage]
    return "" if phase in allowed else (
        f"La fase no casa con la geología, que dice «{stage}». Solo puede ser: "
        f"{', '.join(allowed)} o no consta."
    )


def _month(text: str, quote: str) -> str:
    """El mes, si la cita nombra ese año. Un plazo relativo no se convierte en fecha."""
    ok = re.fullmatch(r"(20\d\d)-(0[1-9]|1[0-2])", text)
    return text if ok and re.search(rf"(?<!\d){ok[1]}(?!\d)", quote) else ""


def _studies(rows: list[dict], texts: Sequence[str]) -> tuple[list[dict], int]:
    """Los estudios con cita verdadera y, de cada uno, solo los datos que la tienen."""
    good, dropped = [], 0
    for x in rows:
        if quoted(texts, x["fuente"], x["cita"]):
            dropped += 1 + len(x["datos"])
            continue
        facts: list[dict] = []
        for d in x["datos"]:
            repeated = d["concepto"] != "sensibilidad" and any(
                d["concepto"] == f["concepto"] and d["detalle"] == f["detalle"] for f in facts)
            if quoted(texts, x["fuente"], d["cita"], d["valor"].strip(" %$")):
                dropped += 1
            elif not repeated:
                facts.append(d)
        good.append({**x, "mes": _month(x["mes"], x["cita"]), "datos": facts})
    return good, dropped


def check(answer: dict[str, Any], bodies: Iterable[str], known: set[str]) -> dict[str, Any]:
    """Deja solo lo que tiene una cita verdadera y cuenta lo demás."""
    texts = [plain(b) for b in bodies]
    out: dict[str, Any] = {
        "fase": {**answer["fase"], "cifras": [c for c in answer["fase"]["cifras"] if c in known]}}
    out["estudios"], dropped = _studies(answer["estudios"], texts)
    for key in ("pasos", "accionistas", "defensas", "directivos", "criterios"):
        good, seen = [], set()
        for x in answer[key]:
            name = x.get("paso") or x.get("criterio") or plain(x.get("nombre", "")) or x["detalle"]
            silent = x.get("estado") == "no lo dice" or x.get("puntos") == "no consta"
            if silent or name in seen:
                continue
            amount = x["porcentaje"].strip(" %") if key == "accionistas" else None
            if quoted(texts, x["fuente"], x["cita"], amount) or (
                key == "accionistas" and percent(x["porcentaje"]) is None
            ):
                dropped += 1
                continue
            seen.add(name)
            good.append({**x, "mes": _month(x["mes"], x["cita"])} if key == "pasos" else x)
        out[key] = good
    return {**out, "descartados": dropped}


# --- El camino hasta producir ------------------------------------------------------------------


@dataclass(frozen=True)
class Step:
    key: str
    state: str  # hecho, en marcha, previsto o «no lo dice»
    month: str
    detail: str
    source: int
    warning: str = ""  # late: el plazo ya pasó; order: antes que un paso anterior


def steps(answer: dict[str, Any], today: date) -> list[Step]:
    """Todos los pasos hasta producir, también los que la compañía no menciona."""
    found = {x["paso"]: x for x in answer["pasos"]}
    out, last = [], ""
    for key in STEPS:
        x = found.get(key)
        if x is None:
            out.append(Step(key, "no lo dice", "", "", 0))
            continue
        month, warning = x["mes"], ""
        if month and x["estado"] != "hecho":
            if month < f"{today:%Y-%m}":
                warning = "late"
            # Sondear, tramitar permisos y buscar dinero se solapan con lo demás.
            elif key not in ("sondeos", "permisos", "financiacion"):
                warning = "order" if month < last else ""
                last = max(last, month)
        out.append(Step(key, x["estado"], month, x["detalle"], x["fuente"], warning))
    return out


# --- Accionistas -------------------------------------------------------------------------------


@dataclass(frozen=True)
class Slice:
    name: str
    kind: str  # vacío en lo que no se sabe de quién es
    share: float
    path: str
    source: int = 0


@dataclass(frozen=True)
class Owners:
    slices: list[Slice]
    known: float
    firm: float  # dirección, mineras y estados: los que no venden solo por el precio
    block: float
    verdict: str  # controlled, hard, negotiable, open o excess
    miner: str
    mixed: bool  # mezcla porcentajes con y sin opciones


def _arc(start: float, end: float) -> str:
    """Un trozo de anillo, de 0 a 1 desde arriba, en un dibujo de 200 por 200."""
    end = min(end, start + 0.99999)  # un círculo entero no se dibuja con un solo arco

    def at(part: float, radius: int) -> str:
        turn = 2 * math.pi * part
        return f"{100 + radius * math.sin(turn):.2f} {100 - radius * math.cos(turn):.2f}"

    large = int(end - start > 0.5)
    return (f"M{at(start, 96)}A96 96 0 {large} 1 {at(end, 96)}"
            f"L{at(end, 58)}A58 58 0 {large} 0 {at(start, 58)}Z")


def owners(answer: dict[str, Any], currency: str) -> Owners | None:
    """None si los documentos no nombran a ningún accionista."""
    rows = sorted(
        ((x, percent(x["porcentaje"]) or 0.0) for x in answer["accionistas"]), key=lambda r: -r[1])
    if not rows:
        return None
    known = sum(share for _, share in rows)
    firm = sum(share for x, share in rows if x["clase"] in (INSIDERS, MINER, STATE))
    block = BLOCKS.get(currency, MAJORITY)
    miner = next((x["nombre"] for x, _ in rows if x["clase"] == MINER), "")
    mixed = len({x["diluido"] for x, _ in rows}) > 1
    if known > 100:  # dos filas cuentan las mismas acciones: no se dibuja ni se opina
        return Owners([], known, firm, block, "excess", miner, mixed)
    if rows[0][1] >= MAJORITY:
        verdict = "controlled"
    elif firm >= block:
        verdict = "hard"
    else:
        verdict = "negotiable" if firm >= block / 2 else "open"
    slices, start = [], 0.0
    for x, share in rows:
        end = start + share / 100
        slices.append(Slice(x["nombre"], x["clase"], share, _arc(start, end), x["fuente"]))
        start = end
    if known < 99.95:
        slices.append(Slice("", "", 100 - known, _arc(start, 1.0)))
    return Owners(slices, known, firm, block, verdict, miner, mixed)


# --- Dirección ---------------------------------------------------------------------------------


@dataclass(frozen=True)
class Merit:
    key: str
    points: str  # bien, regular, mal o «no consta»
    detail: str = ""
    source: int = 0
    own: float | None = None  # lo que tiene la dirección, si la nota sale de ahí


@dataclass(frozen=True)
class Team:
    merits: list[Merit]
    score: int | None  # de 0 a 10; None si faltan criterios
    judged: int


def team(answer: dict[str, Any]) -> Team:
    said = {x["criterio"]: x for x in answer["criterios"]}
    own = sum(percent(x["porcentaje"]) or 0 for x in answer["accionistas"]
              if x["clase"] == INSIDERS)
    merits = []
    for key in CRITERIA:
        if key == "acciones":
            merits.append(Merit(key, "bien" if own >= OWN_GOOD else "regular" if own >= OWN_FAIR
                                else "mal", own=own) if own else Merit(key, "no consta"))
        elif x := said.get(key):
            merits.append(Merit(key, x["puntos"], x["detalle"], x["fuente"]))
        else:
            merits.append(Merit(key, "no consta"))
    points = [POINTS[m.points] for m in merits if m.points in POINTS]
    score = round(5 * sum(points) / len(points)) if len(points) >= ENOUGH else None
    return Team(merits, score, len(points))


def summary(answer: dict[str, Any], currency: str, today: date) -> dict[str, Any]:
    """Lo que reciben los agentes que revisan y quien escribe la portada."""
    held, people = owners(answer, currency), team(answer)
    return {
        "nota": "Cuentas del programa. La nota de la dirección sale solo de lo que publica la "
        "propia compañía.",
        "pasos_que_la_compañia_no_menciona": [
            s.key for s in steps(answer, today) if s.state == "no lo dice"],
        "capital_con_dueño_conocido_pct": None if held is None else f"{held.known:.1f}",
        "dirección_mineras_y_estados_pct": None if held is None else f"{held.firm:.1f}",
        "hace_falta_para_frenar_una_compra_pct": None if held is None else f"{held.block:.0f}",
        "nota_de_la_direccion_sobre_10": people.score,
        "criterios_con_datos": f"{people.judged} de {len(CRITERIA)}",
    }
