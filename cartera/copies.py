"""Si las copias de seguridad están al día. Las hace `copias.sh`; aquí solo se leen sus nombres."""

import re
from dataclasses import dataclass
from datetime import date, timedelta

from . import config

DAILY = re.compile(r"diaria-(\d{4}-\d{2}-\d{2})\.dump")
LATE = timedelta(days=2)


@dataclass(frozen=True)
class Copies:
    last: date | None
    kept: int  # copias diarias guardadas
    late: bool


def status(today: date) -> Copies | None:
    """None si esta instalación no hace copias o no se puede ver la carpeta."""
    folder = config.copies_dir()
    if folder is None:
        return None
    try:
        names = [x.name for x in folder.iterdir()]
    except OSError:
        return None
    days = sorted(date.fromisoformat(m[1]) for x in names if (m := DAILY.fullmatch(x)))
    last = days[-1] if days else None
    return Copies(last, len(days), last is None or today - last > LATE)
