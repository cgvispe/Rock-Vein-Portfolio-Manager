"""Compara lo que dan varios análisis de una compañía, hechos por la misma IA o por otras.

Las cuentas las hace el programa para todos igual, así que lo que separa dos resultados son los
supuestos. No envía nada ni dice cuál acierta.
"""

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import timedelta
from decimal import Decimal

from . import agents, ai, studies, valuation
from .models import Analysis, AnalysisSource

MOST = 4  # más columnas no caben
SAME = Decimal("0.005")  # diferencia entre dos supuestos que se da por igual
APART = timedelta(days=7)
SMALL = {"de", "del", "la", "y", "of", "and"}


@dataclass
class Bar:
    """Del escenario prudente al favorable, de 0 a 1000."""

    left: int
    width: int
    base: int


@dataclass
class Entry:
    a: Analysis
    model: str
    values: dict[str, Decimal | None]  # valor por acción, por escenario
    supposed: bool  # de una estimación por supuestos, no de una valoración
    gap: Decimal | None
    good: list[str]
    bad: list[str]
    against: str
    audit: str
    trust: dict[str, str]
    figures: int
    dropped: int
    bar: Bar | None = None

    @property
    def base(self) -> Decimal | None:
        return self.values["base"]


@dataclass
class Row:
    """Un supuesto del caso base. El efecto es frente a la primera columna."""

    name: str
    values: list[Decimal | None]
    effects: list[Decimal | None]


@dataclass
class Versus:
    entries: list[Entry]
    price: Decimal
    currency: str
    mark: int | None = None  # dónde cae la cotización en la escala de las barras
    rows: list[Row] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    verdict: str = ""


def title(name: str) -> str:
    """Un nombre escrito todo en mayúsculas o en minúsculas, con las iniciales en mayúscula."""
    if len(name) <= 5 or name not in (name.upper(), name.lower()):
        return name

    def word(w: str, first: bool) -> str:
        if w.lower() in SMALL and not first:
            return w.lower()
        # Una sigla se queda como está; «LTD» e «INC» se leen mejor sin gritar.
        return w if len(w) <= 3 and w.isupper() and w not in ("LTD", "INC", "THE") else (
            w.capitalize())

    return " ".join(word(w, i == 0) for i, w in enumerate(name.split()))


def worth(a: Analysis) -> tuple[dict[str, Decimal | None], bool]:
    """El valor por acción de cada escenario y si sale de una estimación por supuestos."""
    values: dict[str, Decimal | None] = {}
    for name in agents.SCENARIOS:
        x = studies._inputs(a.steps, name, a.share_price, a.fx) if "valoracion" in a.steps else None
        values[name] = valuation.value(x).per_share if x else None
    if any(v is not None for v in values.values()):
        return values, False
    if idea := agents.guess(a):
        found = {c.name: c.per_share for c in idea.cases}
        return {k: found.get(k) for k in agents.SCENARIOS}, True
    return values, False


def entry(a: Analysis) -> Entry:
    values, supposed = worth(a)
    base = values["base"]
    front = a.steps.get("portada") or {}
    against, facts = a.steps.get("contrario") or {}, a.steps.get("datos") or {}
    return Entry(
        a, ai.model_name(a.model), values, supposed,
        base / a.share_price - 1 if base is not None else None,
        good=[x["titulo"] for x in front.get("a_favor") or against.get("a_favor") or []],
        bad=[x["titulo"] for x in front.get("en_contra") or against.get("golpes") or []],
        against=against.get("veredicto", ""),
        audit=(a.steps.get("auditor") or {}).get("veredicto", ""),
        trust={
            k: (a.steps.get(k) or {}).get("confianza", "")
            for k in ("geologia", "finanzas", "riesgos")
        },
        figures=len(facts.get("cifras") or []), dropped=len(facts.get("bloqueadas") or []),
    )


def pick(past: Iterable[Analysis], first: Analysis) -> list[Analysis]:
    """Con qué comparar uno: el último de cada una de las demás IA o, si no hay, el anterior."""
    done = [a for a in past if a.status == agents.DONE and a.id != first.id]
    latest: dict[str, Analysis] = {}
    for a in done:
        if a.model != first.model:
            latest.setdefault(a.model, a)
    return [first, *(list(latest.values())[:MOST - 1] or done[:1])]


def build(items: list[Analysis], sources: dict[int, list[AnalysisSource]]) -> Versus:
    entries = [entry(a) for a in items]
    first = items[0]
    out = Versus(entries, first.share_price, first.currency)
    if len({a.currency for a in items}) == 1:
        _scale(out)
        out.rows = _rows(items)
        out.verdict = _verdict(entries)
    out.notes = _notes(items, sources)
    return out


def _scale(out: Versus) -> None:
    ends = [v for e in out.entries for v in e.values.values() if v is not None]
    if not ends:
        return
    low, high = min(Decimal(0), *ends), max(out.price, *ends)
    span = (high - low) * Decimal("1.04") or Decimal(1)

    def at(value: Decimal) -> int:
        return int((value - low) / span * 1000)

    out.mark = at(out.price)
    for e in out.entries:
        seen = [v for v in e.values.values() if v is not None]
        if e.base is not None:
            out_left, right = at(min(seen)), at(max(seen))
            e.bar = Bar(out_left, max(right - out_left, 4), at(e.base))


def _rows(items: list[Analysis]) -> list[Row]:
    """Los supuestos del caso base que no coinciden, primero los que más mueven el valor."""
    found = [studies._inputs(a.steps, "base", a.share_price, a.fx) for a in items]
    known = [x for x in found if x is not None]
    if len(known) < 2 or found[0] is None or len({type(x) for x in known}) > 1:
        return []
    rows: dict[str, Row] = {}
    for i, x in enumerate(found[1:], 1):
        for move in studies._moves(found[0], x, []) if x else ():
            for n, (name, before, after) in enumerate(move.rows):
                row = rows.setdefault(
                    name, Row(name, [before, *[None] * (len(items) - 1)], [None] * len(items))
                )
                row.values[i] = after
                # Lo que va por años cambia a la vez, y su efecto se da una sola vez.
                row.effects[i] = move.effect if n == 0 else None
    # Un supuesto que en otra columna es igual al primero no trae cambio: se pone el mismo valor.
    for row in rows.values():
        for i, x in enumerate(found):
            if i and x is not None and row.values[i] is None:
                row.values[i] = row.values[0]

    def size(row: Row) -> Decimal:
        return max((abs(e) for e in row.effects if e is not None), default=Decimal(0))

    def apart(row: Row) -> bool:
        seen = [v for v in row.values if v is not None]
        return max(seen) - min(seen) > SAME * max(abs(v) for v in seen)

    return sorted((r for r in rows.values() if apart(r)), key=size, reverse=True)


def _verdict(entries: list[Entry]) -> str:
    gaps = [e.gap for e in entries if e.gap is not None]
    if len(gaps) < 2:
        return "No hay dos valoraciones que comparar. Abajo tienes lo que dice cada una."
    if all(g < 0 for g in gaps):
        return "Coinciden: el valor base queda por debajo de la cotización en todas."
    if all(g > 0 for g in gaps):
        return "Coinciden: el valor base queda por encima de la cotización en todas."
    return "No coinciden: el valor base queda por encima de la cotización en unas y no en otras."


def _notes(items: list[Analysis], sources: dict[int, list[AnalysisSource]]) -> list[str]:
    """Lo que cambia además de la IA. Sin esto se le echaría la culpa al modelo."""
    out = []
    read = {frozenset((s.title, s.url, len(s.body)) for s in sources[a.id]) for a in items}
    if len(read) > 1:
        out.append("No leyeron los mismos documentos.")
    if len({(a.share_price, a.currency) for a in items}) > 1:
        out.append("La cotización de partida no es la misma.")
    own = [a.steps.get("criterios") or {} for a in items]
    if any(x != own[0] for x in own):
        out.append("No se hicieron con los mismos ajustes, y eso ya cambia la valoración.")
    days = [a.created_at for a in items]
    if max(days) - min(days) > APART:
        out.append("Se hicieron con más de una semana de diferencia.")
    if any(a.updates for a in items):
        out.append("Alguno es una actualización, que hereda parte del análisis anterior.")
    if any(started_by(a) for a in items):
        out.append("En alguno, una parte la hizo otro modelo.")
    if len({a.model for a in items}) == 1:
        out.append("Todos son de la misma IA: esto enseña cuánto cambia de una vez a otra.")
    return out


def started_by(a: Analysis) -> str:
    """El modelo que hizo los primeros agentes, si no es el mismo que terminó."""
    before = a.steps.get("empezado_por") or a.model
    return ai.model_name(before) if before != a.model else ""
