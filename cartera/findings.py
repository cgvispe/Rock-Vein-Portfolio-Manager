"""Geología, recursos y reservas que la IA copia de los documentos de una compañía.

La IA solo propone. Cada dato trae la frase o la fila de la que sale, y el programa comprueba que
está en un documento abierto en esa misma respuesta, que nombra el proyecto y que todas las cifras
son las de esa fila. Si se publican toneladas, ley y contenido, tienen que cuadrar entre sí: así se
descubre una unidad mal leída. Lo que no pasa se descarta sin corregirlo.
"""

import base64
import io
import json
import logging
import re
import time
from collections import Counter
from datetime import date
from typing import Any
from urllib.parse import unquote, urlsplit

from pypdf import PdfReader
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import ai, companies, gather
from .companies import Finding
from .models import ProjectFact, User

log = logging.getLogger(__name__)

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
# Como los escribe a veces la IA, aunque se le pida el símbolo.
SYMBOLS = {
    "gold": "Au", "oro": "Au", "silver": "Ag", "plata": "Ag", "copper": "Cu", "cobre": "Cu",
    "zinc": "Zn", "lead": "Pb", "plomo": "Pb", "nickel": "Ni", "cobalt": "Co",
    "molybdenum": "Mo", "uranium": "U3O8", "lithium": "Li", "iron": "Fe", "tin": "Sn",
}
# Por qué se descarta un dato. La pantalla lo cuenta con sus palabras.
FORMAT, PAGE, TEXT, NAME, FIGURES = "formato", "pagina", "texto", "proyecto", "cifras"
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
    """Sin barras de tabla, marcas ni espacios de más, que cambian de una copia a otra.

    Entre dos cifras el espacio se conserva: «10 5.2» no es «105.2».
    """
    text = text.translate(str.maketrans("–—−’‘“”", "---''\"\""))
    text = re.sub(r"[\s|*_#`\\]+", " ", text).strip().casefold()
    return re.sub(r"(?<![\d.,]) | (?![\d.,])", "", text)


def _numbers(text: str) -> set[float]:
    return {float(x.replace(",", "")) for x in _NUMBER.findall(text)}


def _read(raw: Any, row: set[float]) -> float | None:
    """La cifra, solo si está en la fila. Vale con su unidad detrás, como «58.9 Mt»."""
    found = _NUMBER.findall(str(raw))
    value = float(found[0].replace(",", "")) if len(found) == 1 else 0
    return value if value and value in row else None


def _unit(raw: Any, units: Any) -> str:
    """La unidad como se guarda: «Koz», «Mlbs» y «gpt» son otras formas de escribirlas."""
    text = re.sub(r"\s", "", str(raw)).lower()
    text = {"gpt": "g/t", "lbs": "lb", "mlbs": "mlb", "klbs": "klb"}.get(text, text)
    return next((u for u in units if u.lower() == text), "")


def _pairs(raw: Any, units: Any, row: set[float]) -> list[tuple[str, float, str]] | None:
    """Metal, cifra y unidad. None si alguna no se puede comprobar."""
    out = []
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, list) or len(item) != 3:
            return None
        metal, figure, unit = str(item[0]).strip(), _read(item[1], row), _unit(item[2], units)
        metal = SYMBOLS.get(metal.lower(), metal)
        if metal not in METALS:
            continue  # los equivalentes, como AuEq, dependen de precios que cambian
        if figure is None or not unit:
            return None
        out.append((metal, figure, unit))
    return out


def figures(item: dict[str, Any]) -> dict[str, Any] | None:
    """Toneladas, leyes y contenido de una clase, si cada cifra está en su fila y cuadran."""
    row = _numbers(str(item.get("frase", "")))
    grades, held = _pairs(item.get("leyes"), GRAMS, row), _pairs(item.get("contenido"), HELD, row)
    if grades is None or held is None or not grades and not held:
        return None
    size = None
    if item.get("toneladas"):
        weight, unit = _read(item["toneladas"], row), _unit(item.get("unidad"), MILLIONS)
        words = f"{item.get('cabecera', '')} {item.get('frase', '')}"
        # Si hay ley y contenido del mismo metal, la cuenta de abajo ya comprueba la unidad.
        sure = {m for m, _, _ in grades} & {m for m, _, _ in held}
        if weight is None or not unit or not (sure or _WEIGHT.search(words)):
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
    row = _numbers(str(item.get("frase", "")))
    if not all(3 <= len(x) <= 140 and _numbers(x) <= row for x in out.values()):
        return None
    return {k: x[0].upper() + x[1:] for k, x in out.items()}


def pdf_text(data: str) -> str:
    """El texto de un PDF que ya venía en la respuesta. Vacío si no se deja leer.

    Un informe técnico pasa de 400 páginas: se deja de leer a los 45 segundos.
    """
    out, until = [], time.monotonic() + 45
    try:
        for page in PdfReader(io.BytesIO(base64.b64decode(data))).pages[:500] if data else []:
            out.append(page.extract_text())
            if time.monotonic() > until:
                break
    except Exception as exc:  # pypdf falla de muchas formas con un archivo roto
        log.info("Un PDF no se pudo leer entero: %s", type(exc).__name__)
    return "\n".join(out)


def _items(text: str, lost: Counter[str]) -> list[dict[str, Any]]:
    """Los datos que trae la respuesta, vayan en una línea o en varias."""
    out, decoder, end = [], json.JSONDecoder(), 0
    for found in re.finditer(r"DATO\W*?(?=\{)|(?=\{\s*\"n\"\s*:)", text):
        if found.end() < end:
            continue
        try:
            item, end = decoder.raw_decode(text, found.end())
        except ValueError:
            lost[FORMAT] += 1
            continue
        out.append(item)
    return out


def _plain(url: str) -> str:
    """La dirección sin lo que cambia al copiarla: «www.», la barra final y el ancla."""
    try:
        x = urlsplit(url)
        host = (x.hostname or "").removeprefix("www.")
    except ValueError:
        return url
    return f"{x.scheme}://{host}{unquote(x.path).rstrip('/')}?{x.query}"


def ours(reply: ai.Browsed, url: str, sites: list[str]) -> str:
    """La dirección tal como se abrió en esta respuesta, si es oficial. Si no, vacía.

    Un archivo en otro alojamiento vale si la web oficial lo enlaza o redirige a él.
    """
    names = {_plain(u): u for u in reply.opened}
    moved = {_plain(k): v for k, v in reply.asked.items() if v in reply.opened}
    if not (found := names.get(_plain(url)) or moved.get(_plain(url))):
        return ""
    linked = found in reply.pages or any(
        v == found and gather.allowed(k, sites) for k, v in reply.asked.items())
    return found if gather.allowed(found, sites) or (
        gather.allowed(found, list(gather.FILES)) and linked) else ""


def _named(
    project: companies.Project, wanted: list[companies.Project], quoted: str, url: str, title: str,
) -> bool:
    """¿Es de ese proyecto? Lo dice lo citado o, si no nombra otro, el título de la página."""
    if companies.names(project, quoted):
        return True
    if any(companies.names(p, quoted) for p in wanted if p.key != project.key):
        return False
    return companies.names(project, f"{unquote(urlsplit(url).path)} {title}")


def _dated(raw: Any, text: str) -> date | None:
    """La fecha, si el documento nombra ese año y ya ha pasado."""
    try:
        found = date.fromisoformat(str(raw))
    except ValueError:
        return None
    return found if str(found.year) in text and found <= date.today() else None


def read(
    reply: ai.Browsed, wanted: list[companies.Project], sites: list[str],
    lost: Counter[str] | None = None,
) -> dict[str, dict[str, Finding]]:
    """Los datos que se pueden comprobar, por proyecto y clase. En `lost`, por qué cae el resto."""
    out: dict[str, dict[str, Finding]] = {}
    lost = Counter() if lost is None else lost
    cited, texts = flat(" ".join(q.text for q in reply.quotes)), dict[str, str]()
    for item in _items(reply.text, lost):
        number, kind = str(item.get("n")), str(item.get("dato"))
        if not re.fullmatch(r"[1-9]\d?", number) or int(number) > len(wanted) or (
            kind not in GROUPS
        ):
            lost[FORMAT] += 1
            continue
        project = wanted[int(number) - 1]
        if kind in out.get(project.key, {}):
            continue
        if not (url := ours(reply, str(item.get("url")), sites)):
            lost[PAGE] += 1
            continue
        if url not in texts:
            texts[url] = flat(reply.opened[url] or pdf_text(reply.files.get(url, "")))
        # De un PDF valen también los fragmentos que la API cita: a veces salen más ordenados.
        text = texts[url] if reply.opened[url] else f"{texts[url]} \n {cited}"
        copied = {k: str(item.get(k) or "").strip() for k in ("titulo", "cabecera", "frase")}
        if not flat(copied["frase"]) or flat(copied["frase"]) not in text:
            lost[TEXT] += 1
            continue
        # Un título o una cabecera que no están tal cual no cuentan, pero la fila sí está.
        copied = {k: x if flat(x) in text else "" for k, x in copied.items()}
        parts = [x for x in copied.values() if x]
        if not _named(project, wanted, " ".join(parts), url, reply.titles.get(url, "")):
            lost[NAME] += 1
            continue
        checked = item | copied
        value = words_of(checked) if kind in TEXTS else figures(checked)
        if value is None:
            lost[FIGURES] += 1
            continue
        out.setdefault(project.key, {})[kind] = Finding(
            kind, value, _dated(item.get("fecha"), text), url,
            " · ".join(parts)[:900], project.country, date.today())
    return out


# --- Lo guardado -------------------------------------------------------------------------------


def save(
    session: Session, user_id: int, company_key: str, project: companies.Project,
    found: dict[str, Finding], searched: bool = True,
) -> None:
    """Sustituye lo que vuelve a aparecer y deja lo demás.

    Con `searched` apunta que ya se ha buscado. Si la búsqueda se cortó, no: hay que repetirla.
    """
    today = date.today()
    seen = Finding(SEEN, {}, None, "", "", project.country, today)
    old = {x.kind: x for x in session.scalars(select(ProjectFact).where(
        ProjectFact.user_id == user_id, ProjectFact.company_key == company_key,
        ProjectFact.project_key == project.key))}
    for groups in (RESOURCES, RESERVES):
        if set(groups) & set(found):  # una estimación nueva retira entera la anterior
            for kind in set(groups) & set(old) - set(found):
                session.delete(old.pop(kind))
    for kind, x in {**found, **({SEEN: seen} if searched else {})}.items():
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
