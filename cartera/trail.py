"""El recorrido de cada precio en los últimos días, para dibujarlo.

Un punto por minuto, con el último precio real de ese minuto. Un minuto sin operaciones no tiene
punto: aquí no se rellena ni se estima nada.
"""

from collections.abc import Iterable, Sequence
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from .models import PricePoint

KEEP = timedelta(days=5)  # la última sesión tras un fin de semana largo

Point = tuple[datetime, Decimal]


def note(session: Session, key: str, price: Decimal, at: datetime) -> None:
    """Anota un precio en su minuto. Quien llama confirma los cambios."""
    if datetime.now(UTC) - at > KEEP:
        return
    row = insert(PricePoint).values(key=key, minute=at.replace(second=0, microsecond=0),
                                    price=price)
    session.execute(row.on_conflict_do_update(
        index_elements=["key", "minute"], set_={"price": row.excluded.price}
    ))


def tidy(session: Session) -> None:
    session.execute(delete(PricePoint).where(PricePoint.minute < datetime.now(UTC) - KEEP))


def read(
    session: Session, keys: Iterable[str], start: datetime, end: datetime
) -> dict[str, list[Point]]:
    out: dict[str, list[Point]] = {}
    for p in session.scalars(select(PricePoint).where(
        PricePoint.key.in_(list(keys)), PricePoint.minute >= start, PricePoint.minute <= end
    ).order_by(PricePoint.minute)):
        out.setdefault(p.key, []).append((p.minute, p.price))
    return out


def thin(points: Sequence[Point], start: datetime, end: datetime, slots: int) -> list[Point]:
    """El último punto de cada tramo: bastante para una línea pequeña."""
    width = (end - start) / slots
    return list({int((p[0] - start) / width): p for p in points}.values())
