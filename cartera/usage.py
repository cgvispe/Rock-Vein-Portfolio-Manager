"""Consumo de la IA, petición a petición. Es lo que anota la aplicación, no la factura.

No guarda qué compañía era: eso se lee del análisis, y se pierde si se borra.
"""

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import ai
from .models import AiCall, Analysis

OLD = "anterior"  # lo gastado antes de anotar cada paso
FRONT, TRANSLATION, NOTE, SEARCH, READING = "portada", "traduccion", "nota", "busqueda", "lectura"
HELP = "ayuda"
PLACE = "ubicacion"
RECENT = 15


def note(
    session: Session, user_id: int, step: str, settings: ai.Settings, reply: Any,
    analysis_id: int | None = None,
) -> None:
    """Apunta una respuesta (`ai.Reply` o `ai.Browsed`). La guarda quien llama."""
    session.add(AiCall(
        user_id=user_id, analysis_id=analysis_id, step=step, provider=settings.name,
        model=settings.model, tokens_in=reply.tokens_in, tokens_out=reply.tokens_out,
        cache_write=reply.cache_write, cache_read=reply.cache_read,
        searches=getattr(reply, "searches", 0), cost=reply.cost,
    ))


def lost(
    session: Session, user_id: int, step: str, settings: ai.Settings, cost: Decimal,
    analysis_id: int | None = None,
) -> None:
    """Apunta una petición que se cortó: puede haberse cobrado y no se sabe cuánto."""
    session.add(AiCall(
        user_id=user_id, analysis_id=analysis_id, step=step, provider=settings.name,
        model=settings.model, cost=cost, uncertain=True,
    ))


@dataclass
class Total:
    step: str = ""
    model: str = ""
    calls: int = 0
    tokens_in: int = 0
    cache_read: int = 0
    tokens_out: int = 0
    searches: int = 0
    lost: int = 0
    cost: Decimal = field(default_factory=lambda: Decimal(0))

    def add(self, c: AiCall) -> None:
        self.calls += 1
        self.tokens_in += c.tokens_in
        self.cache_read += c.cache_read
        self.tokens_out += c.tokens_out
        self.searches += c.searches
        self.lost += c.uncertain
        self.cost += c.cost


def _by_step(calls: Iterable[AiCall]) -> list[Total]:
    """Los pasos, del que más cuesta al que menos."""
    out: dict[tuple[str, str], Total] = {}
    for c in calls:
        out.setdefault((c.step, c.model), Total(c.step, c.model)).add(c)
    return sorted(out.values(), key=lambda t: (-t.cost, -t.tokens_in, t.step))


def overview(session: Session, user_id: int, since: datetime | None) -> dict[str, Any]:
    query = select(AiCall).where(AiCall.user_id == user_id).order_by(AiCall.id.desc())
    if since:
        query = query.where(AiCall.created_at >= since)
    calls = list(session.scalars(query))
    total = Total()
    grouped: dict[int, list[AiCall]] = {}
    for c in calls:
        total.add(c)
        if c.analysis_id:
            grouped.setdefault(c.analysis_id, []).append(c)
    recent = list(grouped)[:RECENT]
    names = {a.id: a for a in session.scalars(
        select(Analysis).where(Analysis.user_id == user_id, Analysis.id.in_(recent))
    )}
    studies = []
    for key in recent:
        if key in names:
            one = Total()
            for c in grouped[key]:
                one.add(c)
            studies.append({
                "analysis": names[key], "total": one, "steps": _by_step(grouped[key]),
            })
    return {"total": total, "steps": _by_step(calls), "studies": studies,
            "more": len(grouped) > RECENT, "old": any(c.step == OLD for c in calls)}
