"""Lo que «Mercado» enseña de las bolsas de metales: cierres, inventarios y posiciones.

Solo lee lo guardado por `cochilco` y `cftc`: abrir la pantalla no descarga nada.
"""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import cftc, cochilco
from .models import MarketPoint

SHOWN = timedelta(days=92)  # lo que abarca cada trazo
# Más viejo que esto se avisa. Shanghái publica una vez por semana y cierra diez días en febrero.
STALE, STALE_WEEKLY = timedelta(days=7), timedelta(days=18)

PRICES = {
    "lme_cobre": "Cobre", "lme_aluminio": "Aluminio", "lme_zinc": "Zinc", "lme_niquel": "Níquel",
    "lme_plomo": "Plomo", "lme_estano": "Estaño", "litio": "Carbonato de litio",
}
STOCKS = {"stock_lme": "Londres (LME)", "stock_comex": "Nueva York (COMEX)",
          "stock_shfe": "Shanghái (SHFE)"}

Points = list[tuple[date, float]]


@dataclass(frozen=True)
class Row:
    key: str
    name: str
    unit: str
    decimals: int
    points: Points
    stale: bool

    @property
    def day(self) -> date:
        return self.points[-1][0]

    @property
    def value(self) -> float:
        return self.points[-1][1]

    @property
    def before(self) -> date | None:
        return self.points[-2][0] if len(self.points) > 1 else None

    @property
    def change(self) -> float | None:
        return self.value / self.points[-2][1] - 1 if len(self.points) > 1 else None

    @property
    def path(self) -> str:
        """Trazo en una caja de 100 × 30."""
        if len(self.points) < 2:
            return ""
        first, span = self.points[0][0], (self.day - self.points[0][0]).days
        low, high = min(v for _, v in self.points), max(v for _, v in self.points)
        return "M" + "L".join(
            f"{(d - first).days / span * 100:.1f} "
            f"{28 - (v - low) / (high - low) * 26 if high > low else 15:.1f}"
            for d, v in self.points
        )


@dataclass(frozen=True)
class Bet:
    """Contratos de los fondos: los que ganan si el metal sube, menos los que ganan si baja."""

    name: str
    day: date
    up: float
    down: float
    total: float
    change: float | None  # de la posición neta, desde el informe anterior
    place: float | None  # 0 si es la más bajista del año y 1 si es la más alcista
    stale: bool

    @property
    def net(self) -> float:
        return self.up - self.down

    @property
    def share(self) -> float:
        return self.net / self.total if self.total else 0.0


@dataclass(frozen=True)
class Board:
    prices: list[Row]
    stocks: list[Row]
    bets: list[Bet]

    @property
    def stock(self) -> float | None:
        return sum(x.value for x in self.stocks) if len(self.stocks) == len(STOCKS) else None


def _bet(name: str, metal: str, stored: dict[str, Points], today: date) -> Bet | None:
    up, down, total = (dict(stored[cftc.key(metal, x)]) for x in ("sube", "baja", "total"))
    days = sorted(up.keys() & down.keys() & total.keys())
    if not days:
        return None
    nets = [up[d] - down[d] for d in days]
    last, low, high = days[-1], min(nets), max(nets)
    # Con menos de medio año, «el más alto del año» no significaría nada.
    known = len(days) >= 26 and high > low
    return Bet(
        name, last, up[last], down[last], total[last],
        nets[-1] - nets[-2] if len(nets) > 1 else None,
        (nets[-1] - low) / (high - low) if known else None, today - last > STALE_WEEKLY,
    )


def board(session: Session, today: date) -> Board:
    bets = [cftc.key(m, x) for m, _ in cftc.METALS.values() for x in ("sube", "baja", "total")]
    stored: dict[str, Points] = defaultdict(list)
    for key, day, value in session.execute(
        select(MarketPoint.series, MarketPoint.day, MarketPoint.value)
        .where(
            MarketPoint.series.in_([*PRICES, *STOCKS, *bets]),
            MarketPoint.day >= today - cftc.YEAR, MarketPoint.day <= today,
        ).order_by(MarketPoint.day)
    ):
        stored[key].append((day, value))

    def rows(names: dict[str, str]) -> list[Row]:
        out = []
        for key, name in names.items():
            points = [x for x in stored[key] if x[0] >= today - SHOWN]
            if points:
                weekly = key in ("stock_shfe", cochilco.LITHIUM)
                old = today - points[-1][0] > (STALE_WEEKLY if weekly else STALE)
                per_kilo = key == cochilco.LITHIUM
                unit = "t" if key in STOCKS else "USD/kg" if per_kilo else "USD/t"
                out.append(Row(key, name, unit, 2 if per_kilo else 0, points, old))
        return out

    found = (_bet(name, metal, stored, today) for metal, name in cftc.METALS.values())
    return Board(rows(PRICES), rows(STOCKS), [x for x in found if x])
