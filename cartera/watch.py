"""Seguimiento: compañías que el usuario vigila, las tenga o no en cartera.

Se reparten en carteras de seguimiento. Una compañía puede estar en varias, con una sola nota.

Todo sale del catálogo local y de lo que él escribe. Seguir una compañía no envía nada fuera.
"""

from collections.abc import Collection
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import companies, i18n
from .models import Instrument, User, Watch, Watchlist

MARKETS = {"CA": "Canadá", "US": "Estados Unidos", "AU": "Australia", "GB": "Reino Unido"}


@dataclass
class Followed:
    watch: Watch
    profile: companies.Profile
    instrument: Instrument | None  # el valor del usuario, si lo tiene o lo tuvo
    held: bool

    @property
    def name(self) -> str:
        return self.profile.company.name if self.profile.company else self.watch.name

    @property
    def listings(self) -> list[tuple[str, str]]:
        """Mercado y símbolo de cada cotización."""
        if self.profile.company:
            return list(self.profile.company.listings)
        return [(self.watch.market, self.watch.symbol)]

    @property
    def stages(self) -> list[str]:
        """Fases de sus proyectos, de la más avanzada a la menos."""
        found = {p.stage for p in self.profile.visible}
        order = [*reversed(companies.TRACK), *companies.STAGES]
        return sorted(found, key=order.index)

    @property
    def link(self) -> str:
        if self.instrument is not None:
            return f"/compania/{self.instrument.id}"
        return f"/seguimiento/{self.watch.id}"


def _is(watch: Watch, instrument: Instrument, key: str) -> bool:
    return watch.company_key in (
        key, companies.own_key(instrument),
        companies.free_key(companies.market(instrument) or "", instrument.symbol),
    )


def watches(session: Session, user: User) -> list[Watch]:
    return list(session.scalars(select(Watch).where(Watch.user_id == user.id)))


def lists(session: Session, user: User) -> list[Watchlist]:
    return list(session.scalars(
        select(Watchlist).where(Watchlist.user_id == user.id).order_by(Watchlist.id)
    ))


def main_list(session: Session, user: User) -> Watchlist:
    """La cartera de quien no ha elegido otra. Se crea al seguir la primera compañía."""
    found = next(iter(lists(session, user)), None)
    if found is None:
        found = Watchlist(user_id=user.id, name=i18n.tr("Principal"))
        session.add(found)
    return found


def taken(session: Session, user: User, name: str, apart: Watchlist | None = None) -> bool:
    return any(
        x.name.casefold() == name.casefold() for x in lists(session, user) if x is not apart
    )


def drop(session: Session, watch: Watch, out: Watchlist) -> bool:
    """La quita de una cartera. Cierto si no estaba en otra: entonces se deja de seguir."""
    if out in watch.lists:
        watch.lists.remove(out)
    if watch.lists:
        return False
    session.delete(watch)
    return True


def build(session: Session, user: User, held: Collection[int]) -> list[Followed]:
    """Las compañías en seguimiento. `held` son los valores que hoy están en cartera."""
    saved = watches(session, user)
    if not saved:
        return []
    edits = companies.edits(session, user)
    # Primero lo que está en cartera: una compañía puede cotizar en varios mercados.
    owned = sorted(
        session.scalars(select(Instrument).where(Instrument.user_id == user.id)),
        key=lambda i: (i.id not in held, i.id),
    )
    profiles = [(i, companies.profile(i, edits)) for i in owned]
    out = []
    for w in saved:
        found = next(((i, p) for i, p in profiles if _is(w, i, p.key)), None)
        if found:
            out.append(Followed(w, found[1], found[0], found[0].id in held))
        else:
            out.append(Followed(w, companies.known(w.company_key, edits), None, False))
    return sorted(out, key=lambda f: f.name.lower())


def find(
    session: Session, user: User, instrument: Instrument, profile: companies.Profile
) -> Watch | None:
    return next(
        (w for w in watches(session, user) if _is(w, instrument, profile.key)), None
    )


def search(text: str, edits: companies.Own) -> list[companies.Profile]:
    """Compañías del catálogo por nombre, símbolo, metal o país. Se busca en local."""
    wanted = companies.words(text)
    if not wanted:
        return []
    exact, rest = [], []
    for company in companies.catalog().values():
        profile = companies.known(company.key, edits)
        symbols = {symbol.lower() for _, symbol in company.listings}
        if text.strip().lower() in symbols:
            exact.append(profile)
            continue
        have = companies.words(" ".join([company.name, *profile.metals, *profile.countries]))
        if all(any(h.startswith(w) for h in have) for w in wanted):
            rest.append(profile)
    return exact + sorted(rest, key=lambda p: p.company.name.lower() if p.company else "")


def add(
    session: Session, user: User, key: str, name: str, symbol: str, market: str,
    into: Watchlist | None = None, known: Watch | None = None,
) -> bool:
    """Falso si ya la seguía, en esa cartera si se dice una. `known` es la que ya hubiera."""
    known = known or next((w for w in watches(session, user) if w.company_key == key), None)
    if known is not None:
        if into is None or into in known.lists:
            return False
        known.lists.append(into)
        return True
    session.add(Watch(
        user_id=user.id, company_key=key, name=name[:200], symbol=symbol[:40], market=market,
        lists=[into or main_list(session, user)],
    ))
    return True
