"""Prospecciones de una petrolera: comprobación de los datos, cuentas y dibujo.

Aquí no se llama a la IA ni se envía nada. Un agente copia de los documentos lo que se dice de cada
prospección y de cada pozo; este módulo descarta lo que no está en ellos y separa lo demostrado de
lo prometido: qué tamaño es el central y no el medio, qué probabilidad hay de encontrarlo y de
desarrollarlo, qué parte es de la compañía y si un caudal duró un instante o semanas.

Nada de esto cambia el valor por acción.
"""

import math
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from .geology import FEET, Notice, inside, number, owner, plain

KINDS = ("datos", "resultados", "plazos")
EMPTY: dict[str, list] = {"prospecciones": [], **{k: [] for k in KINDS}, "bloqueados": []}

# Miles de millones de pies cúbicos, para el gas, y millones de barriles, para lo demás.
GAS = {"mmcf": 0.001, "bcf": 1.0, "bcfe": 1.0, "tcf": 1000.0, "tcfe": 1000.0}
LIQUID = {"mbbl": 0.001, "mmbbl": 1.0, "mboe": 0.001, "mmboe": 1.0}
# Millones de pies cúbicos o barriles, al día.
RATES = {"mcf/d": (0.001, "MMcf/d"), "mmcf/d": (1.0, "MMcf/d"), "bbl/d": (1.0, "bbl/d"),
         "boe/d": (1.0, "boe/d")}
SIZES = ("bajo", "central", "media", "alto")
CHANCES = ("exito", "desarrollo", "participacion")
DEPTHS = ("agua", "profundidad")
# Lo que se dice del bloque entero vale para sus prospecciones.
SHARED = ("participacion", "agua")

# Cuánto exageraron las compañías, de media, el tamaño de sus hallazgos en Noruega entre 2007 y
# 2016. Dirección noruega de recursos marinos (Sodir), Resource Report 2018, capítulo 7.
ERROR = {"gas": 2.1, "liquid": 1.4}
# Un reparto lognormal: del 90 % al 10 % hay 2,5631 desviaciones típicas.
SPAN = 2.5631


_HINTS = re.compile(
    r"prospective resources?|chance of (?:geologic(?:al)? )?(?:success|discovery|development)"
    r"|probability of (?:geologic(?:al)? )?success|exploration (?:wells?|prospects?)|wildcat"
    r"|recursos prospectivos|probabilidad de éxito|(?:pozos?|sondeos?) exploratorios?", re.I)
_AMOUNTS = re.compile(
    r"\d\s*(?:%|bcfe?\b|tcfe?\b|mmcf|mmbbls?\b|mmboe?\b|mmstb|million (?:barrels|bbl|boe)"
    r"|billion cubic|bopd|bbls?/d|boe/d|millones de barriles)", re.I)


def mentioned(texts: Iterable[str]) -> bool:
    """¿Hay prospecciones con cifras? Una mención suelta en el aviso legal no basta."""
    near = 0
    for text in texts:
        for m in _HINTS.finditer(text):
            near += bool(_AMOUNTS.search(text, max(0, m.start() - 160), m.end() + 160))
    return near >= 2


# --- Lo que hay en los documentos --------------------------------------------------------------


def check(
    found: dict[str, Any], sources: Iterable[tuple[str, str]], first: int = 1,
) -> dict[str, Any]:
    """Se queda con lo que está, dato a dato, en su documento. `sources` son texto y fecha."""
    papers = [(plain(text), day) for text, day in sources]
    titles = {plain(x["nombre"]): plain(x["bloque"]) for x in found["prospecciones"]
              if x["nombre"].strip()}
    names = {n for kind in KINDS for x in found[kind]
             if (n := plain(x["prospecto"]))} | set(titles)
    wells = {plain(x["pozo"]) for x in found["resultados"] if x["pozo"].strip()}
    blocked: list[dict] = []

    def problem(kind: str, row: dict) -> str:
        if not 1 <= row["fuente"] <= len(papers):
            return "El documento no existe."
        quote, text = plain(row["cita"]), papers[row["fuente"] - 1][0]
        if len(quote) < 6 or quote not in text:
            return "La cita no aparece en el documento."
        if kind == "prospecciones":
            return "" if plain(row["nombre"]) and plain(row["nombre"]) in quote else (
                "La cita no nombra la prospección.")
        name = plain(row["prospecto"])
        if kind == "resultados":
            mine = bool(plain(row["pozo"])) and owner(plain(row["pozo"]), quote, text, wells)
        else:
            mine = bool(name) and owner(name, quote, text, names)
            if not mine and row.get("dato") in SHARED and name:
                block = titles.get(name, "")
                mine = name in text or bool(block) and block in text
        if not mine:
            return "No consta de qué prospección es."
        if kind == "plazos":
            month = re.fullmatch(r"(20\d\d)-(0[1-9]|1[0-2])", row["mes"].strip())
            return "" if month and month[1] in quote else "La cita no dice ese año."
        value = number(row["valor"])
        if value is None or value < 0 or not inside(row["valor"], quote):
            return "La cita no contiene esa cifra."
        if not inside(row.get("horas", ""), quote):
            return "La cita no contiene todos los datos."
        return "" if _measured(kind, row, value) else "La unidad no corresponde a ese dato."

    good: dict[str, list[dict]] = {}
    count = first
    for kind in ("prospecciones", *KINDS):
        unique: dict[tuple, dict] = {}
        for row in found[kind]:
            if reason := problem(kind, row):
                blocked.append({**row, "problema": reason})
            else:
                unique[_key(kind, row)] = {**row, "dia": papers[row["fuente"] - 1][1]}
        good[kind] = list(unique.values())
        if kind != "prospecciones":
            good[kind] = [{"id": f"P{n}", **x} for n, x in enumerate(good[kind], count)]
            count += len(good[kind])
    return {**good, "bloqueados": blocked}


def _measured(kind: str, row: dict, value: float) -> bool:
    unit, what = row["unidad"], row["dato"]
    if kind == "resultados":
        return unit in RATES if what == "caudal" else unit in ("m", "pies")
    if what in SIZES:
        return unit in GAS or unit in LIQUID
    if what in CHANCES:
        return unit == "%" and value <= 100 or unit == "fracción" and value <= 1
    return unit in ("m", "pies")


def _key(kind: str, row: dict) -> tuple:
    if kind == "prospecciones":
        return (plain(row["nombre"]),)
    if kind == "plazos":
        return plain(row["prospecto"]), row["mes"], row["fuente"]
    where = (plain(row["pozo"]), plain(row["capa"])) if kind == "resultados" else (
        plain(row["prospecto"]), row["base"])
    return *where, row["dato"], number(row["valor"]), row["unidad"], row["fuente"]


def merge(old: dict[str, Any] | None, new: dict[str, Any]) -> dict[str, Any]:
    """Suma lo nuevo a lo anterior. Dos cifras distintas se guardan: el cambio también informa."""
    if not old:
        return new
    out: dict[str, Any] = {"bloqueados": new["bloqueados"]}
    for kind in ("prospecciones", *KINDS):
        fresh = {_key(kind, x) for x in new[kind]}
        out[kind] = [*(x for x in old[kind] if _key(kind, x) not in fresh), *new[kind]]
    return out


def following(old: dict[str, Any] | None) -> int:
    """El número del próximo dato: los anteriores conservan el suyo, porque se citan."""
    return 1 + max((int(x["id"][1:]) for x in rows(old)), default=0)


def rows(table: dict[str, Any] | None) -> list[dict]:
    """Todo lo que se puede citar."""
    return [x for kind in KINDS for x in (table or EMPTY)[kind]]


# --- Cuentas -----------------------------------------------------------------------------------


@dataclass(frozen=True)
class Datum:
    value: float
    id: str


@dataclass
class Finding:
    """Lo que dio un pozo en una capa."""

    id: str
    well: str
    layer: str
    flow: bool  # un caudal; si no, metros de roca con hidrocarburos
    value: float
    unit: str
    kind: str
    hours: float | None

    @property
    def lasting(self) -> bool:
        """¿Se sabe que duró? Un instante no dice nada del tamaño."""
        return self.kind == "producción" or self.kind == "prueba" and self.hours is not None


@dataclass
class Case:
    name: str
    block: str
    place: str  # mar, tierra o no consta
    state: str
    author: str
    fluid: str = "gas"  # gas o liquid
    equivalent: bool = False
    net: bool = False  # los tamaños son solo la parte de la compañía
    sizes: dict[str, Datum] = field(default_factory=dict)
    chances: dict[str, Datum] = field(default_factory=dict)
    depths: dict[str, Datum] = field(default_factory=dict)
    middle: float | None = None  # el caso central, si no se publica
    findings: list[Finding] = field(default_factory=list)
    warnings: list[Notice] = field(default_factory=list)
    chart: "Chart | None" = None

    @property
    def unit(self) -> str:
        if self.fluid == "gas":
            return "Bcfe" if self.equivalent else "Bcf"
        return "MMboe" if self.equivalent else "MMbbl"

    @property
    def drilled(self) -> bool:
        return self.state in ("con hidrocarburos", "seco") or bool(self.findings)

    @property
    def size(self) -> float | None:
        """El tamaño con el que se pondera: el medio o, si no se sabe, el central."""
        for key in ("media", "central"):
            if key in self.sizes:
                return self.sizes[key].value
        return self.middle

    @property
    def error(self) -> float:
        return ERROR[self.fluid]

    def chance(self, key: str) -> float | None:
        """De 0 a 1."""
        return self.chances[key].value if key in self.chances else None

    @property
    def joint(self) -> float | None:
        """La probabilidad de encontrarlo y además desarrollarlo."""
        found, built = self.chance("exito"), self.chance("desarrollo")
        return None if found is None or built is None else found * built

    @property
    def risked(self) -> float | None:
        """El tamaño por su probabilidad. Sin la de desarrollo, solo cuenta la de encontrarlo."""
        chance = self.joint if self.joint is not None else self.chance("exito")
        return None if self.size is None or chance is None or self.drilled else self.size * chance

    def own(self, amount: float | None) -> float | None:
        """La parte de la compañía. None si no se sabe qué porcentaje tiene."""
        if amount is None or self.net:
            return amount
        share = self.chance("participacion")
        return None if share is None else amount * share


def _latest(items: list[dict]) -> dict:
    """El dato del documento más reciente; a igual fecha, el último leído."""
    return max(items, key=lambda x: (x["dia"], int(x["id"][1:])))


def _value(row: dict) -> float:
    value, unit = number(row["valor"]) or 0.0, row["unidad"]
    if unit == "%":
        return value / 100
    if unit == "pies":
        return value * FEET
    return value * (GAS.get(unit) or LIQUID.get(unit) or 1.0)


def study(table: dict[str, Any] | None) -> list[Case]:
    """Las cuentas de cada prospección: primero las que faltan por perforar, de mayor a menor."""
    if not table:
        return []
    cases: dict[str, Case] = {}
    for x in table["prospecciones"]:
        cases[plain(x["nombre"])] = Case(
            x["nombre"].strip(), x["bloque"].strip(), x["entorno"], x["estado"], x["autor"])
    for x in rows(table):
        # Un pozo sin prospección con nombre propio se cuenta por el suyo.
        name = x["prospecto"].strip() or x.get("pozo", "").strip()
        cases.setdefault(plain(name), Case(name, "", "no consta", "no consta", "no consta"))
    for key, case in cases.items():
        mine = {kind: [x for x in table[kind] if plain(
            x["prospecto"].strip() or x.get("pozo", "")) == key] for kind in KINDS}
        _fill(case, mine)
    kept = [c for c in cases.values() if c.sizes or c.chances or c.findings]
    # Seis mil pies cúbicos de gas equivalen a un barril.
    return sorted(kept, key=lambda c: (
        c.drilled, -(c.risked or c.size or 0) / (6 if c.fluid == "gas" else 1)))


def _fill(case: Case, mine: dict[str, list[dict]]) -> None:
    sizes = [x for x in mine["datos"] if x["dato"] in SIZES]
    if sizes:
        gas = sum(x["unidad"] in GAS for x in sizes)
        case.fluid = "gas" if gas * 2 >= len(sizes) else "liquid"
        family = GAS if case.fluid == "gas" else LIQUID
        sizes = [x for x in sizes if x["unidad"] in family]
        # No se mezcla lo de todos los socios con la parte de la compañía.
        gross = [x for x in sizes if x["base"] == "bruto"] or [
            x for x in sizes if x["base"] != "neto"]
        case.net, sizes = not gross, gross or sizes
        case.equivalent = any(x["unidad"].endswith("e") for x in sizes)
    for x in ({**x, "horas": x["horas"].strip()} for x in mine["resultados"]):
        flow = x["dato"] == "caudal"
        scale, unit = RATES[x["unidad"]] if flow else (1.0, "m")
        case.findings.append(Finding(
            x["id"], x["pozo"].strip(), x["capa"].strip(), flow, _value(x) * scale, unit,
            x["clase"], number(x["horas"]) if x["horas"] else None))
    warn = case.warnings
    for keys, into in ((SIZES, case.sizes), (CHANCES, case.chances), (DEPTHS, case.depths)):
        for what in keys:
            same = [x for x in (sizes if keys is SIZES else mine["datos"]) if x["dato"] == what]
            if not same:
                continue
            last = _latest(same)
            into[what] = Datum(_value(last), last["id"])
            others = {round(_value(x), 6): x for x in same}
            if len(others) > 1 and what not in DEPTHS:
                warn.append(Notice("conflict", {
                    "dato": what, "valores": sorted(others)}, tuple(x["id"] for x in same)))
    _shape(case)
    _doubts(case, mine["plazos"])


def _shape(case: Case) -> None:
    """El caso central que falta, y si la media publicada casa con los extremos."""
    low, middle, mean, high = (
        case.sizes[k].value if k in case.sizes else None for k in SIZES)
    ends = tuple(case.sizes[k].id for k in ("bajo", "alto") if k in case.sizes)
    if low is None or high is None or low <= 0:
        return
    if not low < high or any(x is not None and not low <= x <= high for x in (middle, mean)):
        case.warnings.append(Notice("mismatch", {}, tuple(x.id for x in case.sizes.values())))
        return
    if middle is None:
        case.middle = middle = math.sqrt(low * high)
    if mean is not None:
        about = middle * math.exp((math.log(high / low) / SPAN) ** 2 / 2)
        if "central" not in case.sizes and middle < 0.95 * mean:
            case.warnings.append(Notice("mean_only", {
                "central": middle, "parte": (1 - middle / mean) * 100}, (*ends,)))
        if abs(mean / about - 1) > 0.2:
            case.warnings.append(Notice("shape", {
                "media": mean, "calculada": about}, (case.sizes["media"].id, *ends)))
    if high / low >= 10:
        case.warnings.append(Notice("wide", {"veces": high / low}, ends))
    case.chart = _chart(low, middle, mean, high)


def _doubts(case: Case, dates: list[dict]) -> None:
    warn = case.warnings
    if case.sizes and case.author != "independiente":
        warn.append(Notice("own" if case.author == "compañía" else "no_author"))
    if not case.drilled:
        if case.size is None:
            warn.append(Notice("no_size"))
        if "exito" not in case.chances:
            warn.append(Notice("no_chance"))
        elif "desarrollo" not in case.chances:
            warn.append(Notice("no_development", {}, (case.chances["exito"].id,)))
        told = sorted(dates, key=lambda x: (x["dia"], int(x["id"][1:])))
        if len(told) > 1:
            first, last = (int(x["mes"][:4]) * 12 + int(x["mes"][5:]) for x in (told[0], told[-1]))
            if last - first >= 2:
                warn.append(Notice("slipped", {
                    "antes": told[0]["mes"], "ahora": told[-1]["mes"], "meses": last - first,
                }, (told[0]["id"], told[-1]["id"])))
    for well in dict.fromkeys(x.well for x in case.findings):
        mine = [x for x in case.findings if x.well == well]
        flows = [x for x in mine if x.flow]
        if not flows:
            warn.append(Notice("logs_only", {"pozo": well}, tuple(x.id for x in mine)))
        elif not any(x.lasting for x in flows):
            warn.append(Notice("instant", {"pozo": well}, tuple(x.id for x in flows)))
    if case.sizes and "participacion" not in case.chances and not case.net:
        warn.append(Notice("no_share"))


# --- Dibujo y resumen para los agentes ---------------------------------------------------------


@dataclass
class Chart:
    """Las cuatro cifras del tamaño sobre una misma línea, en píxeles."""

    low: float
    middle: float
    mean: float | None
    high: float
    width: int = 640


def _chart(low: float, middle: float, mean: float | None, high: float) -> Chart:
    def at(value: float) -> float:
        return round(20 + value / high * 560, 1)

    return Chart(at(low), at(middle), None if mean is None else at(mean), at(high))


def summary(cases: list[Case]) -> dict[str, Any]:
    """Lo que reciben los agentes. Redondeado, para que no parezca más exacto de lo que es."""
    def size(case: Case, value: float | None) -> str | None:
        return None if value is None else f"{value:.3g} {case.unit}"

    def chance(value: float | None) -> str | None:
        return None if value is None else f"{value * 100:.3g} %"

    return {
        "nota": "Cuentas del programa con los datos comprobados. El caso central se estima cuando "
        "no se publica. Nada de esto está en el valor por acción.",
        "prospecciones": [{
            "nombre": c.name, "entorno": c.place, "estado": c.state, "perforada": c.drilled,
            "quien_calculo_el_tamaño": c.author,
            "tamaño": "solo la parte de la compañía" if c.net else "de todos los socios",
            **{k: size(c, d.value) for k, d in c.sizes.items()},
            "central_estimado": size(c, c.middle),
            "probabilidad_de_encontrarlo": chance(c.chance("exito")),
            "probabilidad_de_encontrarlo_y_desarrollarlo": chance(c.joint),
            "tamaño_por_su_probabilidad": size(c, c.risked),
            "parte_de_la_compañia": size(c, c.own(c.risked)),
            "avisos": [w.key for w in c.warnings],
        } for c in cases[:8]],
    }
