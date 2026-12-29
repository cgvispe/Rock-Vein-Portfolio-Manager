"""Tipos de cambio de referencia del Banco Central Europeo."""

from bisect import bisect_right
from datetime import date, timedelta
from decimal import Decimal
from itertools import pairwise

import httpx
from defusedxml.ElementTree import fromstring
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from .models import Entry, FxRate

URL_90D = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-hist-90d.xml"
URL_ALL = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-hist.xml"
NS = "{http://www.ecb.int/vocabulary/2002-08-01/eurofxref}"
# El BCE no publica en fines de semana ni festivos; más allá de esto el tipo está caducado.
MAX_AGE = timedelta(days=7)


def parse_ecb(xml: bytes) -> list[dict]:
    rows = []
    for day in fromstring(xml).iter(f"{NS}Cube"):
        if not day.get("time"):
            continue
        for rate in day.findall(f"{NS}Cube"):
            rows.append(
                {
                    "currency": rate.attrib["currency"],
                    "rate_date": date.fromisoformat(day.attrib["time"]),
                    "per_eur": Decimal(rate.attrib["rate"]),
                }
            )
    if not rows:
        raise ValueError("El BCE no devolvió tipos de cambio")
    return rows


def store(session: Session, rows: list[dict]) -> None:
    # Por partes: PostgreSQL admite como mucho 65.535 parámetros por orden.
    for start in range(0, len(rows), 5000):
        session.execute(insert(FxRate).on_conflict_do_nothing(), rows[start : start + 5000])


def _download(url: str) -> list[dict]:
    response = httpx.get(url, timeout=60)
    response.raise_for_status()
    return parse_ecb(response.content)


def _missing_since(session: Session, recent: list[dict]) -> date | None:
    """Primer día desde el que faltan tipos para los apuntes guardados, o None si están todos."""
    published = {r["currency"] for r in recent} | set(session.scalars(select(FxRate.currency)))
    first = session.execute(
        select(Entry.currency, func.min(Entry.trade_date)).group_by(Entry.currency)
    ).all()
    start = min(r["rate_date"] for r in recent)
    needed = []
    for currency, day in first:
        if currency not in published:
            continue
        # El tipo de un festivo es el anterior; y no debe quedar un hueco hasta los recientes.
        for on in (day, start - timedelta(days=1)):
            if day < start and _per_eur(session, currency, on) is None:
                needed.append(day)
    return min(needed) - MAX_AGE if needed else None


def update(session: Session) -> int:
    recent = _download(URL_90D)
    since = _missing_since(session, recent)
    store(session, recent)
    if since is None:
        return len(recent)
    # Para calcular en euros hacen falta los tipos del día de cada operación antigua.
    older = [r for r in _download(URL_ALL) if r["rate_date"] >= since]
    store(session, older)
    return len(older)


def fill(session: Session, currencies: set[str], since: date) -> None:
    """Completa el histórico de esas divisas desde ese día. Si ya está, no descarga nada."""
    known: dict[str, list[date]] = {c: [] for c in currencies}
    for currency, day in session.execute(
        select(FxRate.currency, FxRate.rate_date)
        .where(FxRate.currency.in_(currencies), FxRate.rate_date >= since)
        .order_by(FxRate.rate_date)
    ):
        known[currency].append(day)
    if all(
        days and all(b - a <= MAX_AGE for a, b in pairwise([since, *days]))
        for days in known.values()
    ):
        return
    store(session, [
        r for r in _download(URL_ALL) if r["currency"] in currencies and r["rate_date"] >= since
    ])


def _per_eur(session: Session, currency: str, on: date) -> Decimal | None:
    if currency == "EUR":
        return Decimal(1)
    return session.scalar(
        select(FxRate.per_eur)
        .where(
            FxRate.currency == currency,
            FxRate.rate_date <= on,
            FxRate.rate_date >= on - MAX_AGE,
        )
        .order_by(FxRate.rate_date.desc())
        .limit(1)
    )


def rate(session: Session, source: str, target: str, on: date) -> Decimal | None:
    """Unidades de `target` por una de `source`, o None si no hay tipo reciente."""
    if source == target:
        return Decimal(1)
    src, dst = _per_eur(session, source, on), _per_eur(session, target, on)
    return dst / src if src and dst else None


class Rates:
    """Lo mismo que `rate`, para muchas fechas: lee cada divisa una sola vez."""

    def __init__(self, session: Session):
        self._session = session
        self._known: dict[str, tuple[list[date], list[Decimal]]] = {}

    def _per_eur(self, currency: str, on: date) -> Decimal | None:
        if currency == "EUR":
            return Decimal(1)
        if currency not in self._known:
            rows = self._session.execute(
                select(FxRate.rate_date, FxRate.per_eur)
                .where(FxRate.currency == currency).order_by(FxRate.rate_date)
            ).all()
            self._known[currency] = [r[0] for r in rows], [r[1] for r in rows]
        days, values = self._known[currency]
        i = bisect_right(days, on)
        return values[i - 1] if i and on - days[i - 1] <= MAX_AGE else None

    def __call__(self, source: str, target: str, on: date) -> Decimal | None:
        if source == target:
            return Decimal(1)
        src, dst = self._per_eur(source, on), self._per_eur(target, on)
        return dst / src if src and dst else None
