"""Dónde está cada proyecto y qué se sabe de él, para el mapa.

Las posiciones vienen en un archivo con la aplicación, sacado de registros públicos y de algunos
informes técnicos, y se buscan en local: nadie sabe qué compañía se mira. Lo que no consta sale sin
situar, nunca en un sitio aproximado.

La geología y los recursos vienen igual, en otro archivo: tipo de yacimiento, edad y rocas, de las
tablas del USGS; la zona, del mapa geológico de Australia Occidental o de la compañía, y los
recursos, de lo que publica cada una. Lo que no consta no sale.
"""

import json
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any
from urllib.parse import quote

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import australia, companies, findings, geology, i18n, report, report_company
from .models import Analysis, User

DATA = Path(__file__).parent / "data" / "coordenadas.json"
GEOLOGY = Path(__file__).parent / "data" / "geologia.json"
ORIGINS = {
    companies.HAND: "La escribiste tú",
    companies.AI: "La encontró la IA en un documento oficial. Compruébala.",
}


@lru_cache
def _points() -> dict[str, list]:
    return json.loads(DATA.read_text(encoding="utf-8"))["puntos"]


@lru_cache
def _rocks() -> dict[str, dict]:
    return json.loads(GEOLOGY.read_text(encoding="utf-8"))


def _in_catalog(profile: companies.Profile, project: companies.Project) -> str | None:
    """Su clave, si sigue siendo el del catálogo. Con otro país, sus datos ya no valen."""
    base = profile.original(project.key)
    if profile.company is None or base is None or base.country != project.country:
        return None
    return f"{profile.company.key}/{project.key}"


def at(profile: companies.Profile, project: companies.Project) -> list[float] | None:
    """Latitud y longitud, o nada: la que escribió el usuario, la del catálogo o la de la IA.

    Si el usuario le cambió el país al proyecto, la que hubiera ya no vale.
    """
    own = own_place(project)
    if own and own.origin == companies.HAND:
        return list(own.at or ())
    found = _points().get(_in_catalog(profile, project) or "")
    return found[:2] if found else list(own.at or ()) if own else None


def own_place(project: companies.Project) -> companies.Place | None:
    """La ubicación que aporta el usuario, si sigue valiendo."""
    own = project.place
    return own if own and own.at and own.country == project.country else None


def _figure(value: float) -> str:
    """Con los decimales que hagan falta: 58,9 y 0,034, pero 675."""
    decimals = 0 if value >= 100 or value == int(value) else 1 if value >= 10 else 2
    if 0 < value < 0.1:
        decimals = 3
    return report.number(value, decimals, i18n.language())


def _content(metal: str, value: float, unit: str) -> str:
    if unit == "koz" and value >= 1000:
        value, unit = value / 1000, "Moz"
    return f"{_figure(value)} {unit} {metal}"


def _size(tonnes: float | None, grades: list, held: list) -> str:
    """«58,9 Mt · 1,07 g/t Au (2,03 Moz Au)», o lo que de ello se publique."""
    grade = ", ".join(
        f"{i18n.percent(_figure(v)) if u == '%' else f'{_figure(v)} {u}'} {m}"
        for m, v, u in grades)
    parts = ([f"{_figure(tonnes)} Mt"] if tonnes else []) + ([grade] if grade else [])
    text = " · ".join(parts)
    inside = ", ".join(_content(*x) for x in held)
    return f"{text} ({inside})" if text and inside else text or inside


def about(key: str) -> tuple[list[list[str]], str]:
    """Las filas de geología y recursos de un proyecto, y la página de donde salen los recursos."""
    row, language = _rocks()["proyectos"].get(key), i18n.language()
    if not row:
        return [], ""
    facts, kinds = [], {**geology.models(), **_rocks()["tipos"]}
    if "tipo" in row:
        facts.append([i18n.tr("Tipo de depósito"), kinds[row["tipo"]][language]])
    if "zona" in row:
        facts.append([i18n.tr("Sistema geológico"), row["zona"][language]])
    if "rocas" in row:
        rocks = row["rocas"][language]
        facts.append([i18n.tr("Rocas"), rocks[0].upper() + rocks[1:]])
    if "edad" in row:
        facts.append([i18n.tr("Edad"), i18n.tr("Unos {1} millones de años").replace(
            "{1}", _figure(row["edad"]))])
    if not (found := row.get("recursos")):
        return facts, ""
    facts += [[i18n.tr(findings.RESOURCES[k]), _size(mt, g, h)] for k, mt, g, h in found["filas"]]
    if found["fecha"]:
        facts.append([i18n.tr("Fecha de los recursos"),
                      i18n.day(date.fromisoformat(found["fecha"]))])
    if "parte" in found:
        facts.append([i18n.tr("Cifras de recursos"), i18n.tr("Solo el {1} de la compañía").replace(
            "{1}", i18n.percent(str(found["parte"])))])
    return facts, found["fuente"]


def geology_of(profile: companies.Profile, project: companies.Project) -> tuple[list, str]:
    return about(_in_catalog(profile, project) or "")


def _known(profile: companies.Profile, project: companies.Project) -> set[str]:
    """Los grupos de datos que ya da el catálogo."""
    row = _rocks()["proyectos"].get(_in_catalog(profile, project) or "", {})
    fields = {"tipo": findings.KIND, "zona": findings.GEOLOGY, "rocas": findings.GEOLOGY,
              "recursos": findings.RESOURCE}
    return {group for name, group in fields.items() if name in row}


def gaps(profile: companies.Profile, project: companies.Project) -> list[str]:
    """Los grupos de datos que faltan y que ese proyecto puede tener."""
    if not project.metals or set(project.metals) <= {*companies.FUELS, *companies.MADE}:
        return []
    have = _known(profile, project) | {
        findings.GROUPS[f.kind] for f in project.found if f.kind in findings.GROUPS}
    wanted = [findings.KIND, findings.GEOLOGY, findings.RESOURCE]
    if project.stage in findings.WITH_RESERVES:
        wanted.append(findings.RESERVE)
    return [x for x in wanted if x not in have]


def details(
    profile: companies.Profile, project: companies.Project,
) -> list[tuple[str, str, companies.Finding]]:
    """Lo que encontró la IA y el catálogo no da: nombre, valor y de dónde sale."""
    known, language, out = _known(profile, project), i18n.language(), []
    names = {**findings.TEXTS, **findings.RESERVES, **findings.RESOURCES}
    found = {f.kind: f for f in project.found}
    for kind, name in names.items():
        if (f := found.get(kind)) is None or findings.GROUPS[kind] in known:
            continue
        value = f.value[language] if kind in findings.TEXTS else _size(
            f.value["mt"], f.value["leyes"], f.value["dentro"])
        out.append((i18n.tr(name), value, f))
    return out


def _copied(
    profile: companies.Profile, project: companies.Project,
) -> list[list[str]]:
    """Las filas de `details` para el mapa, con la fecha de cada estimación."""
    rows = details(profile, project)
    if not rows:
        return []
    out = [["", i18n.tr("Lo copió la IA de documentos oficiales. Compruébalo.")]]
    dates: dict[str, companies.Finding] = {}
    for name, value, f in rows:
        out.append([name, value])
        dates.setdefault(findings.GROUPS[f.kind], f)
    for group, name in ((findings.RESERVE, "Fecha de las reservas"),
                        (findings.RESOURCE, "Fecha de los recursos")):
        if (first := dates.get(group)) and first.dated:
            out.append([i18n.tr(name), i18n.day(first.dated)])
    if any(f.value.get("parte") for _, _, f in rows):
        out.append([i18n.tr("Cifras de recursos"), i18n.tr("Solo la parte de la compañía")])
    return out


def studied(session: Session, user: User) -> dict[str, list[dict[str, Any]]]:
    """Los estudios económicos que encontró el último análisis de cada compañía."""
    return {
        key: studies or [] for key, studies in session.execute(
            select(Analysis.company_key, Analysis.steps["compania"]["estudios"])
            .where(Analysis.user_id == user.id, Analysis.status == "done")
            .order_by(Analysis.id)
        )
    }


def _same(a: str, b: str) -> bool:
    """El mismo sitio, aunque uno lleve «Mine» o «Project» detrás."""
    one, other = (companies.words(x) - {"mine", "project", "deposit", "mina"} for x in (a, b))
    return bool(one) and one == other


def payload(
    profile: companies.Profile, sheet: australia.Sheet | None = None,
    studies: list[dict[str, Any]] | None = None, mine: bool = True,
) -> list[dict[str, Any]]:
    """Los proyectos de una compañía, como los dibuja static/mapa.js.

    Con `mine`, la tiene o la sigue, y puede completar lo que falta.
    """
    out, page = [], f"/ubicaciones?compania={quote(profile.key)}"
    for p in profile.visible:
        facts, source = geology_of(profile, p)
        for r in sheet.resources if sheet and not source and p.country == "Australia" else []:
            if _same(r.place, p.name):
                kinds = ", ".join(i18n.tr(k).lower() for k in r.kinds)
                facts.append([i18n.tr("Recursos"), "; ".join(g.unescape() for g in r.grade)
                              + f" ({kinds})"])
        facts += (copied := _copied(profile, p))
        for x in studies or []:
            if _same(x["proyecto"], p.name):
                facts += report_company.key_figures(x, i18n.language())
        known = bool(facts)
        spot, own = at(profile, p), own_place(p)
        used = own if own and spot == list(own.at or ()) else None
        if used:
            facts.append([i18n.tr("Ubicación"), i18n.tr(ORIGINS[used.origin])])
        lacks = mine and (spot is None or bool(gaps(profile, p)))
        out.append({
            "name": p.name, "country": p.country, "stage": p.stage, "metals": list(p.metals),
            "at": spot, "facts": facts, "known": known, "source": source,
            "where": used.source if used else "",
            "review": page if copied else "",
            "fill": page if lacks else "",
        })
    return out
