"""Los análisis de una compañía: de quién son, cómo se actualiza uno y qué ha cambiado.

Aquí no se llama a la IA. Los avisos y las diferencias los calcula el programa.
"""

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from . import (
    agents,
    ai,
    brief,
    companies,
    criteria,
    gather,
    manual,
    remarks,
    sec,
    symbols,
    valuation,
    watch,
)
from .models import Analysis, AnalysisSource, Instrument, Price, SecFiling, Symbol, User

CURRENCIES = {"CA": "CAD", "US": "USD", "AU": "AUD", "GB": "GBP"}
PASTED = 4
NOTES = 15
# A partir de aquí conviene empezar de cero: cada actualización hereda los errores de la anterior.
MAX_UPDATES = 3
MAX_AGE = timedelta(days=183)
BIG_NEWS = re.compile(
    r"feasibility|preliminary economic assessment|technical report|mineral (resource|reserve)"
    r"|(resource|reserve) (estimate|update)|\bmerger\b|\bacquisition\b"
    r"|to acquire|arrangement agreement"
    r"|viabilidad|estudio económico|informe técnico|recursos? mineral|fusión|adquisición",
    re.I,
)


# --- La compañía -------------------------------------------------------------------------------


@dataclass
class Subject:
    """Compañía que se puede analizar. `keys` son todas las claves con las que se guardó."""

    key: str
    name: str
    keys: set[str]
    own: bool  # el usuario la tiene, la tuvo o la sigue
    currency: str = ""
    price: Price | None = None

    @property
    def company(self) -> companies.Company | None:
        return companies.catalog().get(self.key)

    @property
    def sites(self) -> list[str]:
        if self.company:
            return self.company.sites
        free = (k.split(":", 2)[1:] for k in sorted(self.keys) if k.startswith("libre:"))
        found = (companies.web(market, ticker, self.name) for market, ticker in free)
        return list(dict.fromkeys(x for x in found if x))

    @property
    def currencies(self) -> list[str]:
        """Divisas en las que cotiza. La primera es la que tiene el usuario, si la tiene."""
        found = [CURRENCIES[m] for m, _ in self.company.listings] if self.company else []
        return list(dict.fromkeys(c for c in [self.currency, *found] if c))


def _of_instrument(session: Session, i: Instrument, profile: companies.Profile) -> Subject:
    where = companies.market(i) or ""
    known = i.currency in CURRENCIES.values()
    return Subject(
        profile.key, profile.company.name if profile.company else i.name or i.symbol,
        {profile.key, companies.own_key(i), companies.free_key(where, i.symbol)}, True,
        i.currency if known else "",
        session.scalar(
            select(Price).where(Price.instrument_id == i.id)
            .order_by(Price.price_date.desc()).limit(1)
        ) if known else None,
    )


def own(session: Session, user: User) -> list[Subject]:
    """Las compañías del usuario: valores que tiene o tuvo y las que sigue."""
    found: dict[str, Subject] = {}
    edits = companies.edits(session, user)
    for i in session.scalars(
        select(Instrument).where(Instrument.user_id == user.id, Instrument.asset_class == "STK")
        .order_by(Instrument.id)
    ):
        s = _of_instrument(session, i, companies.profile(i, edits))
        if s.key in found:
            found[s.key].keys |= s.keys
        else:
            found[s.key] = s
    for w in watch.watches(session, user):
        if any(w.company_key in s.keys for s in found.values()):
            continue
        company = companies.catalog().get(w.company_key)
        found[w.company_key] = Subject(
            w.company_key, company.name if company else w.name, {w.company_key}, True,
            CURRENCIES.get(w.market, ""),
        )
    return sorted(found.values(), key=lambda s: s.name.lower())


def subject(session: Session, user: User, key: str) -> Subject | None:
    """Una compañía suya, del catálogo o de la lista de símbolos. None si no existe o es ajena."""
    for s in own(session, user):
        if key in s.keys:
            return s
    company = companies.catalog().get(key)
    if company is None:
        market, _, ticker = key.removeprefix("libre:").partition(":")
        listed = symbols.get(session, market, ticker) if key.startswith("libre:") else None
        if listed is None:
            return None
        return Subject(
            companies.free_key(market, ticker), listed.name, {key}, False, CURRENCIES[market]
        )
    return Subject(key, company.name, {key}, False, CURRENCIES[company.listings[0][0]])


def choices(session: Session, user: User) -> list[dict[str, Any]]:
    """Compañías para el buscador: las del usuario y el catálogo. No se consulta a nadie."""
    mine = own(session, user)
    known = {s.key for s in mine}
    tickers_of = {
        i.id: i.symbol for i in session.scalars(
            select(Instrument).where(Instrument.user_id == user.id)
        )
    }
    out = []
    for s in mine:
        tickers = [t for _, t in s.company.listings] if s.company else [
            tickers_of[int(k.split(":")[1])] for k in s.keys if k.startswith("valor:")
        ] or [k.split(":")[-1] for k in s.keys if k.startswith("libre:")]
        out.append({
            "k": s.key, "n": s.name, "t": sorted(set(tickers)), "o": True,
            # Para no repetirla si también está en la lista de símbolos.
            "x": sorted(k for k in s.keys if k.startswith("libre:")),
        })
    for c in companies.catalog().values():
        if c.key not in known:
            out.append({
                "k": c.key, "n": c.name, "t": sorted({t for _, t in c.listings}), "o": False
            })
    # Las de fuera del catálogo que ya se analizaron, para no tener que buscarlas otra vez.
    names = {str(x["n"]).lower() for x in out}
    for name in session.scalars(
        select(Analysis.company).where(Analysis.user_id == user.id, Analysis.company_key == "")
        .distinct().order_by(Analysis.company)
    ):
        if name.lower() not in names:
            names.add(name.lower())
            out.append({"k": "", "n": name, "t": [], "o": True})
    return out


# Bolsa delante («TSXV: ABC») o detrás («ABC.V»), como la escriben otras webs.
BEFORE = re.compile(
    r"^(TSX|TSXV|TSX-V|CSE|NEO|CBOE|NYSE|NASDAQ|AMEX|OTC[A-Z]*|ASX|LSE|AIM)\s*:\s*", re.I
)
AFTER = re.compile(r"\.(V|TO|CN|NE|AX|L|N|O)$", re.I)


def find(items: list[dict[str, Any]], text: str) -> list[dict[str, Any]]:
    """Lo mismo que hace `buscador.js` en el navegador, para cuando no hay JavaScript.

    Símbolo exacto, comienzo de cada palabra y, por último, un trozo del nombre.
    """
    symbol = BEFORE.sub("", text.strip())
    tickers = {companies.ticker(symbol), companies.ticker(AFTER.sub("", symbol))}
    # «Inc» o «Ltd» no distinguen nada, y el catálogo no los lleva.
    wanted, joined = companies.words(text) - companies.LEGAL, _joined(text)

    def rank(x: dict[str, Any]) -> int | None:
        if tickers & set(x["t"]):
            return 0
        have = companies.words(f"{x['n']} {' '.join(x['t'])}")
        if wanted and all(any(h.startswith(w) for h in have) for w in wanted):
            return 1
        return 2 if len(joined) > 2 and joined in _joined(x["n"]) else None

    ranked = [(r, i) for i, x in enumerate(items) if (r := rank(x)) is not None]
    return [items[i] for _, i in sorted(ranked)]


def close(items: list[dict[str, Any]], text: str) -> list[dict[str, Any]]:
    """Nombres parecidos, por si hay una errata o sobra una palabra. Es solo una sugerencia."""
    wanted = companies.words(text) - companies.GENERIC
    return [
        x for x in items if wanted
        and all(any(_alike(w, h) for h in companies.words(x["n"])) for w in wanted)
    ]


def _joined(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", companies.plain(text))


def _alike(a: str, b: str) -> bool:
    """Una errata en palabras de cuatro letras o más, y dos a partir de ocho."""
    if b.startswith(a):
        return True
    allowed = 0 if len(a) < 4 else 1 if len(a) < 8 else 2
    if a[0] != b[0] or abs(len(a) - len(b)) > allowed:
        return False
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        last, row[0] = row[0], i
        for j, y in enumerate(b, 1):
            last, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, last + (x != y))
    return row[-1] <= allowed


def order(sites: Iterable[str], since: date | None = None) -> dict[str, Any]:
    """Encargo de buscar en esas webs, y en la SEC, lo publicado desde un día."""
    return {"encargo": {"sitios": list(sites), "desde": since.isoformat() if since else None}}


def last_sites(past: Iterable[Analysis]) -> list[str]:
    """La web que se usó la última vez, para las compañías que no están en el catálogo."""
    return next((a.steps["encargo"]["sitios"] for a in past if "encargo" in a.steps), [])


def history(session: Session, user: User, keys: Iterable[str], name: str) -> list[Analysis]:
    """Sus análisis, el último primero. Los que se escribieron a mano se unen por el nombre."""
    return list(session.scalars(
        select(Analysis).where(Analysis.user_id == user.id, or_(
            Analysis.company_key.in_([k for k in keys if k]),
            and_(Analysis.company_key == "", func.lower(Analysis.company) == name.lower()),
        )).order_by(Analysis.id.desc())
    ))


def groups(items: Iterable[Analysis]) -> list[list[Analysis]]:
    """Los análisis de cada compañía, juntos."""
    out: dict[str, list[Analysis]] = {}
    for a in items:
        out.setdefault(a.company_key or a.company.lower(), []).append(a)
    return list(out.values())


def siblings(session: Session, user: User, a: Analysis) -> list[Analysis]:
    found = subject(session, user, a.company_key) if a.company_key else None
    return history(session, user, found.keys if found else [a.company_key], a.company)


# --- Documentos --------------------------------------------------------------------------------


def notes(session: Session, key: str, used: Iterable[AnalysisSource] = ()) -> list[SecFiling]:
    """Notas de la SEC ya descargadas que todavía no se han usado."""
    urls = {s.url for s in used}
    return [
        n for n in sec.news(session, [key], NOTES) if n.body and sec.original(n) not in urls
    ] if key in companies.catalog() else []


def read_documents(
    session: Session, form: Mapping[str, str], chosen: Iterable[str], key: str,
    needed: bool = True,
) -> list[AnalysisSource]:
    """Los documentos del formulario. Lanza ManualError si algo no vale."""
    out = []
    for n in range(1, PASTED + 1):
        body = form.get(f"texto{n}", "").replace("\x00", "").strip()
        if not body:
            continue
        url, dated = form.get(f"url{n}", "").strip()[:500], form.get(f"fecha{n}", "")
        out.append(AnalysisSource(
            title=form.get(f"titulo{n}", "").strip()[:200] or f"Documento {n}",
            url=url if url.startswith("https://") else "",
            dated=manual.day(dated) if dated else None, body=body, carried=False,
        ))
    for accession in dict.fromkeys(chosen):
        note = session.get(SecFiling, accession)
        if note is None or note.form not in sec.NEWS or note.company_key != key or not note.body:
            raise manual.ManualError("Una de las notas elegidas no es de esta compañía.")
        out.append(AnalysisSource(
            title=(note.title or "Nota de prensa")[:200], url=sec.original(note),
            dated=note.filed_on, body=note.body, carried=False,
        ))
    if not out and needed:
        raise manual.ManualError("Falta algún documento: pega uno o elige una nota.")
    return out


def length(sources: Iterable[AnalysisSource], carried: bool = False) -> int:
    """Caracteres que se envían; con `carried`, también los de análisis anteriores."""
    return sum(len(s.body) for s in sources if carried or not s.carried)


def save(
    session: Session, analysis: Analysis, sources: list[AnalysisSource],
    before: Analysis | None = None,
) -> None:
    """Guarda un análisis nuevo. Si continúa otro, `before`, se lleva las notas de la persona."""
    session.add(analysis)
    session.flush()
    if before:
        remarks.carry(session, before, analysis)
    for source in sources:
        source.analysis_id = analysis.id
    session.add_all(sources)
    session.commit()


# --- Actualizar --------------------------------------------------------------------------------


def listing(session: Session, found: Subject) -> Symbol | None:
    """El valor de la lista de símbolos con el que buscar su precio, en su primera divisa."""
    if found.key.startswith("libre:"):
        _, market, ticker = found.key.split(":", 2)
        return symbols.get(session, market, ticker)
    for market, ticker in found.company.listings if found.company else ():
        if CURRENCIES[market] == found.currencies[0]:
            return symbols.get(session, market, ticker)
    return None


def share_past(a: Analysis) -> dict[str, Any]:
    """El último año de la acción, si se guardó. Acompaña al precio de ese mismo análisis."""
    return {"historico": a.steps["historico"]} if "historico" in a.steps else {}


def snapshot(a: Analysis) -> dict[str, Any]:
    """Lo que hace falta de un análisis para partir de él y compararlo después."""
    keep = {k: v for k, v in a.steps.items() if k not in ("base", *FRONT)}
    if criteria.mixed(a.steps):
        keep["criterios_informes"] = criteria.origin(a.steps)
    return {
        **keep, "fecha": a.created_at.date().isoformat(), "share_price": str(a.share_price),
        "fx": str(a.fx),
    }


def update_of(
    session: Session, before: Analysis, price: Decimal, rate: Decimal,
    documents: list[AnalysisSource], sites: Iterable[str] = (),
    past: dict[str, Any] | None = None,
) -> Analysis:
    """Prepara la actualización de un análisis terminado. No envía nada."""
    after = Analysis(
        user_id=before.user_id, company=before.company, company_key=before.company_key,
        updates=before.updates + 1, full_on=before.full_on or before.created_at.date(),
        share_price=price, currency=before.currency, fx=rate, status=agents.DRAFT,
        language=before.language,
        provider="", model="", steps={
            "base": snapshot(before), **agents.business(before.steps),
            **(order(sites, before.created_at.date()) if sites else {}),
            **({"historico": past} if past else {}), **same_ai(before),
        },
    )
    old = [
        AnalysisSource(title=s.title, url=s.url, dated=s.dated, body=s.body, carried=True)
        for s in agents.sources_of(session, before)
    ]
    save(session, after, [*old, *documents], before)
    return after


def redo(session: Session, a: Analysis, rate: Decimal | None) -> Analysis:
    """Prepara un análisis completo con todos los documentos. No envía nada.

    De uno terminado sale otro nuevo. Una actualización sin terminar se convierte en completa.
    """
    sources = agents.sources_of(session, a)
    again = order(a.steps["encargo"]["sitios"]) if "encargo" in a.steps else {}
    again |= agents.business(a.steps) | share_past(a) | same_ai(a)
    if a.status == agents.DONE:
        full = Analysis(
            user_id=a.user_id, company=a.company, company_key=a.company_key, updates=0,
            share_price=a.share_price, currency=a.currency, fx=rate or a.fx, status=agents.DRAFT,
            language=a.language, provider="", model="", steps={"base": snapshot(a), **again},
        )
        save(session, full, [
            AnalysisSource(title=s.title, url=s.url, dated=s.dated, body=s.body, carried=False)
            for s in sources
        ], a)
        return full
    a.updates, a.full_on, a.error, a.status = 0, None, None, agents.DRAFT
    a.steps = {"base": a.steps["base"], **again}
    for s in sources:
        s.carried = False
    session.commit()
    return a


def same_ai(a: Analysis) -> dict[str, str]:
    """La IA elegida para comparar, si no es la principal."""
    return {"ia": a.steps["ia"]} if "ia" in a.steps else {}


def second_opinion(session: Session, a: Analysis, slot: str) -> Analysis:
    """Prepara el mismo análisis para otra IA. No envía nada.

    Parte de los mismos documentos, precio y cambio de divisa, y no de lo que concluyó la primera.
    Vacío, `slot` es la IA principal.
    """
    again = Analysis(
        user_id=a.user_id, company=a.company, company_key=a.company_key, updates=0,
        share_price=a.share_price, currency=a.currency, fx=a.fx, status=agents.DRAFT,
        language=a.language, provider="", model="",
        steps={
            **agents.business(a.steps), **share_past(a), **({"ia": slot} if slot else {}),
            # Con los mismos ajustes: si no, la diferencia no sería de la IA.
            # Si no tenía, va vacío a propósito: sin la clave se tomarían los de hoy.
            "criterios": a.steps.get("criterios") or {},
        },
    )
    save(session, again, [
        AnalysisSource(title=s.title, url=s.url, dated=s.dated, body=s.body, carried=False)
        for s in agents.sources_of(session, a)
    ])
    return again


# Agentes que se pueden repetir sobre un análisis hecho, sin volver a buscar ni a leer.
FRONT = ("portada", "traduccion")
LAST = {
    "valoracion": ("valoracion", "contrario", "auditor"), "contrario": ("contrario", "auditor"),
    "compania": ("compania", "valoracion", "contrario", "auditor"),
}


def stale(a: Analysis) -> bool:
    """El contrario y el auditor opinaron sobre unas cuentas que hoy salen distintas."""
    return a.status == agents.DONE and brief.outdated(a)


def repeat(session: Session, a: Analysis, first: str) -> Analysis:
    """Copia un análisis terminado sin sus últimos agentes, para repetir solo esos.

    Si se repite la valoración, con los ajustes de hoy; si no, con los que tenía.
    """
    steps = {k: v for k, v in a.steps.items() if k not in (*LAST[first], *FRONT)}
    # Quién hizo los agentes que no se repiten, para decirlo si ahora los repite otro modelo.
    steps.setdefault("empezado_por", a.model)
    if first != "contrario":
        steps = criteria.again(steps, session.get_one(User, a.user_id).criteria)
    again = Analysis(
        user_id=a.user_id, company=a.company, company_key=a.company_key, updates=a.updates,
        full_on=a.full_on, share_price=a.share_price, currency=a.currency, fx=a.fx,
        status=agents.DRAFT, language=a.language, provider="", model="", steps=steps,
    )
    if first != "contrario":
        steps.pop("resultado", None)
        steps.pop("caja", None)
    else:
        again.steps = {**steps, "resultado": agents.results(a)}
    save(session, again, [
        AnalysisSource(title=s.title, url=s.url, dated=s.dated, body=s.body, carried=s.carried)
        for s in agents.sources_of(session, a)
    ], a)
    return again


def advice(a: Analysis, sources: list[AnalysisSource], today: date) -> list[str]:
    """Motivos para rehacer el análisis entero en lugar de actualizarlo."""
    out = []
    new = [s for s in sources if not s.carried]
    big = [s.title for s in new if BIG_NEWS.search(f"{s.title}\n{s.body[:1500]}")]
    if big:
        out.append(
            f"«{big[0]}» parece traer un estudio, un recurso o una operación que cambia la "
            "compañía de arriba abajo."
        )
    if a.updates > MAX_UPDATES:
        out.append(
            f"Sería la {a.updates}.ª actualización seguida, y cada una hereda los errores de la "
            "anterior."
        )
    if a.full_on and today - a.full_on > MAX_AGE:
        out.append(f"El último análisis completo es del {a.full_on:%d/%m/%Y}, hace más de 6 meses.")
    old = length(sources, True) - length(sources)
    if old and length(new) > old * 0.6:
        out.append("Hay casi tanto texto nuevo como antiguo, así que se ahorra poco.")
    return out


def costs(
    settings: ai.Settings, sources: list[AnalysisSource], update: bool, search: bool
) -> dict[str, Decimal]:
    """Coste aproximado, según cuántos agentes se repitan, y el de hacerlo entero."""
    # Los sondeos o las prospecciones, la compañía y la portada.
    every = len(agents.ROLES) + 3
    reports = sum(issubclass(r.answer, agents.Report) for r in agents.ROLES)
    # Lo que se encuentre suma unos 200.000 caracteres de citas; en una actualización, 50.000.
    new = length(sources) + (0 if not search else 50_000 if update else 200_000)
    looking = gather.expected(settings, update) if search else Decimal(0)
    return {
        # Lo que añaden las tablas de sondeos o de prospecciones, si las hay. Ya está en los demás.
        "tables": (gather.tables(settings, update) if search else Decimal(0)) + agents.likely(
            settings, new, every) - agents.likely(settings, new, every - 1),
        "low": looking + agents.likely(settings, new, every - reports if update else every),
        "high": looking + agents.likely(settings, new, every),
        "full": (gather.expected(settings) if search else Decimal(0)) + agents.likely(
            settings, length(sources, True) + (200_000 if search else 0), every),
    }


# --- Lo más relevante --------------------------------------------------------------------------


@dataclass
class Point:
    title: str
    figures: list[str] = field(default_factory=list)


@dataclass
class Summary:
    """Portada del resultado. Solo ordena lo que ya han dicho los agentes y las cuentas."""

    good: list[Point]
    bad: list[Point]
    watch: list[Point]
    missing: list[Point]
    base: valuation.Result | None = None
    inputs: valuation.Inputs | valuation.Oil | None = None
    gap: Decimal | None = None  # valor base frente a la cotización
    scale: dict[str, int] = field(default_factory=dict)  # posiciones de 0 a 1000


def summary(a: Analysis, limit: int = 4) -> Summary | None:
    if "contrario" not in a.steps:
        return None
    steps = a.steps
    against, risks = steps["contrario"], steps["riesgos"]

    def claims(effect: str) -> list[Point]:
        return [
            Point(c["texto"], c["cifras"]) for role in ("geologia", "finanzas", "riesgos")
            for c in steps[role]["afirmaciones"]
            if c.get("efecto") == effect and c["tipo"] == "hecho" and not c["sin_respaldo"]
        ]

    def blows(key: str) -> list[Point]:
        return [Point(g["titulo"], g["cifras"]) for g in against[key]]

    out = Summary(
        good=[*blows("a_favor"), *claims("a favor")][:limit],
        bad=[*blows("golpes"), *claims("en contra")][:limit],
        watch=[Point(x) for x in [*risks["cambiaria_de_opinion"], *against["comprobaciones"]]][
            :limit],
        missing=[Point(x) for x in dict.fromkeys(
            [*steps["datos"]["faltan"], *(steps.get("fuentes") or {}).get("faltan", [])]
        )][:limit],
    )
    found = {}
    for name in agents.SCENARIOS:
        x = _inputs(steps, name, a.share_price, a.fx)
        if x:
            found[name] = valuation.value(x).per_share
            if name == "base":
                out.inputs, out.base = x, valuation.value(x)
    if out.base:
        out.gap = out.base.per_share / a.share_price - 1
    if len(found) == len(agents.SCENARIOS):
        marks = {**found, "precio": a.share_price}
        low, high = min(marks.values()), max(marks.values())
        out.scale = {
            k: int(40 + 920 * (v - low) / (high - low)) if high > low else 500
            for k, v in marks.items()
        }
    return out


# --- Qué ha cambiado ---------------------------------------------------------------------------

# La producción y sus costes van juntos: un cambio de años en una sola no se puede calcular.
MINE = ("production", "cost", "sustaining")
WELLS = ("rate", "cost", "drilling")


@dataclass
class Move:
    """Supuestos que cambian a la vez: nombre, antes y después. Los que van por años, resumidos."""

    rows: list[tuple[str, Decimal, Decimal]]
    effect: Decimal  # en valor por acción
    reasons: list[dict]


@dataclass
class Comparison:
    since: date
    values: dict[str, tuple[Decimal | None, Decimal | None]]  # valor por acción, por escenario
    price: tuple[Decimal, Decimal]
    moves: list[Move] = field(default_factory=list)
    doubts: list[str] = field(default_factory=list)


def _inputs(
    steps: dict, name: str, price: Decimal, rate: Decimal
) -> valuation.Inputs | valuation.Oil | None:
    try:
        proposed = (steps.get("valoracion") or {}).get(name) or {}
        return valuation.read({**proposed, "share_price": price, "fx": rate})
    except valuation.ValuationError:
        return None


def compare(a: Analysis) -> Comparison | None:
    """Diferencias con el análisis del que parte. None si no parte de ninguno."""
    base = a.steps.get("base")
    if not base or "valoracion" not in a.steps:
        return None
    values, pairs = {}, {}
    for name in agents.SCENARIOS:
        x = _inputs(base, name, Decimal(base["share_price"]), Decimal(base["fx"]))
        y = _inputs(a.steps, name, a.share_price, a.fx)
        pairs[name] = (x, y)
        values[name] = (
            valuation.value(x).per_share if x else None, valuation.value(y).per_share if y else None
        )
    out = Comparison(
        date.fromisoformat(base["fecha"]), values, (Decimal(base["share_price"]), a.share_price)
    )
    x, y = pairs["base"]
    if x and y and type(x) is type(y):
        out.moves = _moves(x, y, a.steps["valoracion"].get("cambios", []))
    out.doubts = _doubts(a, out)
    return out


def _row(
    name: str, x: valuation.Inputs | valuation.Oil, y: valuation.Inputs | valuation.Oil
) -> tuple[str, Decimal, Decimal]:
    def one(value: Decimal | int | tuple[Decimal, ...]) -> Decimal:
        if isinstance(value, tuple):
            total = sum(value, Decimal(0))
            return total if name == "production" else total / len(value)
        return Decimal(value)

    label = {
        "production": "Producción total", "cost": "Coste medio por unidad",
        "sustaining": "Inversión de mantenimiento, media anual",
        "rate": "Producción diaria, media del plan",
        "drilling": "Inversión en pozos, media anual del plan",
    }.get(name) or valuation.labels(isinstance(x, valuation.Oil))[name][0]
    return label, one(getattr(x, name)), one(getattr(y, name))


def _moves(
    x: valuation.Inputs | valuation.Oil, y: valuation.Inputs | valuation.Oil, changes: list[dict]
) -> list[Move]:
    """Cambia los supuestos de uno en uno. La suma de los efectos es la diferencia total."""
    oil = isinstance(x, valuation.Oil)
    years = WELLS if oil else MINE
    groups = [
        years, *((n,) for n in valuation.labels(oil) if n not in years and n != "share_price")
    ]
    out, last = [], valuation.value(x).per_share
    for group in groups:
        names = [n for n in group if getattr(x, n) != getattr(y, n)]
        if not names:
            continue
        rows = [_row(n, x, y) for n in names]
        x = replace(x, **{n: getattr(y, n) for n in group})
        now = valuation.value(x).per_share
        out.append(Move(
            rows, now - last, [c for c in changes if c["supuesto"] in names],
        ))
        last = now
    return sorted(out, key=lambda m: abs(m.effect), reverse=True)


def _doubts(a: Analysis, c: Comparison) -> list[str]:
    """Motivos para no fiarse de una actualización ya hecha."""
    if not a.updates:
        return []
    out = []
    data = a.steps["datos"]
    if data["rehacer"]:
        out.append("El primer agente avisó de que las novedades pedían un análisis completo.")
    old = len(a.steps["base"]["datos"]["cifras"])
    if len(data["sustituidas"]) * 3 >= old:
        out.append(f"Han cambiado {len(data['sustituidas'])} de las {old} cifras de partida.")
    before, after = c.values["base"]
    if before and after is not None and abs(after - before) > abs(before) * Decimal("0.3"):
        out.append("El valor por acción se ha movido más de un 30 %.")
    if (a.steps.get("auditor") or {}).get("veredicto") == "rechazado":
        out.append("El auditor ha rechazado el resultado.")
    # El cambio de divisa lo pone el programa, y los ajustes, la persona: no necesitan motivo.
    known = {valuation.LABELS[k][0] for k in ("fx", *criteria.imposed(a.steps))}
    silent = [
        name for m in c.moves if not m.reasons for name, _, _ in m.rows if name not in known
    ]
    if silent:
        out.append(f"Hay supuestos cambiados sin explicar: {', '.join(silent).lower()}.")
    return out
