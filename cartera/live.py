"""Lo que enseña «Mercado» en directo. Solo lee lo guardado: descargar es cosa de `prices`."""

from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import companies, funds, prices
from .models import CompanyPrice, PriceRun

MOVERS = 8
LATELY = timedelta(minutes=10)


@dataclass
class Mover:
    company: companies.Company
    price: CompanyPrice


@dataclass
class Board:
    newest: datetime | None  # la última operación que se conoce
    lively: bool  # si hay operaciones de hace un momento
    lag: int | None  # minutos con que llega el dato más rápido, con la bolsa abierta
    last: PriceRun | None
    running: bool
    groups: dict[str, list[tuple[funds.Fund, CompanyPrice]]]  # los fondos con precio
    up: list[Mover]
    down: list[Mover]
    quoted: int  # compañías con variación del último día de bolsa


def _lag(rows: list[CompanyPrice], now: datetime) -> int | None:
    """Los fondos grandes cambian de manos cada segundo: su dato más reciente mide el retraso."""
    gaps = [
        r.asked_at - r.at for r in rows if r.at and r.asked_at and now - r.asked_at < LATELY
    ]
    return max(0, round(min(gaps).total_seconds() / 60)) if gaps else None


def board(session: Session, now: datetime) -> Board:
    rows = list(session.scalars(select(CompanyPrice).where(CompanyPrice.at.is_not(None))))
    newest = max((r.at for r in rows if r.at), default=None)
    lively = newest is not None and now - newest < prices.LIVELY
    by_key = {r.company_key: r for r in rows}
    groups: dict[str, list[tuple[funds.Fund, CompanyPrice]]] = {}
    for fund in funds.FUNDS.values():
        if fund.key in by_key:
            groups.setdefault(fund.group, []).append((fund, by_key[fund.key]))
    catalog = companies.catalog()
    # Con el día de la bolsa más reciente, para no mezclar lo de hoy con lo de ayer.
    day = max((r.day for r in rows), default=None)
    moved = sorted(
        (Mover(catalog[r.company_key], r) for r in rows
         if r.company_key in catalog and r.day == day and r.change is not None),
        key=lambda m: m.price.change or 0,
    )
    status = prices.status(session)
    return Board(
        newest, lively, _lag(rows, now) if lively else None, status["last"], status["running"],
        groups,
        [m for m in reversed(moved) if (m.price.change or 0) > 0][:MOVERS],
        [m for m in moved if (m.price.change or 0) < 0][:MOVERS], len(moved),
    )
