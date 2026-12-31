"""Compañías mineras y petroleras, sus proyectos y cómo se clasifica cada valor.

El catálogo es un archivo que viene con la aplicación y la búsqueda se hace en local: ningún
servicio externo llega a saber qué valores tiene el usuario. Cada proyecto lleva su fuente y la
fecha en que se consultó. Las correcciones del usuario se guardan aparte y mandan sobre él.

Lo que el catálogo no sabe se busca en los análisis del usuario, en el nombre de los fondos y en el
tipo de valor. `label` dice de dónde ha salido cada dato. Lo que solo se intuye no cuenta: se
sugiere, y el usuario lo confirma.
"""

import json
import re
import unicodedata
from dataclasses import dataclass, field, replace
from datetime import date
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Analysis, Instrument, ProjectEdit, ProjectFact, ProjectPlace, User

CATALOG = Path(__file__).parent / "data" / "catalogo.json"
# Compañías de las que solo consta la web oficial, sin proyectos comprobados.
WEBS = CATALOG.with_name("webs.json")
NO_COMPANY = "-"
# Sus condiciones no admiten descargas automáticas, tampoco a través de un proveedor de IA.
NO_ROBOTS = {"sedarplus.ca", "sedi.ca", "asx.com.au", "londonstockexchange.com", "tmx.com"}
METALS = [
    "Oro", "Plata", "Cobre", "Platino y paladio", "Uranio", "Litio", "Níquel", "Cobalto", "Zinc",
    "Plomo", "Tierras raras", "Antimonio", "Wolframio", "Molibdeno", "Titanio y circonio",
    "Metales raros", "Hierro", "Carbón", "Fertilizantes", "Grafeno", "Otros metales",
]
# Se fabrica, no se extrae: «Ideas» y los agentes no pueden juzgar a estas compañías como a mineras.
MADE = ["Grafeno"]
# Lo que vende una petrolera. Van aparte porque «Ideas» y los agentes tratan distinto a las mineras.
FUELS = ["Petróleo", "Gas natural"]
# «Desarrollo»: la compañía lo llama así sin concretar si está en estudio, permisos u obra.
STAGES = ["Exploración", "Recurso definido", "Estudio económico", "Desarrollo", "Construcción",
          "Producción", "Parada", "Regalías", "Sin dato"]
# Fases que forman un recorrido. Las demás («Parada», «Regalías»…) se dicen solo con texto.
TRACK = ["Exploración", "Recurso definido", "Estudio económico", "Desarrollo", "Construcción",
         "Producción"]
# Bolsas de Interactive Brokers. Si falta la bolsa, decide la divisa.
EXCHANGES = {
    "TSE": "CA", "VENTURE": "CA", "CSE": "CA", "PURE": "CA", "NEO": "CA", "AEQLIT": "CA",
    "NYSE": "US", "NASDAQ": "US", "AMEX": "US", "ARCA": "US", "PINK": "US", "OTCQX": "US",
    "OTCQB": "US", "ASX": "AU", "LSE": "GB", "LSEIOB1": "GB", "AIM": "GB",
}
CURRENCIES = {"CAD": "CA", "USD": "US", "AUD": "AU", "GBP": "GB"}
# Palabras que no distinguen a una compañía de otra.
GENERIC = set(
    "the and of inc corp corporation ltd limited plc co company group holdings nv sa ag class cl a"
    " b common shares share new adr ads cdi reg gold silver copper uranium lithium metals metal"
    " mining mines mine minerals mineral resources resource exploration explorations royalty"
    " royalties energy international".split()
)

LEGAL = {"inc", "corp", "corporation", "ltd", "limited", "plc"}
# Lo que un bróker añade al nombre según el tipo de título.
SHARE_WORDS = LEGAL | {"adr", "ads", "cdi", "common", "ord", "reg", "share", "shares", "spon"}

UNKNOWN, NOT_APPLICABLE = "Sin clasificar", "No aplica"
FUND = "Fondos"
# Tipos de valor de Interactive Brokers, y PRIV para la cartera privada escrita a mano.
CLASSES = {
    "FUND": FUND, "PRIV": "Cartera privada", "BOND": "Bonos", "BILL": "Bonos",
    "OPT": "Opciones y warrants", "FOP": "Opciones y warrants", "WAR": "Opciones y warrants",
    "IOPT": "Opciones y warrants",
}
OTHER_CLASS = "Otros activos"
# Lo que no es una compañía con proyectos. El usuario lo puede elegir a mano.
NOT_A_MINER = "No minera"
NOT_A_COMPANY = ["Diversificada", NOT_A_MINER, FUND]
FUND_WORDS = {
    "etf", "etfs", "etc", "etcs", "etn", "ucits", "fund", "fondo", "ishares", "vaneck", "spdr",
}
# También las usan algunas compañías: solo cuentan si el nombre dice además el metal.
MAYBE_FUND = {"trust", "physical", "index"}
METAL_WORDS = {
    "gold": "Oro", "oro": "Oro", "silver": "Plata", "plata": "Plata", "copper": "Cobre",
    "cobre": "Cobre", "uranium": "Uranio", "uranio": "Uranio", "lithium": "Litio",
    "litio": "Litio", "platinum": "Platino y paladio", "palladium": "Platino y paladio",
    "nickel": "Níquel", "cobalt": "Cobalto", "zinc": "Zinc", "antimony": "Antimonio",
    "tungsten": "Wolframio", "iron": "Hierro", "coal": "Carbón",
    "potash": "Fertilizantes", "phosphate": "Fertilizantes", "fertilizer": "Fertilizantes",
    "graphene": "Grafeno", "grafeno": "Grafeno",
}
FUEL_WORDS = {
    "oil": "Petróleo", "petroleum": "Petróleo", "petroleo": "Petróleo", "gas": "Gas natural",
}
# De dónde sale un dato. Se enseña tal cual.
YOURS, CATALOGUE, BY_NAME, STUDY = (
    "Lo pusiste tú", "Catálogo", "Catálogo (mismo nombre)", "Tu análisis"
)
BY_FUND, BY_CLASS = "Nombre del fondo", "Tipo de valor"


@dataclass(frozen=True)
class Project:
    key: str
    name: str
    metals: tuple[str, ...]
    country: str
    stage: str
    stake: Decimal | None
    source: str
    checked: date
    edited: bool = False
    hidden: bool = False
    stake_source: str = ""  # solo si la participación sale de otra página
    stage_source: str = ""  # registro público, si la fase no sale de la compañía. No es su web
    studied: bool = False  # sale de un análisis del usuario
    place: "Place | None" = None  # la que aporta el usuario; la del catálogo la da `places`
    found: "tuple[Finding, ...]" = ()  # lo que la IA copió de un documento


HAND, AI = "mano", "ia"


@dataclass(frozen=True)
class Place:
    """Ubicación que escribió el usuario o que encontró la IA. Sin `at`, se buscó y no apareció."""

    at: tuple[float, float] | None
    origin: str
    source: str
    quote: str
    country: str
    day: date


SEEN = "visto"  # se buscó ese día, apareciera algo o no


@dataclass(frozen=True)
class Finding:
    """Un dato de un proyecto que la IA copió de un documento. Las clases están en `findings`."""

    kind: str
    value: dict[str, Any]
    dated: date | None
    source: str
    quote: str
    country: str
    day: date


@dataclass(frozen=True)
class Company:
    key: str
    name: str
    listings: tuple[tuple[str, str], ...]
    isins: tuple[str, ...]
    projects: tuple[Project, ...]

    @property
    def sites(self) -> list[str]:
        """Sus webs oficiales, sacadas de las fuentes del catálogo."""
        found = (site(u) for p in self.projects for u in (p.source, p.stake_source) if u)
        return list(dict.fromkeys(x for x in found if x))


def site(address: str) -> str:
    """Dominio principal de una dirección web, o vacío si no lo es o no admite programas."""
    text = address.strip().lower()
    host = urlsplit(text if "://" in text else f"//{text}").hostname or ""
    if not re.fullmatch(r"([a-z0-9]([a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,}", host):
        return ""
    parts = host.split(".")
    short = len(parts[-1]) == 2 and parts[-2] in ("com", "co", "net", "org")
    out = ".".join(parts[-3 if short else -2:])
    return "" if out in NO_ROBOTS or out in ("com.au", "co.uk") else out


@dataclass(frozen=True)
class Profile:
    """Lo que se sabe de un valor. `company` falta si no está en el catálogo."""

    key: str
    company: Company | None
    projects: tuple[Project, ...]  # incluye los ocultos, para poder recuperarlos
    chosen: bool  # la compañía la eligió el usuario
    base: tuple[Project, ...] = ()  # como estaban antes de sus correcciones
    by_name: bool = False  # ni el ISIN ni el símbolo constan: solo coincide el nombre

    def original(self, key: str) -> Project | None:
        return next((p for p in self.base if p.key == key), None)

    @property
    def visible(self) -> list[Project]:
        return [p for p in self.projects if not p.hidden]

    @property
    def metals(self) -> list[str]:
        return list(dict.fromkeys(m for p in self.visible for m in p.metals))

    @property
    def countries(self) -> list[str]:
        return list(dict.fromkeys(p.country for p in self.visible))

    @property
    def stages(self) -> list[str]:
        return list(dict.fromkeys(p.stage for p in self.visible))


def _project(data: dict) -> Project:
    stake = data.get("stake")
    return Project(
        data["key"], data["name"], tuple(data["metals"]), data["country"], data["stage"],
        None if stake is None else Decimal(str(stake)), data["source"],
        date.fromisoformat(data["checked"]), stake_source=data.get("stake_source", ""),
        stage_source=data.get("stage_source", ""),
    )


@lru_cache
def catalog() -> dict[str, Company]:
    return {
        c["key"]: Company(
            c["key"], c["name"], tuple((m, t) for m, t in c["listings"]),
            tuple(c.get("isins", ())), tuple(_project(p) for p in c["projects"]),
        )
        for c in json.loads(CATALOG.read_text(encoding="utf-8"))
    }


@lru_cache
def _webs() -> dict[tuple[str, str], tuple[str, str]]:
    return {
        (w["mercado"], w["simbolo"]): (w["nombre"], w["web"])
        for w in json.loads(WEBS.read_text(encoding="utf-8"))
    }


def web(market: str, symbol: str, name: str) -> str:
    """Web oficial de una compañía que no está en el catálogo, o vacío si no consta.

    Exige que el nombre encaje, porque las bolsas reutilizan los símbolos.
    """
    known, address = _webs().get((market, ticker(symbol)), ("", ""))
    return address if known and same_name(known, name) else ""


def plain(text: str) -> str:
    """En minúsculas y sin tildes."""
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()


def words(name: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", plain(name).replace("'", "")))


# Palabras que no distinguen un proyecto de otro, y las que se traducen.
COMMON = {"mine", "mina", "project", "proyecto", "deposit", "property", "complex", "gold", "silver",
          "copper", "de", "la", "el", "los", "las", "the", "of", "and"}
SIDES = {"norte": "north", "sur": "south", "este": "east", "oeste": "west"}


def names(project: Project, text: str) -> bool:
    """¿Nombra ese texto al proyecto? «Los Ricos South» no es «Los Ricos North»."""
    there = {SIDES.get(w, w) for w in words(text)}
    for part in re.split(r"\s+(?:y|and|&)\s+|[/,()]", project.name):
        own = {SIDES.get(w, w) for w in words(part)}
        if own and (own - COMMON or own) <= there:
            return True
    return False


def same_name(a: str, b: str) -> bool:
    """Comparte alguna palabra propia. Evita confundir compañías que reutilizan un símbolo."""
    first, second = words(a), words(b)
    if (first - GENERIC) & (second - GENERIC):
        return True
    return bool(first) and first - LEGAL == second - LEGAL


def ticker(symbol: str) -> str:
    return re.sub(r"[ ./-]+", ".", symbol.strip().upper()).strip(".")


def market(instrument: Instrument) -> str | None:
    return EXCHANGES.get((instrument.exchange or "").upper()) or CURRENCIES.get(
        instrument.currency
    )


def listed(where: str, symbol: str) -> Company | None:
    """La compañía del catálogo que cotiza ahí con ese símbolo."""
    listing = (where, ticker(symbol))
    return next((c for c in catalog().values() if listing in c.listings), None)


def sells_fuel(key: str) -> bool:
    """¿Es una petrolera del catálogo?"""
    company = catalog().get(key)
    return company is not None and all(m in FUELS for p in company.projects for m in p.metals)


def makes_material(key: str) -> bool:
    """¿Es una compañía del catálogo que fabrica un material en vez de extraerlo?"""
    company = catalog().get(key)
    return company is not None and all(m in MADE for p in company.projects for m in p.metals)


def is_miner(key: str) -> bool:
    return key in catalog() and not sells_fuel(key) and not makes_material(key)


def free_key(market: str, symbol: str) -> str:
    """Clave de una compañía que no está en el catálogo."""
    return f"libre:{market}:{ticker(symbol)}"


def match(instrument: Instrument) -> Company | None:
    return recognise(instrument)[0]


def recognise(instrument: Instrument) -> tuple[Company | None, bool]:
    """La compañía, y si solo se reconoce por el nombre.

    Por ISIN o por símbolo y mercado, siempre que el nombre también encaje. Si no, por el nombre
    completo: así se reconoce en una bolsa que no consta en el catálogo.
    """
    if instrument.asset_class != "STK":
        return None, False
    companies = catalog().values()
    if instrument.isin:
        for company in companies:
            if instrument.isin in company.isins:
                return company, False
    listing = (market(instrument), ticker(instrument.symbol))
    for company in companies:
        if listing in company.listings and (
            not instrument.name or same_name(instrument.name, company.name)
        ):
            return company, False
    name = words(instrument.name) - SHARE_WORDS
    if name - GENERIC:
        for company in companies:
            if words(company.name) - SHARE_WORDS == name:
                return company, True
    return None, False


@dataclass(frozen=True)
class Own:
    """Lo que el usuario ha aportado: sus correcciones y los proyectos de sus análisis."""

    edits: dict[str, list[ProjectEdit]]
    studied: dict[str, tuple[Project, ...]]
    places: dict[str, dict[str, Place]] = field(default_factory=dict)
    found: dict[str, dict[str, tuple[Finding, ...]]] = field(default_factory=dict)


def edits(session: Session, user: User) -> Own:
    out: dict[str, list[ProjectEdit]] = {}
    for edit in session.scalars(
        select(ProjectEdit).where(ProjectEdit.user_id == user.id).order_by(ProjectEdit.id)
    ):
        out.setdefault(edit.company_key, []).append(edit)
    where: dict[str, dict[str, Place]] = {}
    for x in session.scalars(select(ProjectPlace).where(ProjectPlace.user_id == user.id)):
        at = None if x.latitude is None or x.longitude is None else (x.latitude, x.longitude)
        where.setdefault(x.company_key, {})[x.project_key] = Place(
            at, x.origin, x.source, x.quote, x.country, x.updated_on)
    facts: dict[str, dict[str, tuple[Finding, ...]]] = {}
    for f in session.scalars(
        select(ProjectFact).where(ProjectFact.user_id == user.id).order_by(ProjectFact.id)
    ):
        mine = facts.setdefault(f.company_key, {})
        mine[f.project_key] = (*mine.get(f.project_key, ()), Finding(
            f.kind, f.value, f.dated, f.source, f.quote, f.country, f.found_on))
    return Own(out, _studied(session, user), where, facts)


def _studied(session: Session, user: User) -> dict[str, tuple[Project, ...]]:
    """Los proyectos del último análisis terminado de cada compañía ajena al catálogo."""
    out: dict[str, tuple[Project, ...]] = {}
    for key, day, projects in session.execute(
        select(
            Analysis.company_key, Analysis.created_at, Analysis.steps["portada"]["proyectos"]
        ).where(
            Analysis.user_id == user.id, Analysis.status == "done",
            Analysis.company_key.like("valor:%") | Analysis.company_key.like("libre:%"),
        ).order_by(Analysis.id)
    ):
        found = {}
        for p in projects or []:
            metals = tuple(m for m in p["metales"] if m in (*METALS, *FUELS))
            name = p["nombre"].strip()[:120]
            if name and metals:
                project = Project(
                    f"analisis:{plain(name)}"[:80], name, metals, _country(p["lugar"]),
                    _stage(p["situacion"]), None, "", day.date(), studied=True,
                )
                found[project.key] = project
        if found:
            out[key] = tuple(found.values())
    return out


def countries() -> list[str]:
    """Los países del catálogo, para reconocerlos y sugerirlos."""
    return sorted({p.country for c in catalog().values() for p in c.projects}, key=plain)


def _country(place: str) -> str:
    found = [c for c in countries() if re.search(rf"\b{re.escape(plain(c))}\b", plain(place))]
    return found[0] if len(found) == 1 else "Sin dato"


def _stage(text: str) -> str:
    """La fase, solo si el análisis empieza diciéndola."""
    start = plain(text).removeprefix("en ").removeprefix("con ")
    for word, stage in (
        ("exploracion", "Exploración"), ("recurso", "Recurso definido"),
        ("estudio", "Estudio económico"), ("construccion", "Construcción"),
        ("produccion", "Producción"), ("parada", "Parada"),
    ):
        if start.startswith(word):
            return stage
    return "Sin dato"


def own_key(instrument: Instrument) -> str:
    """Clave para los proyectos de un valor que no está en el catálogo."""
    return f"valor:{instrument.id}"


def profile(instrument: Instrument, own: Own) -> Profile:
    chosen = instrument.company_key is not None
    company, by_name = catalog().get(instrument.company_key or ""), False
    if not chosen:
        company, by_name = recognise(instrument)
    if company:
        return _profile(company.key, company, company.projects, own, chosen, by_name)
    # El análisis se pudo pedir antes de tener el valor en cartera.
    key, free = own_key(instrument), free_key(market(instrument) or "", instrument.symbol)
    found = [own.studied[k] for k in (key, free) if k in own.studied]
    base = max(found, key=lambda projects: projects[0].checked, default=())
    return _profile(key, None, base, own, chosen)


def known(key: str, own: Own) -> Profile:
    """La ficha de una compañía que no tiene por qué estar en cartera."""
    company = catalog().get(key)
    base = company.projects if company else own.studied.get(key, ())
    return _profile(key, company, base, own, False)


def _profile(
    key: str, company: Company | None, base: tuple[Project, ...], own: Own, chosen: bool,
    by_name: bool = False,
) -> Profile:
    projects = {p.key: p for p in base}
    for e in own.edits.get(key, []):
        projects[e.project_key] = Project(
            e.project_key, e.name, tuple(e.metals), e.country, e.stage, e.stake, e.source,
            e.updated_on, edited=True, hidden=e.hidden,
        )
    where, facts = own.places.get(key, {}), own.found.get(key, {})
    found = tuple(replace(p, place=where.get(p.key), found=tuple(
        f for f in facts.get(p.key, ()) if f.country == p.country)) for p in projects.values())
    return Profile(key, company, found, chosen, base, by_name)


@dataclass(frozen=True)
class Label:
    """Una etiqueta de un valor y de dónde sale. Sin `names`, no se sabe."""

    names: list[str]
    origin: str = ""


def named_metals(name: str, vocabulary: dict[str, str] = METAL_WORDS) -> list[str]:
    found = words(name)
    return list(dict.fromkeys(m for w, m in vocabulary.items() if w in found))


def suggestion(name: str) -> str:
    """Metal que sugiere el nombre de una compañía. No basta para darlo por bueno."""
    found = named_metals(name, METAL_WORDS | FUEL_WORDS)
    return found[0] if found else ""


def is_fund(instrument: Instrument, profile: Profile) -> bool:
    """¿Es un fondo? También los cotizados, que el bróker declara como acciones."""
    if instrument.asset_class == "FUND":
        return True
    found = words(instrument.name)
    return not profile.visible and bool(
        found & FUND_WORDS or named_metals(instrument.name) and found & MAYBE_FUND
    )


def automatic(instrument: Instrument, profile: Profile, attr: str) -> Label:
    """Lo que se sabe de «metal», «country» o «stage» sin mirar la clasificación general."""
    if profile.visible:
        names = {
            "metal": profile.metals, "country": profile.countries, "stage": profile.stages,
        }[attr]
        if any(p.edited for p in profile.visible):
            return Label(names, YOURS)
        if profile.company is None:
            return Label(names, STUDY)
        return Label(names, BY_NAME if profile.by_name else CATALOGUE)
    metals = named_metals(instrument.name)
    fund = is_fund(instrument, profile)
    if instrument.asset_class == "STK" and not fund:
        if attr != "metal" and instrument.metal in NOT_A_COMPANY:
            return Label([NOT_APPLICABLE], YOURS)
        return Label([])
    if attr != "metal":
        return Label([NOT_APPLICABLE], BY_CLASS)
    if fund and metals:
        return Label(metals, BY_FUND)
    return Label(
        [FUND if fund else CLASSES.get(instrument.asset_class, OTHER_CLASS)],
        BY_FUND if fund and instrument.asset_class == "STK" else BY_CLASS,
    )


def label(instrument: Instrument, profile: Profile, attr: str) -> Label:
    """La etiqueta que cuenta. Manda lo último que concretó el usuario.

    Si lo que eligió coincide con parte de lo que ahora se sabe, se usa lo más completo.
    """
    found = automatic(instrument, profile, attr)
    typed = getattr(instrument, attr)
    if typed == NOT_A_MINER and found.names and all(p.metals and set(p.metals) <= set(MADE)
                                                    for p in profile.visible):
        return found  # no se contradicen: fabrica un material
    if not typed or typed in found.names or any(p.edited for p in profile.visible):
        return found
    return Label([typed], YOURS)


@dataclass(frozen=True)
class Sheet:
    """Un valor en la pantalla «Valores»."""

    instrument: Instrument
    profile: Profile
    labels: dict[str, Label]
    missing: list[str]  # lo que no se sabe y hay que preguntar
    replaced: list[str]  # lo que se sabría si el usuario no hubiera puesto otra cosa
    hint: str
    listed_name: str

    @property
    def key(self) -> str:
        return own_key(self.instrument)

    @property
    def origins(self) -> list[str]:
        return list(dict.fromkeys(x.origin for x in self.labels.values() if x.origin))


def sheet(instrument: Instrument, profile: Profile, listed_name: str = "") -> Sheet:
    """`listed_name` es el de la lista pública de símbolos, para lo que se apuntó sin nombre."""
    labels = {a: label(instrument, profile, a) for a in ("metal", "country", "stage")}
    replaced: list[str] = []
    for attr, used in labels.items():
        known = automatic(instrument, profile, attr)
        if known.names and known.names != used.names:
            replaced += known.names
    return Sheet(
        instrument, profile, labels,
        # Sin el metal no se sabe qué es. El país y la fase se piden a la vez, si se saben.
        [a for a, x in labels.items() if not x.names] if not labels["metal"].names else [],
        replaced, suggestion(instrument.name or listed_name), listed_name,
    )


def save_edit(session: Session, user: User, company_key: str, project: Project) -> None:
    edit = find_edit(session, user, company_key, project.key)
    if edit is None:
        edit = ProjectEdit(user_id=user.id, company_key=company_key, project_key=project.key)
        session.add(edit)
    edit.name, edit.metals, edit.country = project.name, list(project.metals), project.country
    edit.stage, edit.stake, edit.source = project.stage, project.stake, project.source
    edit.updated_on, edit.hidden = project.checked, project.hidden


def find_edit(
    session: Session, user: User, company_key: str, project_key: str
) -> ProjectEdit | None:
    return session.scalar(
        select(ProjectEdit).where(
            ProjectEdit.user_id == user.id, ProjectEdit.company_key == company_key,
            ProjectEdit.project_key == project_key,
        )
    )
