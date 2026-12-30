"""Los documentos que se leyeron para un análisis: su copia, para consultarlos después.

La copia es la que trae la respuesta del proveedor de IA al leer cada documento: guardarla no
abre ninguna conexión ni cuesta nada. No se envía a los agentes ni al asistente.
"""

import re
import uuid
from dataclasses import dataclass

from sqlalchemy import delete, exists, select
from sqlalchemy.orm import Session

from . import ai
from .models import Analysis, AnalysisSource, SourceCopy


@dataclass(frozen=True)
class Piece:
    text: str
    page: int | None  # solo en los PDF


def keep(session: Session, copy: ai.Copy | None) -> str | None:
    """Guarda la copia y devuelve su código. La confirma quien llama, junto con su documento."""
    if copy is None:
        return None
    kept = SourceCopy(id=uuid.uuid4().hex, kind=copy.kind, body=copy.body)
    session.add(kept)
    return kept.id


def again(source: AnalysisSource, carried: bool) -> AnalysisSource:
    """El mismo documento para otro análisis. La copia se comparte, no se duplica."""
    return AnalysisSource(
        title=source.title, url=source.url, dated=source.dated, body=source.body, carried=carried,
        copy_id=source.copy_id,
    )


def copy_of(session: Session, source: AnalysisSource) -> SourceCopy | None:
    return session.get(SourceCopy, source.copy_id) if source.copy_id else None


def kinds(session: Session, sources: list[AnalysisSource]) -> dict[str, str]:
    """Qué copias hay y de qué tipo, sin leerlas: pueden ocupar decenas de megas."""
    wanted = [s.copy_id for s in sources if s.copy_id]
    return {key: kind for key, kind in session.execute(
        select(SourceCopy.id, SourceCopy.kind).where(SourceCopy.id.in_(wanted))
    )} if wanted else {}


def pieces(source: AnalysisSource) -> list[Piece]:
    """El texto que recibieron los agentes, separado por páginas si es de un PDF."""
    out = []
    for text in re.split(r"\n\n(?=\[Página \d+\] )", source.body):
        found = re.match(r"\[Página (\d+)\] ", text)
        out.append(Piece(text[found.end():], int(found[1])) if found else Piece(text, None))
    return out


def remove(session: Session, analysis: Analysis) -> None:
    """Borra un análisis con sus documentos y las copias que no use ningún otro."""
    copies = list(session.scalars(
        select(AnalysisSource.copy_id).where(AnalysisSource.analysis_id == analysis.id)
    ))
    session.delete(analysis)  # sus documentos se borran con él
    session.flush()
    session.execute(delete(SourceCopy).where(
        SourceCopy.id.in_([x for x in copies if x]),
        ~exists().where(AnalysisSource.copy_id == SourceCopy.id),
    ))
    session.commit()
