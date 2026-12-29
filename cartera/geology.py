"""Sondeos y ensayos de una minera: comprobación de la tabla, cuentas y dibujos.

Aquí no se llama a la IA ni se envía nada. Un agente copia la tabla de los documentos; este módulo
descarta lo que no está en ellos y calcula lo que un titular de resultados suele esconder: qué queda
de un tramo sin su parte rica, cuánto depende todo de un pozo y qué ancho es real.

Nada de esto cambia el valor por acción.
"""

import json
import math
import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from functools import cache
from pathlib import Path
from statistics import median
from typing import Any

from . import assays

FEET = 0.3048
# Gramos por tonelada de cada unidad de ley. La onza es la troy y la tonelada, la corta.
UNITS = {"%": 10_000.0, "g/t": 1.0, "ppm": 1.0, "oz/t": 34.2857}
PER_CENT = {"Cu", "Zn", "Pb", "Ni", "Fe", "Mo", "Sn", "Mn", "Li2O", "WO3", "TREO", "U3O8", "Sb",
            "V2O5", "Nb2O5"}
EMPTY: dict[str, list] = {
    "pozos": [], "tramos": [], "zonas": [], "notas": [], "bloqueados": []}

_DASHES = str.maketrans({"–": "-", "—": "-", "−": "-", "’": "'", "“": '"', "”": '"'})


def plain(text: str) -> str:
    return re.sub(r"\s+", " ", text.translate(_DASHES)).strip().lower()


def number(text: str) -> float | None:
    """Un número como lo escribe un documento, en inglés o en español."""
    raw = text.translate(_DASHES).strip().rstrip("°º%").strip().replace(" ", "")
    if not re.fullmatch(r"[-+]?\d+(?:[.,]\d+)*", raw):
        return None
    if "," in raw and "." in raw:
        point = "," if raw.rfind(",") > raw.rfind(".") else "."
        raw = raw.replace("." if point == "," else ",", "").replace(point, ".")
    elif raw.count(",") > 1 or re.fullmatch(r"[-+]?[1-9]\d{0,2},\d{3}", raw):
        raw = raw.replace(",", "")  # en inglés, los miles; un documento minero casi siempre lo es
    else:
        raw = raw.replace(",", ".")
    try:
        return float(raw)
    except ValueError:
        return None


# --- Lo que hay en los documentos --------------------------------------------------------------

_WORDS = re.compile(
    r"\b(drill(?:ed|ing)?|holes?|assays?|intercepts?|intersect(?:ed|ion|ions)?|azimuth|collar"
    r"|sondeos?|pozos?|ensayos?|barrenos?)\b", re.I)
_GRADED = re.compile(
    r"\d\s*(?:m|metres|meters|metros|ft|feet|pies)\b[^\n]{0,60}?\d\s*(?:%|g/t|ppm|gpt|oz)", re.I)
_TABLE = re.compile(r"\b(from|desde)\b[^\n]{0,40}\b(to|hasta)\b", re.I)


def mentioned(texts: Iterable[str]) -> bool:
    """¿Hay resultados de sondeos? Si no, no se gasta en pedir la tabla."""
    text = "\n".join(texts)
    return len(_WORDS.findall(text)) >= 3 and bool(_GRADED.search(text) or _TABLE.search(text))


def inside(value: str, quote: str) -> bool:
    """El número está entero en la cita, no como parte de otro."""
    return not value or bool(re.search(
        rf"(?<![\d.,]){re.escape(plain(value))}(?![.,]?\d)", quote))


def _named(name: str, quote: str) -> bool:
    return bool(re.search(rf"(?<![\w]){re.escape(name)}(?![\w])", quote))


def owner(name: str, quote: str, text: str, names: set[str]) -> bool:
    """La fila es de ese pozo: lo nombra, o es el último nombrado antes de ella."""
    if _named(name, quote):
        return True
    known = re.compile("|".join(
        rf"(?<!\w){re.escape(n)}(?!\w)" for n in sorted(names, key=len, reverse=True)))
    at = text.find(quote)
    while at >= 0:
        before = known.findall(text, 0, at)
        if before and before[-1] == name:
            return True
        at = text.find(quote, at + 1)
    return False


def check(found: dict[str, Any], sources: Iterable[str], first: int = 1) -> dict[str, Any]:
    """Se queda con las filas que están, dato a dato, en su documento. Las demás van aparte."""
    texts = [plain(s) for s in sources]
    names = {plain(x["pozo"]) for x in (*found["pozos"], *found["tramos"]) if x["pozo"].strip()}
    blocked: list[dict] = []

    def problem(row: dict, keys: tuple[str, ...]) -> str:
        if not 1 <= row["fuente"] <= len(texts):
            return "El documento no existe."
        quote, text = plain(row["cita"]), texts[row["fuente"] - 1]
        if len(quote) < 6 or quote not in text:
            return "La cita no aparece en el documento."
        if "pozo" in row and not (
            row["pozo"].strip() and owner(plain(row["pozo"]), quote, text, names)
        ):
            return "No consta de qué sondeo es."
        if not all(inside(row[k], quote) for k in keys):
            return "La cita no contiene todos los datos."
        return ""

    def sift(rows: list[dict], keys: tuple[str, ...]) -> list[dict]:
        good = []
        for row in rows:
            reason = problem(row, keys) or ("" if "ley" not in row else _wrong(row))
            if reason:
                blocked.append({**row, "problema": reason})
            else:
                good.append(row)
        return good

    holes = sift(found["pozos"], (
        "este", "norte", "cota", "azimut", "inclinacion", "profundidad"))
    runs = sift(found["tramos"], ("desde", "hasta", "longitud", "ley", "ancho_real"))
    zones = [x for x in sift(found.get("zonas", []), ("inclinacion",))
             if assays.says(x["hacia"], x["cita"])]
    unique = {_key(x): x for x in runs}
    return {
        "pozos": list({plain(x["pozo"]): x for x in holes}.values()),
        "tramos": [{"id": f"S{n}", **x} for n, x in enumerate(unique.values(), first)],
        "zonas": zones, "notas": sift(found["notas"], ()), "bloqueados": blocked,
    }


def _wrong(row: dict) -> str:
    start, end, long, grade = (number(row[k]) for k in ("desde", "hasta", "longitud", "ley"))
    if start is None or end is None or grade is None or end <= start or grade < 0:
        return "El tramo no tiene principio, final y ley."
    if long is not None and abs(end - start - long) > max(0.15, 0.02 * long):
        return "La longitud no coincide con el principio y el final."
    if row["unidad"] == "%" and grade > 100:
        return "La ley no es posible."
    return ""


def _key(row: dict) -> tuple:
    return plain(row["pozo"]), number(row["desde"]), number(row["hasta"]), row["metal"].lower()


def merge(old: dict[str, Any] | None, new: dict[str, Any]) -> dict[str, Any]:
    """Suma los sondeos nuevos a los anteriores. Una fila repetida se queda con la última."""
    if not old:
        return new
    fresh = {_key(x) for x in new["tramos"]}
    drilled = {plain(x["pozo"]) for x in new["pozos"]}
    return {
        "pozos": [*(x for x in old["pozos"] if plain(x["pozo"]) not in drilled), *new["pozos"]],
        "tramos": [*(x for x in old["tramos"] if _key(x) not in fresh), *new["tramos"]],
        "zonas": _join(old.get("zonas", []), new["zonas"]),
        "notas": [*old["notas"], *(x for x in new["notas"] if x not in old["notas"])],
        "bloqueados": new["bloqueados"],
    }


def _join(old: list[dict], new: list[dict]) -> list[dict]:
    """Las zonas nuevas mandan sobre las del mismo nombre."""
    return list({plain(x["zona"]): x for x in (*old, *new)}.values())


def following(old: dict[str, Any] | None) -> int:
    """El número del próximo tramo: los anteriores conservan el suyo, porque se citan."""
    return 1 + max((int(x["id"][1:]) for x in (old or EMPTY)["tramos"]), default=0)


# --- Cuentas -----------------------------------------------------------------------------------


@dataclass
class Run:
    """Un tramo, con metros y la unidad de ley habitual de su metal."""

    id: str
    hole: str
    metal: str
    start: float
    end: float
    grade: float
    width: float | None  # ancho real publicado
    source: int
    quote: str
    inner: list["Run"] = field(default_factory=list)
    top: bool = True
    likely: float | None = None  # ancho real calculado con la inclinación de la zona
    value: float | None = None  # dólares por tonelada de los metales con precio

    @property
    def length(self) -> float:
        return self.end - self.start

    @property
    def content(self) -> float:
        """Metros por ley: el metal que corta."""
        return self.length * self.grade

    @property
    def rich(self) -> float:
        """Metros de los tramos ricos que lleva dentro."""
        return sum(x.length for x in self.inner)

    @property
    def rest(self) -> float | None:
        """La ley que queda sin ellos. None si no lleva ninguno o si lo ocupan todo."""
        left = self.length - self.rich
        if not self.inner or left < 0.05 * self.length:
            return None
        return (self.content - sum(x.content for x in self.inner)) / left


@dataclass(frozen=True)
class Notice:
    key: str
    values: dict[str, Any] = field(default_factory=dict)
    figures: tuple[str, ...] = ()


@dataclass
class Study:
    metal: str
    unit: str
    runs: list[Run]  # los del metal principal
    others: list[str]
    drilled: int  # pozos nombrados
    hit: int  # con algún tramo
    average: float
    length: float  # longitud mediana
    without_best: float | None  # la ley media sin el mejor pozo
    best: str
    best_share: float
    widths: int  # tramos con ancho real publicado
    spacing: float | None
    warnings: list[Notice]
    controls: tuple[list[str], list[str]] = ([], [])  # lo que se publica y lo que no
    converted: list[str] = field(default_factory=list)  # elementos pasados a su óxido
    summed: bool = False  # el total de tierras raras es una suma del programa
    magnets: float | None = None  # parte de las tierras raras que sirve para imanes, de 0 a 1
    priced: list[str] = field(default_factory=list)
    unpriced: list[str] = field(default_factory=list)
    value: float | None = None  # dólares por tonelada, media de los tramos
    equivalent: float | None = None  # todo pasado al metal principal
    dated: str = ""  # el día de los precios
    plan: "Drawing | None" = None
    section: "Drawing | None" = None

    @property
    def main(self) -> list[Run]:
        """Los tramos completos, de más a menos metal."""
        return sorted((x for x in self.runs if x.top), key=lambda x: -x.content)


def _metres(value: float | None, row: dict) -> float | None:
    return None if value is None else value * (FEET if row["medida"] == "pies" else 1)


def _read(rows: list[dict]) -> tuple[dict[str, tuple[str, list[Run]]], list[str]]:
    """Los tramos de cada metal, con los elementos que se venden como óxido ya convertidos. Los de
    unidades desconocidas no se pueden comparar."""
    out: dict[str, tuple[str, list[Run]]] = {}
    converted = set()
    oxides = {(x["metal"].strip(), _place(x)) for x in rows}
    for x in rows:
        if x["unidad"] not in UNITS:
            continue
        metal, times = x["metal"].strip(), 1.0
        if known := assays.oxide(metal):
            if (known[0], _place(x)) in oxides:
                continue  # el documento ya da el óxido de ese tramo
            converted.add(metal)
            metal, times = known
        plainer = re.sub(r"eq$", "", metal, flags=re.I)
        unit = "%" if plainer in PER_CENT or plainer in assays.RARE else "g/t"
        start, end, grade = number(x["desde"]), number(x["hasta"]), number(x["ley"])
        if start is None or end is None or grade is None:
            continue
        scale = FEET if x["medida"] == "pies" else 1
        out.setdefault(metal, (unit, []))[1].append(Run(
            x["id"], x["pozo"].strip(), metal, start * scale, end * scale,
            grade * times * UNITS[x["unidad"]] / UNITS[unit],
            _metres(number(x["ancho_real"]), x), x["fuente"], x["cita"],
        ))
    return out, sorted(converted)


def _place(row: dict) -> tuple:
    return plain(row["pozo"]), number(row["desde"]), number(row["hasta"])


def _spot(x: Run) -> tuple:
    return x.hole.lower(), round(x.start, 2), round(x.end, 2)


def _rare(metals: dict[str, tuple[str, list[Run]]]) -> tuple[bool, float | None]:
    """Junta los óxidos de tierras raras en su total. Devuelve si lo ha sumado el programa y qué
    parte es para imanes."""
    parts: dict[tuple, dict[str, Run]] = {}
    for name in assays.RARE & set(metals):
        for x in metals[name][1]:
            parts.setdefault(_spot(x), {})[name] = x
    whole = {_spot(x): x for x in metals.get("TREO", ("%", []))[1]}
    summed = False
    for place, found in parts.items():
        if place not in whole and all(k in found for k in assays.MAIN_RARE):
            first = found["Nd2O3"]
            whole[place] = replace(first, metal="TREO", grade=sum(x.grade for x in found.values()),
                                   inner=[])
            summed = True
    if not whole:
        return False, None
    metals["TREO"] = ("%", list(whole.values()))
    useful = [(x, parts[k]) for k, x in whole.items()
              if x.grade and all(m in parts.get(k, {}) for m in ("Nd2O3", "Pr6O11"))]
    for name in assays.RARE & set(metals):
        del metals[name]
    total = sum(x.content for x, _ in useful)
    magnets = sum(found[m].content for _, found in useful for m in assays.MAGNETS if m in found)
    return summed, magnets / total if total else None


def _nest(runs: list[Run]) -> None:
    """Relaciona cada tramo con los que lleva dentro, sin contar dos veces los de más adentro."""
    holes: dict[str, list[Run]] = {}
    for x in runs:
        holes.setdefault(x.hole.lower(), []).append(x)
    for group in holes.values():
        group.sort(key=lambda x: (-x.length, x.start))
        for n, x in enumerate(group):
            around = [y for y in group[:n] if y.start <= x.start + 0.05 and x.end <= y.end + 0.05]
            if around:
                x.top = False
                near = around[-1]  # el más corto de los que lo contienen
                if all(x.end <= y.start + 0.05 or x.start >= y.end - 0.05 for y in near.inner):
                    near.inner.append(x)


def _spacing(points: list[tuple[float, float]]) -> float | None:
    """Distancia mediana de cada pozo al más cercano, sin contar los de la misma plataforma."""
    near = []
    for n, a in enumerate(points):
        far = [d for m, b in enumerate(points) if m != n and (d := math.dist(a, b)) > 5]
        if far:
            near.append(min(far))
    return median(near) if near else None


def gaps(names: Iterable[str]) -> list[str]:
    """Números que faltan en una serie de pozos, como el 4 en 1, 2, 3, 5 y 6."""
    series: dict[tuple[str, int], set[int]] = {}
    for name in names:
        # Lo que va detrás del número es una desviación del mismo pozo.
        if m := re.fullmatch(r"(.*?\D)(\d{1,4})([A-Za-z]\d?)?", name.strip()):
            series.setdefault((m[1], len(m[2])), set()).add(int(m[2]))
    out = []
    for (head, size), seen in sorted(series.items()):
        lost = sorted(set(range(min(seen), max(seen))) - seen)
        if len(seen) >= 5 and 0 < len(lost) <= len(seen) / 2:
            out += [f"{head}{n:0{size}}" for n in lost]
    return out


def study(table: dict[str, Any] | None) -> Study | None:
    """Las cuentas del metal con más tramos. None si no hay ninguno."""
    if not table or not table["tramos"]:
        return None
    metals, converted = _read(table["tramos"])
    summed, magnets = _rare(metals)
    if not metals:
        return None
    # Un equivalente depende de los precios que elija la compañía: solo si no hay otra cosa.
    metal = max(metals, key=lambda m: (not m.lower().endswith("eq"), len(metals[m][1])))
    unit, runs = metals[metal]
    _nest(runs)
    tops = [x for x in runs if x.top]
    content: Counter[str] = Counter()
    for x in tops:
        content[x.hole] += x.content  # type: ignore[assignment]
    total, metres = sum(content.values()), sum(x.length for x in tops)
    best = max(content, key=lambda h: content[h])
    others = [x for x in tops if x.hole != best]
    named = {plain(x["pozo"]): x["pozo"].strip() for x in (*table["pozos"], *table["tramos"])}
    assayed = {x.hole.lower() for group in metals.values() for x in group[1]}
    holes = _holes(table["pozos"])
    out = Study(
        metal, unit, runs, sorted(set(metals) - {metal}), len(named), len(assayed),
        total / metres, median(x.length for x in tops),
        sum(x.content for x in others) / sum(x.length for x in others) if others else None,
        best, content[best] / total if total else 0, sum(x.width is not None for x in tops),
        _spacing([(h.east, h.north) for h in holes]), [],
    )
    out.converted, out.summed = converted, summed
    out.magnets = magnets if metal == "TREO" else None
    out.controls = assays.controls(n["tema"] for n in table["notas"])
    _widths(out, table)
    _value(out, metals, table.get("precios") or {})
    out.warnings = _warnings(out, table, list(named.values()), bool(holes))
    if len(holes) >= 2:
        out.plan = _plan(holes, out)
        out.section = _section(holes, out)
    return out


def _widths(s: Study, table: dict[str, Any]) -> None:
    """Calcula el ancho real que no se publica. Con varias zonas no se sabe cuál corta cada pozo."""
    zones = table.get("zonas") or []
    slope = number(zones[0]["inclinacion"]) if len(zones) == 1 else None
    if slope is None or not 0 < abs(slope) <= 90:
        return
    holes = {}
    for x in table["pozos"]:
        azimuth, dip = number(x["azimut"]), number(x["inclinacion"])
        if dip is not None and 0 < abs(dip) <= 90 and (azimuth is not None or abs(dip) >= 89):
            holes[plain(x["pozo"])] = azimuth or 0.0, abs(dip)
    for run in s.runs:
        if run.width is None and plain(run.hole) in holes:
            azimuth, dip = holes[plain(run.hole)]
            run.likely = assays.true_width(
                run.length, azimuth, dip, assays.TOWARDS[zones[0]["hacia"]], abs(slope))


def _value(s: Study, metals: dict[str, tuple[str, list[Run]]], prices: dict[str, dict]) -> None:
    """Lo que vale el metal de cada tramo, sin descontar lo que se pierde al tratarlo."""
    each = {k: v * UNITS[metals[k][0]] for k in metals
            if (v := assays.per_gram(k, prices)) is not None}
    if s.metal not in each:
        return
    found: dict[tuple, dict[str, float]] = {}
    for name, (_, runs) in metals.items():
        for x in runs:
            found.setdefault(_spot(x), {})[name] = x.grade
    names: set[str] = set()
    for run in s.runs:
        here = found[_spot(run)]
        names |= {k for k in here if not k.lower().endswith("eq")}
        run.value = sum(grade * each[k] for k, grade in here.items() if k in each)
    tops = [x for x in s.runs if x.top]
    s.priced, s.unpriced = sorted(names & set(each)), sorted(names - set(each))
    s.value = sum((x.value or 0) * x.length for x in tops) / sum(x.length for x in tops)
    s.equivalent = s.value / each[s.metal] if len(s.priced) > 1 else None
    s.dated = min(prices[assays.PRICED[k][0]]["dia"] for k in s.priced)
    # El equivalente que publica la compañía, solo donde se conocen y tienen precio todos.
    ratios = []
    for run in tops:
        here = found[_spot(run)]
        said = here.get(f"{s.metal}Eq")
        if said and run.value and all(k in each or k.lower().endswith("eq") for k in here):
            ratios.append((said * each[s.metal] / run.value, run.id))
    high = [(r, i) for r, i in ratios if r > 1.1]
    if high:
        s.warnings.append(Notice("eq_high", {
            "n": len(high), "metal": f"{s.metal}Eq",
            "parte": (median(r for r, _ in high) - 1) * 100}, tuple(i for _, i in high[:6])))


def _warnings(s: Study, table: dict[str, Any], names: list[str], placed: bool) -> list[Notice]:
    out = list(s.warnings)
    for x in s.main:
        rest = x.rest
        if rest is not None and rest < -0.02 * x.grade:
            out.append(Notice("mismatch", {"pozo": x.hole, "a": x.start, "b": x.end}, (x.id,)))
        elif rest is not None and rest < x.grade / 2 and x.rich <= x.length / 2:
            out.append(Notice("smeared", {
                "pozo": x.hole, "largo": x.length, "ley": x.grade, "rico": x.rich,
                "resto": max(rest, 0),
            }, (x.id, *(y.id for y in x.inner))))
    if len({x.hole for x in s.main}) >= 4 and s.best_share > 0.4:
        out.append(Notice("one_hole", {"pozo": s.best, "parte": s.best_share * 100}))
    said = {n["tema"] for n in table["notas"]}
    narrow = [x for x in s.main if (w := x.width or x.likely) is not None and w < 0.7 * x.length]
    if narrow:
        out.append(Notice("narrow", {"n": len(narrow)}, tuple(x.id for x in narrow[:6])))
    elif not s.widths and "ancho real" not in said and not any(x.likely for x in s.main):
        out.append(Notice("no_width"))
    if s.metal.lower().endswith("eq"):
        out.append(Notice("equivalent", {"metal": s.metal}))
    if lost := gaps(names):
        out.append(Notice("gaps", {"n": len(lost), "pozos": ", ".join(lost[:8])}))
    done, left = s.controls
    # «controles» es como se anotaban juntos en los análisis anteriores.
    if not done and "controles" not in said:
        out.append(Notice("no_controls"))
    elif done and left:
        out.append(Notice("few_controls", {"faltan": left}))
    if not placed:
        out.append(Notice("no_place"))
    # Los titulares inflados, de más a menos metal, y no más de tres.
    first = [w for w in out if w.key == "smeared"][3:]
    return [w for w in out if w not in first]


# --- Dibujos -----------------------------------------------------------------------------------


@dataclass
class Hole:
    name: str
    east: float
    north: float
    level: float
    azimuth: float
    dip: float  # hacia abajo, de 0 a 90
    depth: float | None

    def at(self, metres: float) -> tuple[float, float, float]:
        """El punto a esos metros de la boca, si el pozo va recto."""
        flat = metres * math.cos(math.radians(self.dip))
        turn = math.radians(self.azimuth)
        return (
            self.east + flat * math.sin(turn), self.north + flat * math.cos(turn),
            self.level - metres * math.sin(math.radians(self.dip)),
        )


@dataclass
class Bar:
    line: tuple[float, float, float, float]
    level: int  # 0, por debajo de la media; 1, hasta el doble; 2, más
    id: str


@dataclass
class Trace:
    name: str
    line: tuple[float, float, float, float]
    bars: list[Bar]
    label: tuple[float, float] | None


@dataclass
class Drawing:
    width: int
    height: int
    traces: list[Trace]
    scale: tuple[float, int]  # píxeles y metros de la barra
    angle: int = 0  # rumbo del corte
    reach: int = 0  # metros a cada lado del corte


def _holes(rows: list[dict]) -> list[Hole]:
    """Los pozos que se pueden situar. Sin cota se usa la mediana; sin inclinación, no se dibuja."""
    out: list[Hole] = []
    levels = [v for x in rows if (v := _metres(number(x["cota"]), x)) is not None]
    for x in rows:
        east, north, dip = (number(x[k]) for k in ("este", "norte", "inclinacion"))
        if east is None or north is None or dip is None or not 0 < abs(dip) <= 90:
            continue
        azimuth = number(x["azimut"])
        if azimuth is None and abs(dip) < 89:
            continue
        if abs(east) <= 180 and abs(north) <= 90:
            continue  # grados de longitud y latitud: no son metros
        scale = FEET if x["medida"] == "pies" else 1
        level = _metres(number(x["cota"]), x)
        out.append(Hole(
            x["pozo"].strip(), east * scale, north * scale,
            level if level is not None else median(levels) if levels else 0, azimuth or 0,
            abs(dip), _metres(number(x["profundidad"]), x),
        ))
    if not out:
        return out
    # Una errata en una coordenada dejaría los demás en un punto.
    middle = median(h.east for h in out), median(h.north for h in out)
    return [h for h in out if math.dist((h.east, h.north), middle) < 20_000]


_WIDTH, _EDGE = 640, 42


def _draw(
    holes: list[Hole], s: Study, across: Any, tallest: int,
) -> Drawing:
    """Dibuja los pozos con la misma escala en los dos ejes. `across` pasa un punto al papel."""
    runs: dict[str, list[Run]] = {}
    for x in sorted(s.runs, key=lambda x: -x.length):  # lo rico, encima
        runs.setdefault(x.hole.lower(), []).append(x)
    flat = []
    for h in holes:
        mine = runs.get(h.name.lower(), [])
        depth = max(h.depth or 0, *(x.end for x in mine), 1)
        flat.append((h, mine, across(h.at(0)), across(h.at(depth))))
    points = [p for _, _, a, b in flat for p in (a, b)]
    left, right = min(p[0] for p in points), max(p[0] for p in points)
    low, high = min(p[1] for p in points), max(p[1] for p in points)
    pixels = min(
        (_WIDTH - 2 * _EDGE) / max(right - left, 1), (tallest - 2 * _EDGE) / max(high - low, 1))
    shift = (_WIDTH - (right - left) * pixels) / 2

    def put(p: tuple[float, float]) -> tuple[float, float]:
        return round(shift + (p[0] - left) * pixels, 1), round(_EDGE + (high - p[1]) * pixels, 1)

    traces: list[Trace] = []
    taken: list[tuple[float, float, float]] = []
    for h, mine, a, b in sorted(flat, key=lambda f: -sum(x.content for x in f[1] if x.top)):
        start = put(a)
        bars = [Bar(
            (*put(across(h.at(x.start))), *put(across(h.at(x.end)))),
            0 if x.grade < s.average else 1 if x.grade < 2 * s.average else 2, x.id,
        ) for x in mine]
        # Se escribe el nombre donde quepa: primero, los pozos con más metal.
        half, label = len(h.name) * 3.6 + 4, None
        for up in (9, 22, 35):
            x_at = min(max(start[0], half), _WIDTH - half)
            spot = (x_at, round(start[1] - up, 1))
            if all(abs(spot[0] - x) > half + w or abs(spot[1] - y) > 12 for x, y, w in taken):
                label = spot
                taken.append((*spot, half))
                break
        traces.append(Trace(h.name, (*start, *put(b)), bars, label))
    metres = next(
        (m for m in (2000, 1000, 500, 250, 200, 100, 50, 25, 10, 5) if m * pixels <= 180), 5)
    return Drawing(
        _WIDTH, round((high - low) * pixels) + 2 * _EDGE, traces,
        (round(metres * pixels, 1), metres),
    )


def _plan(holes: list[Hole], s: Study) -> Drawing:
    return _draw(holes, s, lambda p: (p[0], p[1]), 440)


def _direction(holes: list[Hole]) -> float:
    """El rumbo del corte: el de los pozos inclinados o, si son verticales, el de su alineación."""
    tilted = [h for h in holes if h.dip < 80]
    if tilted:
        # Con el doble del ángulo, un pozo al este y otro al oeste cuentan como la misma línea.
        angles = [2 * math.radians(h.azimuth) for h in tilted]
        x, y = sum(map(math.cos, angles)), sum(map(math.sin, angles))
    else:
        e, n = (sum(v) / len(holes) for v in zip(*((h.east, h.north) for h in holes), strict=True))
        x = sum((h.north - n) ** 2 - (h.east - e) ** 2 for h in holes)
        y = 2 * sum((h.north - n) * (h.east - e) for h in holes)
    return math.degrees(math.atan2(y, x)) / 2 % 180


def _section(holes: list[Hole], s: Study) -> Drawing | None:
    """El corte vertical por la línea de pozos que corta más metal."""
    angle = _direction(holes)
    turn = math.radians(angle)
    side = {h.name: h.east * math.cos(turn) - h.north * math.sin(turn) for h in holes}
    reach = min(max(0.75 * (_spacing([(h.east, h.north) for h in holes]) or 25), 15), 100)
    hit: dict[str, float] = {}
    for x in s.runs:
        if x.top:
            hit[x.hole.lower()] = hit.get(x.hole.lower(), 0) + x.content

    def near(c: Hole) -> list[Hole]:
        return [h for h in holes if abs(side[h.name] - side[c.name]) <= reach]

    chosen = max((near(h) for h in holes), key=lambda g: (
        sum(hit.get(h.name.lower(), 0) for h in g), len(g)))
    if sum(h.name.lower() in hit for h in chosen) < 2:
        return None
    out = _draw(
        chosen, s, lambda p: (p[0] * math.sin(turn) + p[1] * math.cos(turn), p[2]), 440)
    out.angle, out.reach = round(angle), round(reach)
    return out


# --- Yacimientos parecidos y resumen para los agentes ------------------------------------------


@cache
def models() -> dict[str, dict[str, Any]]:
    """Tamaño y ley de yacimientos conocidos, de informes del USGS, que son de dominio público."""
    path = Path(__file__).parent / "data" / "yacimientos.json"
    return json.loads(path.read_text(encoding="utf-8"))


@cache
def cards() -> dict[str, dict[str, Any]]:
    """Cómo suele ser cada clase de yacimiento y qué comprobar, con palabras nuestras."""
    path = Path(__file__).parent / "data" / "fichas_geologia.json"
    return json.loads(path.read_text(encoding="utf-8"))


@dataclass
class Cutoff:
    """La ley que paga los costes, y cuántos metros de los tramos la superan."""

    metal: str
    unit: str
    grade: float
    costs: float
    recovery: float
    royalty: float
    over: float | None  # de 0 a 1; None si los tramos son de otro metal
    below: bool  # los tramos, de media, no la alcanzan
    figures: tuple[str, ...]


def cutoff(answer: dict[str, Any] | None, table: dict[str, Any] | None, s: Study | None,
           ) -> Cutoff | None:
    """Con los costes y la recuperación que publica la compañía. None si no los publica."""
    if not answer or not answer.get("comprobado"):
        return None
    symbol = next(k for k, v in assays.PRICED.items() if v[0] == answer["metal"])
    price = assays.per_gram(symbol, (table or {}).get("precios") or {})
    if price is None:
        return None
    costs = sum(answer["costes"])
    grams = assays.breakeven(costs, answer["recuperacion"], answer["regalia"], price)
    unit = "%" if symbol in PER_CENT else "g/t"
    grade = grams / UNITS[unit]
    same = s if s and s.metal == symbol else None
    average = None if same is None else same.equivalent or same.average
    total = sum(x.length for x in same.main) if same else 0
    # Lo que valen los demás metales también paga costes.
    worth = [x for x in same.main if (x.value or 0) >= grams * price] if same else []
    return Cutoff(
        symbol, unit, grade, costs, answer["recuperacion"], answer["regalia"],
        sum(x.length for x in worth) / total if total else None,
        average is not None and average < grade, tuple(answer["cifras"]),
    )


def summary(s: Study) -> dict[str, Any]:
    """Lo que reciben los agentes. Redondeado, para que no parezca más exacto de lo que es."""
    def grade(value: float | None) -> str | None:
        return None if value is None else f"{value:.3g} {s.unit}"

    return {
        "nota": "Cuentas del programa con los tramos comprobados. Las longitudes son a lo largo "
        "del pozo, en metros, no anchos reales.",
        "metal": s.metal, "otros_metales_con_tramos": s.others,
        "pozos_nombrados": s.drilled, "pozos_con_tramos": s.hit,
        "ley_media_de_los_tramos": grade(s.average), "longitud_mediana_m": f"{s.length:.3g}",
        "mejor_pozo": s.best, "metal_del_mejor_pozo_pct": f"{s.best_share * 100:.0f}",
        "ley_media_sin_el_mejor_pozo": grade(s.without_best),
        "tramos_con_ancho_real_publicado": f"{s.widths} de {len(s.main)}",
        "ancho_real_calculado_m": {
            x.id: f"{x.likely:.3g}" for x in s.main if x.likely is not None},
        "valor_del_metal_usd_por_tonelada": None if s.value is None else {
            "media": f"{s.value:.3g}", "metales_contados": s.priced, "sin_precio": s.unpriced,
            "equivalente": grade(s.equivalent),
            "nota": "A precios de hoy y sin descontar lo que se pierde al tratarlo.",
        },
        "tierras_raras_para_imanes_pct":
            None if s.magnets is None else f"{s.magnets * 100:.0f}",
        "control_de_calidad": {"publicado": s.controls[0], "no_encontrado": s.controls[1]},
        "separacion_mediana_entre_pozos_m": None if s.spacing is None else f"{s.spacing:.0f}",
        "tramos_que_dependen_de_su_parte_rica": [{
            "tramo": x.id, "pozo": x.hole, "longitud_m": f"{x.length:.4g}", "ley": grade(x.grade),
            "metros_ricos": f"{x.rich:.4g}", "ley_del_resto": grade(x.rest),
        } for x in s.main if x.rest is not None][:15],
        "avisos": [w.key for w in s.warnings],
    }
