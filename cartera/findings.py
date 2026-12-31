"""Geología, recursos y reservas que la IA copia de los documentos de una compañía.

La IA solo propone. Cada dato trae la frase o la fila de la que sale, y el programa comprueba que
está en un documento abierto en esa misma respuesta, que nombra el proyecto y que todas las cifras
son las de esa fila. Si se publican toneladas, ley y contenido, tienen que cuadrar entre sí: así se
descubre una unidad mal leída. Lo que no pasa se descarta sin corregirlo.
"""

import json
import re
from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import ai, companies, gather
from .companies import Finding
from .models import ProjectFact, User

# Los recursos y las reservas no se suman ni se mezclan: una reserva exige un estudio que diga que
# se puede extraer con beneficio.
RESERVES = {"PP": "Reservas probadas y probables", "P": "Reservas probadas",
            "PR": "Reservas probables"}
RESOURCES = {"MI": "Recursos medidos e indicados", "M": "Recursos medidos",
             "I": "Recursos indicados", "INF": "Recursos inferidos"}
TEXTS = {"tipo": "Tipo de depósito", "zona": "Sistema geológico", "rocas": "Rocas"}
SEEN = companies.SEEN
PLACE, KIND, GEOLOGY, RESOURCE, RESERVE = "ubicacion", "tipo", "geologia", "recursos", "reservas"
GROUPS = {"tipo": KIND, "zona": GEOLOGY, "rocas": GEOLOGY, **dict.fromkeys(RESOURCES, RESOURCE),
          **dict.fromkeys(RESERVES, RESERVE)}
# Antes de un estudio económico no puede haber reservas: no se paga por buscarlas.
WITH_RESERVES = {"Estudio económico", "Desarrollo", "Construcción", "Producción", "Parada"}

METALS = {
    "Au", "Ag", "Cu", "Zn", "Pb", "Ni", "Co", "Mo", "Fe", "Sn", "W", "WO3", "U", "U3O8", "Li",
    "Li2O", "TREO", "Pt", "Pd", "Rh", "Sb", "V2O5", "Nb2O5", "Ta2O5", "Mn", "P2O5", "K2O", "TiO2",
    "Cr2O3", "Al2O3", "ZrO2", "Cg", "Bi", "Te", "Ga", "Ge", "Sc",
}
GRAMS = {"g/t": 1.0, "ppm": 1.0, "%": 10_000.0}
MILLIONS = {"t": 1e-6, "kt": 1e-3, "Mt": 1.0}
# Unidad en la que se guarda y por cuánto se multiplica para llegar a ella.
HELD = {"oz": ("koz", 1e-3), "koz": ("koz", 1.0), "Moz": ("koz", 1e3), "lb": ("Mlb", 1e-6),
        "klb": ("Mlb", 1e-3), "Mlb": ("Mlb", 1.0), "t": ("kt", 1e-3), "kt": ("kt", 1.0),
        "Mt": ("kt", 1e3)}
TONNES = {"koz": 0.0311035, "Mlb": 453.592, "kt": 1000.0}
SLACK = 0.15  # la ley y las toneladas se publican redondeadas
_NUMBER = re.compile(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?")
_WEIGHT = re.compile(r"\b(?:tonnes?|tons?|toneladas|m?mt|kt|tonnage)\b|\(t\)", re.I)


def flat(text: str) -> str:
    """Sin las barras de las tablas ni los espacios de más, que cambian de una copia a otra."""
    return re.sub(r"[\s|*]+", " ", text.translate(str.maketrans("–—−’“”", "---'\"\""))
                  ).strip().casefold()


def _read(raw: Any, row: set[str]) -> float | None:
    """La cifra, solo si está escrita igual en la fila."""
    text = str(raw).strip()
    if not _NUMBER.fullmatch(text) or text not in row:
        return None
    return float(text.replace(",", "")) or None


def _pairs(raw: Any, units: Any, row: set[str]) -> list[tuple[str, float, str]] | None:
    """Metal, cifra y unidad. None si alguna no se puede comprobar."""
    out = []
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, list) or len(item) != 3:
            return None
        metal, figure, unit = str(item[0]), _read(item[1], row), str(item[2])
        if metal not in METALS:
            continue  # los equivalentes, como AuEq, dependen de precios que cambian
        if figure is None or unit not in units:
            return None
        out.append((metal, figure, unit))
    return out


def figures(item: dict[str, Any]) -> dict[str, Any] | None:
    """Toneladas, leyes y contenido de una clase, si cada cifra está en su fila y cuadran."""
    row = set(_NUMBER.findall(str(item.get("frase", ""))))
    grades, held = _pairs(item.get("leyes"), GRAMS, row), _pairs(item.get("contenido"), HELD, row)
    if grades is None or held is None or not grades and not held:
        return None
    size = None
    if item.get("toneladas"):
        weight, unit = _read(item["toneladas"], row), str(item.get("unidad"))
        words = f"{item.get('cabecera', '')} {item.get('frase', '')}"
        if weight is None or unit not in MILLIONS or not _WEIGHT.search(words):
            return None
        size = weight * MILLIONS[unit]
        if not 0.001 <= size <= 100_000:
            return None
    kept = [(m, v * HELD[u][1], HELD[u][0]) for m, v, u in held]
    grade = {m: v * GRAMS[u] for m, v, u in grades}
    if size:
        for metal, amount, unit in kept:
            if metal in grade and not (
                1 - SLACK <= amount * TONNES[unit] / (size * grade[metal]) <= 1 + SLACK
            ):
                return None
    return {
        "mt": round(size, 6) if size else None, "leyes": [list(x) for x in grades],
        "dentro": [[m, round(v, 6), u] for m, v, u in kept], "parte": item.get("parte") is True,
    }


def words_of(item: dict[str, Any]) -> dict[str, Any] | None:
    """Un dato de texto, en los dos idiomas y corto. Sus cifras tienen que estar en la frase."""
    out = {k: re.sub(r"\s+", " ", str(item.get(k) or "")).strip(" .") for k in ("es", "en")}
    row = set(_NUMBER.findall(str(item.get("frase", ""))))
    if not all(3 <= len(x) <= 140 and set(_NUMBER.findall(x)) <= row for x in out.values()):
        return None
    return {k: x[0].upper() + x[1:] for k, x in out.items()}


def _items(text: str) -> list[dict[str, Any]]:
    out = []
    for line in re.findall(r"^\W*DATO\s*\|\s*(\{.*\})\W*$", text, re.M):
        try:
            item = json.loads(line)
        except ValueError:
            continue
        if isinstance(item, dict):
            out.append(item)
    return out


def ours(reply: ai.Browsed, url: str, sites: list[str]) -> bool:
    """¿Se abrió en esta respuesta y es oficial? Un archivo en otro alojamiento, si lo enlazan."""
    return url in reply.opened and (gather.allowed(url, sites) or (
        gather.allowed(url, list(gather.FILES)) and url in reply.pages))


def _dated(raw: Any, text: str) -> date | None:
    """La fecha, si el documento nombra ese año y ya ha pasado."""
    try:
        found = date.fromisoformat(str(raw))
    except ValueError:
        return None
    return found if str(found.year) in text and found <= date.today() else None


def read(
    reply: ai.Browsed, wanted: list[companies.Project], sites: list[str],
) -> dict[str, dict[str, Finding]]:
    """Los datos que se pueden comprobar, por proyecto y clase."""
    out: dict[str, dict[str, Finding]] = {}
    cited = flat(" ".join(q.text for q in reply.quotes))
    for item in _items(reply.text):
        number, kind, url = item.get("n"), str(item.get("dato")), str(item.get("url"))
        if type(number) is not int or not 1 <= number <= len(wanted) or not ours(reply, url, sites):
            continue
        project = wanted[number - 1]
        # De una web se tiene todo el texto. De un PDF, solo lo que la API cita de él.
        text = flat(reply.opened[url]) or cited
        parts = [str(item.get(k) or "").strip() for k in ("titulo", "cabecera", "frase")]
        if not parts[2] or any(flat(x) not in text for x in parts if x):
            continue
        if not companies.names(project, " ".join(parts)) or kind in out.get(project.key, {}):
            continue
        value = words_of(item) if kind in TEXTS else (
            figures(item) if kind in RESOURCES | RESERVES else None)
        if value:
            out.setdefault(project.key, {})[kind] = Finding(
                kind, value, _dated(item.get("fecha"), text), url,
                " · ".join(x for x in parts if x)[:900], project.country, date.today())
    return out


# --- Lo guardado -------------------------------------------------------------------------------


def save(
    session: Session, user_id: int, company_key: str, project: companies.Project,
    found: dict[str, Finding],
) -> None:
    """Sustituye lo que vuelve a aparecer y deja lo demás. Apunta siempre que se ha buscado."""
    today = date.today()
    seen = Finding(SEEN, {}, None, "", "", project.country, today)
    old = {x.kind: x for x in session.scalars(select(ProjectFact).where(
        ProjectFact.user_id == user_id, ProjectFact.company_key == company_key,
        ProjectFact.project_key == project.key))}
    for groups in (RESOURCES, RESERVES):
        if set(groups) & set(found):  # una estimación nueva retira entera la anterior
            for kind in set(groups) & set(old) - set(found):
                session.delete(old.pop(kind))
    for kind, x in {**found, SEEN: seen}.items():
        row = old.get(kind)
        if row is None:
            row = ProjectFact(
                user_id=user_id, company_key=company_key, project_key=project.key, kind=kind)
            session.add(row)
        row.value, row.dated, row.source, row.quote = x.value, x.dated, x.source[:500], x.quote
        row.country, row.found_on = project.country, today


def forget(session: Session, user: User, company_key: str, project_key: str, kind: str) -> None:
    for row in session.scalars(select(ProjectFact).where(
        ProjectFact.user_id == user.id, ProjectFact.company_key == company_key,
        ProjectFact.project_key == project_key, ProjectFact.kind == kind,
    )):
        session.delete(row)
