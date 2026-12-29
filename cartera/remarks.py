"""Lo que la persona escribe en un análisis: su conclusión y una nota por capítulo.

Nada de esto llega a la IA: ni a los agentes, ni a la portada, ni a la traducción, ni al asistente.
"""

from collections.abc import Mapping
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import i18n, manual
from .models import Analysis, StudyNote, User

# Los capítulos de la pantalla, en orden.
PARTS = {
    "resumen": "Resumen", "valoracion": "Valoración", "compania": "La compañía",
    "geologia": "Geología", "finanzas": "Finanzas y riesgos", "comprobaciones": "Comprobaciones",
}
CONCLUSION = "conclusion"
STANCES = {"interesa": "Me interesa", "espera": "En espera", "descartada": "Descartada"}
LONGEST = 5000
# Dónde se puede escribir. En el resumen, la nota es la conclusión.
WRITABLE = (CONCLUSION, *(x for x in PARTS if x != "resumen"))


def home(part: str) -> str:
    """El capítulo en el que se enseña una nota."""
    return "resumen" if part == CONCLUSION else part


class Own(dict[str, StudyNote]):
    """Las notas de una persona en un análisis, por el sitio donde las escribió."""

    def __missing__(self, part: str) -> None:
        return None

    @property
    def written(self) -> bool:
        return bool(self)

    def lines(self, currency: str) -> list[tuple[str, list[tuple[str, str]]]]:
        """Todas, en el orden de los capítulos: título, y de cada texto su nombre y lo escrito."""
        out = []
        if end := self[CONCLUSION]:
            rows = [
                ("Tu postura", i18n.tr(STANCES.get(end.stance, ""))),
                ("Tu valor por acción", f"{_figure(end.value)} {currency}"
                 if end.value is not None else ""),
                ("", end.body), ("Qué me haría cambiar de opinión", end.change),
            ]
            out.append(("Tu conclusión", [x for x in rows if x[1]]))
        return out + [(PARTS[k], [("", n.body)]) for k in PARTS if (n := self[k])]


def _figure(value: Decimal) -> str:
    text = f"{value.normalize():f}"
    return text.replace(".", ",") if i18n.language() == "es" else text


def of(session: Session, user: User, a: Analysis) -> dict[str, StudyNote]:
    """Sus notas de un análisis, por capítulo."""
    return {n.part: n for n in session.scalars(select(StudyNote).where(
        StudyNote.analysis_id == a.id, StudyNote.user_id == user.id,
    ))}


def _text(raw: Any) -> str:
    """Lo escrito, con los saltos de línea de un solo carácter, que es como se cuentan."""
    return str(raw or "").replace("\x00", "").replace("\r\n", "\n").strip()


def write(session: Session, user: User, a: Analysis, part: str, form: Mapping[str, Any]) -> bool:
    """Guarda una nota, o la borra si se deja vacía. Dice si queda algo escrito."""
    typed: dict[str, Any] = {"body": _text(form.get("texto"))}
    if part == CONCLUSION:
        stance, value = str(form.get("postura") or ""), _text(form.get("valor"))
        typed |= {
            "stance": stance if stance in STANCES else "", "change": _text(form.get("cambio")),
            "value": manual.number(value, "Tu valor por acción") if value else None,
        }
        if typed["value"] is not None and typed["value"] < 0:
            raise manual.ManualError("Tu valor por acción no puede ser negativo.")
    if any(len(x) > LONGEST for x in typed.values() if isinstance(x, str)):
        raise manual.ManualError("La nota es demasiado larga: el máximo son 5000 caracteres.")
    note = of(session, user, a).get(part)
    if all(x is None or x == "" for x in typed.values()):
        if note:
            session.delete(note)
        session.commit()
        return False
    if note is None:
        note = StudyNote(user_id=user.id, analysis_id=a.id, part=part)
        session.add(note)
    for key, x in typed.items():
        setattr(note, key, x)
    note.written_at = datetime.now(UTC)
    session.commit()
    return True


def carry(session: Session, before: Analysis, after: Analysis) -> None:
    """Copia las notas de su dueño al análisis que sale de otro, con la fecha en que se escribieron.

    No guarda: lo hace quien llama.
    """
    for n in session.scalars(select(StudyNote).where(
        StudyNote.analysis_id == before.id, StudyNote.user_id == before.user_id,
    )).all():
        session.add(StudyNote(
            user_id=n.user_id, analysis_id=after.id, part=n.part, body=n.body, stance=n.stance,
            value=n.value, change=n.change, written_at=n.written_at,
        ))
