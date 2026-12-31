"""Lo que cada persona añade a sus proyectos: ubicaciones escritas y lo que la IA encuentra.

Los informes técnicos canadienses y los de la SEC tienen que decir dónde está la propiedad. La IA
los busca solo en la web oficial de la compañía y en la SEC, porque SEDAR+ y ASX no admiten
programas. No se guarda lo que ella escribe: las coordenadas tienen que aparecer tal cual en un
documento abierto en esa misma respuesta, el programa las lee y comprueba que caen en el país. La
geología, los recursos y las reservas van en la misma petición y los comprueba `findings`.

Salen del equipo el nombre de la compañía y los de sus proyectos, nunca cantidades ni importes.
"""

import logging
import re
import threading
from collections.abc import Collection
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from . import ai, companies, coordinates, findings, gather, places, refresh, studies, usage, watch
from .db import describe, engine
from .models import ImportRun, Instrument, ProjectPlace, User

LOCK = 7_625_011
SOURCE = "ubicacion"
AGAIN = timedelta(days=90)  # lo que no apareció no se vuelve a pagar antes, salvo que se pida
MOST = 8  # proyectos por petición: con más, la respuesta no cabe
SEARCHES, PAGES = 5, 6
log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Target:
    """Una compañía del usuario, en cartera o en seguimiento, con sus proyectos."""

    name: str
    listings: tuple[tuple[str, str], ...]
    profile: companies.Profile

    @property
    def key(self) -> str:
        return self.profile.key

    @property
    def missing(self) -> list[companies.Project]:
        return [p for p in self.profile.visible if places.at(self.profile, p) is None]

    def wants(self, today: date | None = None) -> list["Want"]:
        """Qué falta de cada proyecto. Con `today`, sin lo que ya se buscó hace poco."""
        out = []
        for p in self.profile.visible:
            what, limit = [], today - AGAIN if today else None
            tried = p.place.day if p.place and p.place.at is None and (
                p.place.country == p.country) else None
            if p in self.missing and not (limit and tried and tried > limit):
                what.append(findings.PLACE)
            seen = next((f.day for f in p.found if f.kind == findings.SEEN), None)
            if not (limit and seen and seen > limit):
                what += places.gaps(self.profile, p)
            if what:
                out.append(Want(p, tuple(what)))
        return out


@dataclass(frozen=True)
class Want:
    project: companies.Project
    what: tuple[str, ...]


Chosen = list[tuple[Target, list[Want]]]


def targets(session: Session, user: User, held: Collection[int], key: str = "") -> list[Target]:
    """Sus compañías con proyectos. Con `key`, solo esa, aunque ya no esté en cartera."""
    edits, out = companies.edits(session, user), {}
    for i in session.scalars(
        select(Instrument).where(Instrument.user_id == user.id).order_by(Instrument.id)
    ):
        if i.asset_class != "STK" or not key and i.id not in held:
            continue
        profile = companies.profile(i, edits)
        company = profile.company
        out[profile.key] = Target(
            company.name if company else i.name or i.symbol,
            company.listings if company else ((companies.market(i) or "", i.symbol),), profile)
    for f in watch.build(session, user, held):
        out.setdefault(f.profile.key, Target(f.name, tuple(f.listings), f.profile))
    return sorted(
        (t for t in out.values() if t.profile.visible and key in ("", t.key)),
        key=lambda t: t.name.lower(),
    )


def save(
    session: Session, user_id: int, company_key: str, project: companies.Project,
    at: coordinates.Point | None, origin: str, source: str = "", quote: str = "",
) -> None:
    row = session.scalar(select(ProjectPlace).where(
        ProjectPlace.user_id == user_id, ProjectPlace.company_key == company_key,
        ProjectPlace.project_key == project.key,
    ))
    if row is None:
        row = ProjectPlace(user_id=user_id, company_key=company_key, project_key=project.key)
        session.add(row)
    row.latitude, row.longitude = at or (None, None)
    row.country, row.origin, row.updated_on = project.country, origin, date.today()
    row.source, row.quote = source[:500], quote[:600]


def forget(session: Session, user: User, company_key: str, project_key: str) -> None:
    for row in session.scalars(select(ProjectPlace).where(
        ProjectPlace.user_id == user.id, ProjectPlace.company_key == company_key,
        ProjectPlace.project_key == project_key,
    )):
        session.delete(row)


# --- La búsqueda con IA ------------------------------------------------------------------------


def sites_of(session: Session, user: User, target: Target) -> list[str]:
    """Su web oficial, del catálogo, de la lista de webs o de su último análisis."""
    if target.profile.company and target.profile.company.sites:
        return target.profile.company.sites
    found = [companies.web(m, s, target.name) for m, s in target.listings]
    return [x for x in dict.fromkeys(found) if x] or studies.last_sites(
        studies.history(session, user, {target.key}, target.name))


def requests(chosen: Chosen) -> int:
    return sum(-(-len(wants) // MOST) for _, wants in chosen)


def expected(settings: ai.Settings, count: int) -> Decimal:
    """Coste aproximado: por petición, unos 150.000 tokens leídos y las búsquedas."""
    s = ai.searcher(settings)
    if s is None:
        return Decimal(0)
    one = (150_000 * s.price_in + 8_000 * s.price_out) / ai.MILLION + SEARCHES * ai.SEARCH_PRICE
    return one * count


def _flat(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().casefold()


def found_in(
    reply: ai.Browsed, wanted: list[companies.Project], sites: list[str]
) -> dict[str, tuple[coordinates.Point, str, str]]:
    """Punto, dirección y texto literal de cada proyecto, solo si se puede comprobar."""
    out: dict[str, tuple[coordinates.Point, str, str]] = {}
    for number, literal, url in re.findall(
        r"^\W*UBICACION\s*\|\s*(\d{1,2})\s*\|\s*(.+?)\s*\|\s*<?(https://\S+?)>?\s*$",
        reply.text, re.M,
    ):
        if not 1 <= int(number) <= len(wanted):
            continue
        project = wanted[int(number) - 1]
        if project.key in out or not findings.ours(reply, url, sites):
            continue
        opened = reply.opened[url]
        wording = _flat(literal)
        quote = next((q.text for q in reply.quotes if wording in _flat(q.text)), "")
        # De una web se tiene todo el texto. De un PDF, solo lo que la API cita de él.
        if opened and not (wording in _flat(opened) and companies.names(project, opened)):
            continue
        if not opened and not quote:
            continue
        try:
            point = coordinates.read(literal, project.country)
        except coordinates.PlaceError:
            continue
        out[project.key] = (point, url, quote or literal)
    return out


def _one(
    session: Session, user: User, target: Target, wants: list[Want],
    settings: ai.Settings, sites: list[str],
) -> tuple[int, int, Decimal]:
    """Una petición. Devuelve cuántas ubicaciones y datos encontró y lo que ha costado."""
    try:
        prompt = gather.projects(target.name, [(w.project, w.what) for w in wants], sites)
        reply = ai.browse(settings, gather.RULES, prompt, sites, SEARCHES, PAGES, gather.FILES)
    except ai.AIError as exc:
        if exc.uncertain:
            guess = Decimal(150_000) * settings.price_in / ai.MILLION
            usage.lost(session, user.id, usage.PLACE, settings, guess)
            session.commit()
        raise
    usage.note(session, user.id, usage.PLACE, settings, reply)
    projects = [w.project for w in wants]
    spots, facts = found_in(reply, projects, sites), findings.read(reply, projects, sites)
    # Mientras buscaba, la persona ha podido escribir alguna: esa manda.
    typed = set(session.scalars(select(ProjectPlace.project_key).where(
        ProjectPlace.user_id == user.id, ProjectPlace.company_key == target.key,
        ProjectPlace.origin == companies.HAND)))
    placed = noted = 0
    for w in wants:
        p = w.project
        if findings.PLACE in w.what and p.key not in typed:
            point, url, quote = spots.get(p.key, (None, "", ""))
            save(session, user.id, target.key, p, point, companies.AI, url, quote)
            placed += point is not None
        if set(w.what) - {findings.PLACE}:
            got = {k: f for k, f in facts.get(p.key, {}).items() if findings.GROUPS[k] in w.what}
            findings.save(session, user.id, target.key, p, got)
            noted += len(got)
    session.commit()
    return placed, noted, reply.cost


def run(session: Session, user: User, chosen: Chosen, settings: ai.Settings) -> None:
    """Varias peticiones, sin pasar del gasto máximo, y al final deja escrito qué pasó."""
    s = ai.searcher(settings)
    if s is None:
        return
    worst = (ai.CONTEXT * s.price_in * ai.CACHE_WRITE + ai.SEARCH_OUTPUT * s.price_out) / ai.MILLION
    spent, found, facts, asked, left, error = Decimal(0), 0, 0, 0, 0, ""
    for target, wants in chosen:
        sites = sites_of(session, user, target)
        for n in range(0, len(wants), MOST):
            some = wants[n:n + MOST]
            if sites and not error and spent + worst > settings.limit:
                error = "Se paró para no pasar del gasto máximo que fijaste en Ajustes."
            if error or not sites:
                left += len(some)
                continue
            try:
                placed, noted, cost = _one(
                    session, user, target, some, s, [*sites, gather.SEC])
            except ai.AIError as exc:
                error, left = str(exc), left + len(some)
                continue
            spent, asked = spent + cost, asked + len(some)
            found, facts = found + placed, facts + noted
    session.add(ImportRun(user_id=user.id, source=SOURCE, ok=not error, summary={
        "found": found, "facts": facts, "asked": asked, "left": left, "error": error}))
    session.commit()


def start(user: User, chosen: Chosen, settings: ai.Settings) -> threading.Thread | None:
    """Busca en segundo plano. None si ya hay otra búsqueda en marcha."""
    lock = refresh.acquire(LOCK)
    if lock is None:
        return None
    user_id = user.id

    def work() -> None:
        try:
            with Session(engine()) as own:
                run(own, own.get_one(User, user_id), chosen, settings)
        except Exception as exc:
            log.error("Búsqueda de datos de proyectos interrumpida: %s", describe(exc)
                      if isinstance(exc, SQLAlchemyError) else type(exc).__name__)
        finally:
            refresh.release(lock, LOCK)

    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    return thread


def last(session: Session, user: User) -> ImportRun | None:
    return session.scalar(
        select(ImportRun).where(ImportRun.user_id == user.id, ImportRun.source == SOURCE)
        .order_by(ImportRun.id.desc()).limit(1)
    )
