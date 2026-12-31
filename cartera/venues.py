"""Reloj de las bolsas que marcan el precio de los metales. No se conecta a ningún sitio.

Horarios y festivos van escritos aquí, con la hora local de cada bolsa. Fuentes y dudas, en
docs/mercado.md. `KNOWN` dice hasta qué día se han revisado los festivos: después se avisa.
"""

from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

KNOWN = date(2027, 12, 31)
AHEAD = 14  # días: el Año Nuevo chino cierra diez seguidos
DAY = timedelta(days=1)

LONDON, NEW_YORK, SHANGHAI, SINGAPORE = (
    ZoneInfo(x) for x in ("Europe/London", "America/New_York", "Asia/Shanghai", "Asia/Singapore")
)


def _days(year: int, *days: tuple[int, int]) -> frozenset[date]:
    return frozenset(date(year, month, day) for month, day in days)


BRITISH = _days(2027, (1, 1), (3, 26), (3, 29), (5, 3), (5, 31), (8, 30), (12, 27), (12, 28))
CHINESE = _days(
    2027, (1, 1), (2, 5), (2, 8), (2, 9), (2, 10), (2, 11), (2, 12), (4, 5), (5, 3), (5, 4),
    (5, 5), (6, 9), (9, 15), (10, 1), (10, 4), (10, 5), (10, 6), (10, 7),
)
AMERICAN = _days(2027, (1, 1), (3, 26), (12, 24))
HALF = time(14, 30)
SHORT = {date(2027, m, d): HALF for m, d in ((1, 18), (2, 15), (5, 31), (7, 5), (9, 6), (11, 25))}
SHORT |= {date(2027, 6, 18): time(13), date(2027, 11, 26): time(14, 45)}
# Días en que la bolsa anuncia un horario especial que no se ha podido confirmar.
EVES = frozenset(date(y, 12, d) for y in (2026, 2027) for d in (24, 31))
# Calendario de ICE: en Nochevieja y, algún año, en Nochebuena no hay subastas después de mediodía.
NO_AUCTION = BRITISH | {date(2027, 12, 24)}
MORNING_ONLY = frozenset({date(2026, 12, 24), date(2026, 12, 31), date(2027, 12, 31)})

Minutes = tuple[int, int]


def _at(hours: int, minutes: int = 0) -> int:
    return hours * 60 + minutes


CHINESE_DAY: tuple[Minutes, ...] = (
    (_at(9), _at(10, 15)), (_at(10, 30), _at(11, 30)), (_at(13, 30), _at(15)),
)


@dataclass(frozen=True)
class Venue:
    key: str
    name: str
    metals: str
    zone: ZoneInfo
    # Minutos desde las 0:00 de la sesión: negativos, la víspera; más de 1.440, el día después.
    sessions: tuple[Minutes, ...]
    closed: frozenset[date]
    night: Minutes | None = None  # sesión de noche; en China no la hay antes de un festivo
    short: dict[date, time] = field(default_factory=dict)  # cierres adelantados
    doubt: frozenset[date] = frozenset()


VENUES = (
    Venue("lme", "Bolsa de Metales de Londres (LME)",
          "Cobre, aluminio, zinc, níquel, plomo, estaño y cobalto",
          LONDON, ((_at(1), _at(19)),), BRITISH, doubt=EVES),
    Venue("comex", "Nueva York (COMEX y NYMEX)", "Oro, plata, cobre, platino y paladio",
          NEW_YORK, ((-_at(6), _at(17)),), AMERICAN, short=SHORT),
    Venue("shfe", "Shanghái (SHFE), metales industriales",
          "Cobre, aluminio, zinc, níquel, plomo y estaño",
          SHANGHAI, CHINESE_DAY, CHINESE, (_at(21), _at(25))),
    Venue("shfe_oro", "Shanghái (SHFE), oro y plata", "Oro y plata",
          SHANGHAI, CHINESE_DAY, CHINESE, (_at(21), _at(26, 30))),
    Venue("dce", "Dalian (DCE)", "Mineral de hierro y carbón metalúrgico",
          SHANGHAI, CHINESE_DAY, CHINESE, (_at(21), _at(23))),
    Venue("gfex", "Cantón (GFEX)", "Litio, silicio, platino y paladio",
          SHANGHAI, CHINESE_DAY, CHINESE),
    Venue("sgx", "Singapur (SGX)", "Mineral de hierro",
          SINGAPORE, ((_at(7, 25), _at(20)), (_at(20, 15), _at(29, 15))),
          _days(2027, (1, 1)), doubt=EVES),
)


@dataclass(frozen=True)
class Auction:
    """Subasta que fija el precio de referencia de Londres."""

    metals: str
    times: tuple[int, ...]


AUCTIONS = (
    Auction("Oro", (_at(10, 30), _at(15))),
    Auction("Plata", (_at(12),)),
    Auction("Platino y paladio", (_at(9, 45), _at(14))),
)

Span = tuple[datetime, datetime]


def _moment(day: date, minutes: int, zone: ZoneInfo) -> datetime:
    """La hora de reloj de ese día, en UTC. Sumar en hora local respeta el cambio de hora."""
    local = datetime.combine(day, time()) + timedelta(minutes=minutes)
    return local.replace(tzinfo=zone).astimezone(UTC)


def _works(venue: Venue, day: date) -> bool:
    return day.weekday() < 5 and day not in venue.closed


def _before_holiday(venue: Venue, day: date) -> bool:
    following = day + DAY
    while not _works(venue, following):
        if following in venue.closed:
            return True
        following += DAY
    return False


def spans(venue: Venue, since: datetime, until: datetime) -> list[Span]:
    """Los ratos abiertos entre dos momentos, enteros aunque empiecen antes o acaben después."""
    out: list[Span] = []
    day, last = since.astimezone(venue.zone).date() - 2 * DAY, until.astimezone(venue.zone).date()
    while day <= last + DAY:
        if _works(venue, day):
            limit = venue.short.get(day)
            for start, end in venue.sessions:
                if limit:
                    end = min(end, limit.hour * 60 + limit.minute)
                if start < end:
                    out.append((_moment(day, start, venue.zone), _moment(day, end, venue.zone)))
            if venue.night and not _before_holiday(venue, day):
                start, end = venue.night
                out.append((_moment(day, start, venue.zone), _moment(day, end, venue.zone)))
        day += DAY
    return sorted(x for x in out if x[1] > since and x[0] < until)


@dataclass(frozen=True)
class Status:
    venue: Venue
    open: bool
    until: datetime | None  # cuándo cambia
    spans: list[Span]
    doubt: bool


def status(venue: Venue, now: datetime, since: datetime | None = None) -> Status:
    """Cómo está ahora. `since` amplía lo que se enseña hacia atrás, para dibujar el día entero."""
    found = spans(venue, min(since or now, now), now + AHEAD * DAY)
    current = next((x for x in found if x[0] <= now < x[1]), None)
    until = current[1] if current else next((x[0] for x in found if x[0] > now), None)
    return Status(
        venue, current is not None, until, found, now.astimezone(venue.zone).date() in venue.doubt,
    )


@dataclass(frozen=True)
class Next:
    metals: str
    at: datetime


def auctions(now: datetime) -> list[Next]:
    out = []
    for auction in AUCTIONS:
        day = now.astimezone(LONDON).date()
        while True:
            pending = [
                at for m in auction.times
                if day.weekday() < 5 and day not in NO_AUCTION
                and (m <= _at(12) or day not in MORNING_ONLY)
                and (at := _moment(day, m, LONDON)) > now
            ]
            if pending:
                out.append(Next(auction.metals, pending[0]))
                break
            day += DAY
    return out


@dataclass(frozen=True)
class Clock:
    venues: list[Status]
    auctions: list[Next]
    outdated: bool  # los festivos de ese año no se han revisado
    doubt: bool
    data: dict  # para `reloj.js`: milisegundos

    @property
    def open(self) -> int:
        return sum(x.open for x in self.venues)


def clock(now: datetime, zone: ZoneInfo) -> Clock:
    today = now.astimezone(zone).date()
    start, end = (_moment(d, 0, zone) for d in (today, today + DAY))
    found = [status(v, now, start) for v in VENUES]

    def ms(at: datetime) -> int:
        return int(at.timestamp() * 1000)

    return Clock(
        found, auctions(now), today > KNOWN, any(x.doubt for x in found),
        {
            "ahora": ms(now), "dia": [ms(start), ms(end)],
            "bolsas": {x.venue.key: [[ms(a), ms(b)] for a, b in x.spans] for x in found},
        },
    )
