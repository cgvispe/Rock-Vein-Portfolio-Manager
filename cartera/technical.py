"""Análisis técnico de cualquier serie de precios: medias, tendencia, impulso y extremos.

Solo describe lo que ya ha pasado. Una media «de 200 sesiones» exige 200 sesiones seguidas: si
faltan precios por medio no se calcula, porque la cifra parecería buena sin serlo.
"""

from bisect import bisect_right
from dataclasses import dataclass, field
from datetime import date, timedelta

Points = list[tuple[date, float]]

UP, DOWN, FLAT = "up", "down", "flat"
# Días naturales y meses de cada plazo.
CHANGES = {
    "1M": ("1 mes", 30, 1), "3M": ("3 meses", 91, 3), "6M": ("6 meses", 182, 6),
    "1A": ("1 año", 365, 12),
}
# Un precio más viejo que esto no representa el de la fecha buscada.
SLACK = 10
RSI_SESSIONS = 14
# El RSI arrastra el pasado: con menos sesiones el resultado depende de dónde se empiece.
RSI_WARMUP = 60


@dataclass(frozen=True)
class Frequency:
    """Cada cuánto llega un dato y qué medias tienen sentido con él."""

    short: int
    long: int
    unit: str
    max_gap: int  # días entre dos datos seguidos; más es que falta alguno
    per_point: float  # días naturales que ocupa cada dato
    year: int  # datos que tiene un año completo


# Seis días cubren Semana Santa y Navidad, y dejan fuera a los precios semanales.
DAILY = Frequency(50, 200, "sesiones", 6, 1.45, 240)
# Con datos mensuales, diez meses equivalen a unas 200 sesiones.
MONTHLY = Frequency(3, 10, "meses", 31, 30.5, 12)


def versus(value: float, base: float, points: bool = False) -> float | None:
    """Variación desde `base`: en tanto por uno o, para los tipos de interés, en puntos."""
    if points:
        return value - base
    return value / base - 1 if base else None


@dataclass
class Reading:
    frequency: Frequency
    count: int  # datos seguidos disponibles hasta el último
    day: date
    last: float
    points: bool = False  # un tipo de interés se compara en puntos, no en porcentaje
    short: float | None = None
    long: float | None = None
    trend: str | None = None
    cross: tuple[date, bool] | None = None  # cuándo cruzó la media corta a la larga, y si subía
    changes: dict[str, float] = field(default_factory=dict)
    rsi: float | None = None
    high: float | None = None
    low: float | None = None

    @property
    def gap(self) -> float | None:
        """Distancia del precio a su media larga."""
        return None if self.long is None else versus(self.last, self.long, self.points)

    @property
    def from_high(self) -> float | None:
        return None if self.high is None else versus(self.last, self.high, self.points)

    @property
    def place(self) -> float | None:
        """Dónde está entre el mínimo (0) y el máximo (1) del último año."""
        if self.high is None or self.low is None or self.high == self.low:
            return None
        return (self.last - self.low) / (self.high - self.low)


def _starts(points: Points, freq: Frequency) -> list[int]:
    """Para cada dato, dónde empieza la racha sin huecos a la que pertenece."""
    out: list[int] = []
    for i, (day, _) in enumerate(points):
        joined = i > 0 and (day - points[i - 1][0]).days <= freq.max_gap
        out.append(out[-1] if joined else i)
    return out


def _full(points: Points, starts: list[int], first: int, last: int, freq: Frequency) -> bool:
    """Si entre dos datos están todas las sesiones."""
    if first < starts[last]:
        return False
    return (points[last][0] - points[first][0]).days <= (last - first + 1) * freq.per_point + 8


def averages(points: Points, size: int, freq: Frequency = DAILY) -> list[float | None]:
    """Media móvil de cada día, o None donde no hay sesiones suficientes."""
    starts, out, total = _starts(points, freq), [], 0.0
    for i, (_, value) in enumerate(points):
        total += value
        if i >= size:
            total -= points[i - size][1]
        first = i - size + 1
        out.append(total / size if first >= 0 and _full(points, starts, first, i, freq) else None)
    return out


def rsi(values: list[float]) -> float | None:
    """Índice de fuerza relativa de Wilder, con 14 sesiones."""
    n = RSI_SESSIONS
    if len(values) < RSI_WARMUP:
        return None
    moves = [b - a for a, b in zip(values, values[1:], strict=False)]
    gain = sum(max(m, 0) for m in moves[:n]) / n
    loss = sum(max(-m, 0) for m in moves[:n]) / n
    for m in moves[n:]:
        gain = (gain * (n - 1) + max(m, 0)) / n
        loss = (loss * (n - 1) + max(-m, 0)) / n
    return 100 * gain / (gain + loss) if gain + loss else None


def _before(points: Points, days: int, months: int, freq: Frequency) -> float | None:
    """El dato de hace ese tiempo, o None si no lo hay."""
    day = points[-1][0]
    if freq is MONTHLY:
        year, month = divmod(day.year * 12 + day.month - 1 - months, 12)
        wanted = (year, month + 1)
        return next((v for d, v in reversed(points) if (d.year, d.month) == wanted), None)
    target = day - timedelta(days=days)
    i = bisect_right(points, target, key=lambda p: p[0])
    if not i or (target - points[i - 1][0]).days > SLACK:
        return None
    return points[i - 1][1]


def _cross(points: Points, short: list[float | None], long: list[float | None]
           ) -> tuple[date, bool] | None:
    now: bool | None = None
    for i in range(len(points) - 1, -1, -1):
        a, b = short[i], long[i]
        if a is None or b is None:
            return None
        if now is None:
            now = a > b
        elif (a > b) != now:
            return points[i + 1][0], now
    return None


def read(
    points: Points, freq: Frequency = DAILY, in_points: bool = False
) -> Reading | None:
    """Lectura del último dato. Las cifras sin datos suficientes quedan en None."""
    if not points:
        return None
    starts, end = _starts(points, freq), len(points) - 1
    day, last = points[-1]
    out = Reading(freq, end - starts[-1] + 1, day, last, in_points)
    short, long = averages(points, freq.short, freq), averages(points, freq.long, freq)
    out.short, out.long = short[-1], long[-1]
    if out.short is not None and out.long is not None:
        above = (last > out.long, out.short > out.long)
        out.trend = UP if all(above) else FLAT if any(above) else DOWN
        out.cross = _cross(points, short, long)
    for key, (_, days, months) in CHANGES.items():
        before = _before(points, days, months, freq)
        change = None if before is None else versus(last, before, in_points)
        if change is not None:
            out.changes[key] = change
    if freq is DAILY:
        size = min(out.count, 250)
        if _full(points, starts, end - size + 1, end, freq):
            out.rsi = rsi([v for _, v in points[-size:]])
    first = bisect_right(points, day - timedelta(days=366), key=lambda p: p[0])
    if end - first + 1 >= freq.year and first >= starts[-1]:
        year = [v for _, v in points[first:]]
        out.high, out.low = max(year), min(year)
    return out


def chart(points: Points, freq: Frequency = DAILY, since: date = date.min) -> list[list]:
    """Lo que dibuja la gráfica: día, valor, media corta y media larga."""
    means = [averages(points, n, freq) for n in (freq.short, freq.long)]
    first = bisect_right(points, since, key=lambda p: p[0])
    return [
        [day.isoformat(), *(None if v is None else float(f"{v:.6g}") for v in (value, a, b))]
        for (day, value), a, b in list(zip(points, *means, strict=True))[first:]
    ]
