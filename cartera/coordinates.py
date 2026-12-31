"""Lee coordenadas escritas de cualquier forma habitual y comprueba en qué país caen.

Entiende grados con decimales, grados, minutos y segundos, y UTM con su zona, que es como las dan
los informes técnicos. No completa nada: si faltan decimales, zona o hemisferio, las rechaza.
"""

import math
import re
from functools import lru_cache
from pathlib import Path

DRAWN = Path(__file__).parent / "static" / "mapa.svg"
MARGIN = 3.0  # unidades del mapa, unos 75 km: el dibujo está simplificado y le faltan islas
Point = tuple[float, float]


class PlaceError(ValueError):
    """Un motivo que se le puede enseñar a la persona."""


_WORDS = (
    (r"\b(?:NAD|WGS|GDA|PSAD|SAD|SIRGAS|ETRS|ED)[ -]*\d+\b", " "),
    (r"\bMGA[ -]*\d{2,4}\b", " UTM "),
    (r"[’‘´′`]", "'"), (r"[”“″]|''", '"'), (r"[º˚]", "°"), (r"[−–]", "-"),
    (r"\b(?:degrees?|deg|grados?)\b\.?", "°"), (r"\b(?:minutes?|minutos?|min)\b\.?", "'"),
    (r"\b(?:seconds?|segundos?|sec|seg)\b\.?", '"'),
    (r"\b(?:north(?:ing|ern)?|norte)\b", "N"), (r"\b(?:south(?:ern)?|sur)\b", "S"),
    (r"\b(?:east(?:ing|ern)?|este)\b", "E"), (r"\b(?:west(?:ern)?|oeste|O)\b", "W"),
    (r"\b(?:and|y|by|at|approximately|approx|aproximadamente|coordinates?|coordenadas)\b\.?", " "),
    (r"[()\[\]=:]", " "),
)
_ANGLE = (
    r"(-?)\s*(\d+(?:[.,]\d+)?)(?!\d)\s*(?:°\s*(?:(\d+(?:[.,]\d+)?)\s*'\s*(?:(\d+(?:[.,]\d+)?)\s*\"\s*)?)?)?"
)
_AFTER = re.compile(rf"{_ANGLE}([NSEW]?)[\s,;/]*{_ANGLE}([NSEW]?)", re.I)
_BEFORE = re.compile(rf"([NSEW])\s*{_ANGLE}[\s,;/]*([NSEW])\s*{_ANGLE}", re.I)
_ZONE = re.compile(r"\b(?:zone|zona|huso)\s*(\d{1,2})\s*-?\s*([A-Z])?\b", re.I)
_UTM = re.compile(r"(?:\bUTM\s*|^)(\d{1,2})\s*-?\s*([A-Z])?\b", re.I)
_METRES = re.compile(
    r"([NE])?\s*(\d{1,3}(?:[ ,]\d{3})+|\d{5,8})(?:\.\d+)?\s*m?\s*([NE](?![A-Z]))?", re.I)


def _angle(sign: str, degrees: str, minutes: str, seconds: str, side: str) -> float:
    d, m, s = (float((x or "0").replace(",", ".")) for x in (degrees, minutes, seconds))
    if m >= 60 or s >= 60:
        raise PlaceError("Los minutos y los segundos van de 0 a 59.")
    if not minutes and not re.search(r"[.,]\d\d", degrees):
        raise PlaceError("Faltan decimales: con tan pocos, el punto puede quedar a decenas de km.")
    value = d + m / 60 + s / 3600
    return -value if sign or side in ("S", "W") else value


def _geographic(text: str, longitude_first: bool) -> Point:
    if found := _BEFORE.fullmatch(text):
        g = found.groups()
        one, other, sides = g[1:5], g[6:10], (g[0].upper(), g[5].upper())
    elif found := _AFTER.fullmatch(text):
        g = found.groups()
        one, other, sides = g[:4], g[5:9], (g[4].upper(), g[9].upper())
    else:
        raise PlaceError("No se entienden las coordenadas. Escríbelas como «21.0460, -103.9360».")
    values = [
        _angle(sign, degrees, minutes, seconds, side)
        for (sign, degrees, minutes, seconds), side in ((one, sides[0]), (other, sides[1]))
    ]
    if any(sides) and not (set(sides[0]) <= set("NS") and set(sides[1]) <= set("EW")):
        if not (set(sides[0]) <= set("EW") and set(sides[1]) <= set("NS")):
            raise PlaceError("Falta la latitud o la longitud.")
        longitude_first = True
    elif any(sides):
        longitude_first = False
    lat, lon = reversed(values) if longitude_first else values
    if abs(lat) > 90 or abs(lon) > 180:
        raise PlaceError("La latitud va de -90 a 90 y la longitud, de -180 a 180.")
    return lat, lon


def from_utm(zone: int, east: float, north: float, south: bool) -> Point:
    """De UTM a latitud y longitud, con el elipsoide WGS84."""
    a, f, k = 6_378_137.0, 1 / 298.257223563, 0.9996
    e2 = f * (2 - f)
    ep = e2 / (1 - e2)
    m = (north - (10_000_000 if south else 0)) / k
    mu = m / (a * (1 - e2 / 4 - 3 * e2**2 / 64 - 5 * e2**3 / 256))
    e1 = (1 - math.sqrt(1 - e2)) / (1 + math.sqrt(1 - e2))
    p = (
        mu + (3 * e1 / 2 - 27 * e1**3 / 32) * math.sin(2 * mu)
        + (21 * e1**2 / 16 - 55 * e1**4 / 32) * math.sin(4 * mu)
        + 151 * e1**3 / 96 * math.sin(6 * mu)
    )
    c, t = ep * math.cos(p) ** 2, math.tan(p) ** 2
    n = a / math.sqrt(1 - e2 * math.sin(p) ** 2)
    r = a * (1 - e2) / (1 - e2 * math.sin(p) ** 2) ** 1.5
    d = (east - 500_000) / (n * k)
    lat = p - n * math.tan(p) / r * (
        d**2 / 2 - (5 + 3 * t + 10 * c - 4 * c**2 - 9 * ep) * d**4 / 24
        + (61 + 90 * t + 298 * c + 45 * t**2 - 252 * ep - 3 * c**2) * d**6 / 720
    )
    lon = (
        d - (1 + 2 * t + c) * d**3 / 6
        + (5 - 2 * c + 28 * t - 3 * c**2 + 8 * ep + 24 * t**2) * d**5 / 120
    ) / math.cos(p)
    return math.degrees(lat), math.degrees(lon) + zone * 6 - 183


def _projected(text: str, country: str) -> Point:
    found = _ZONE.search(text) or _UTM.search(text)
    if not found or not 1 <= int(found[1]) <= 60:
        raise PlaceError("Falta la zona UTM, como en «UTM zona 13N 610500 E 2327000 N».")
    rest = text[:found.start()] + " | " + text[found.end():]
    metres = [
        (float(re.sub(r"[ ,]", "", m[2])), (m[1] or m[3] or "").upper())
        for m in _METRES.finditer(rest)
    ]
    if len(metres) != 2:
        raise PlaceError("En UTM hacen falta dos cifras en metros: este y norte.")
    if metres[0][1] == "N" or metres[1][1] == "E":
        metres.reverse()
    (east, _), (north, _) = metres
    if not (100_000 <= east <= 900_000 and north <= 10_000_000):
        raise PlaceError("En UTM hacen falta dos cifras en metros: este y norte.")
    # La letra puede ser el hemisferio o la banda: «13S» es las dos cosas. Decide el país.
    letter = (found[2] or "").upper()
    sides = [False, True] if letter in ("", "S") else [letter < "N"]
    points = [from_utm(int(found[1]), east, north, south) for south in sides]
    if len(points) > 1:
        points = [p for p in points if inside(p, country)]
    if len(points) != 1:
        raise PlaceError("Falta decir si la zona UTM es del norte o del sur.")
    return points[0]


def read(raw: str, country: str) -> Point:
    """Latitud y longitud. `country` deshace dudas y rechaza lo que cae fuera."""
    text = raw.strip().rstrip(".")
    if not text or len(text) > 200:
        raise PlaceError("No se entienden las coordenadas. Escríbelas como «21.0460, -103.9360».")
    for pattern, new in _WORDS:
        text = re.sub(pattern, new, text, flags=re.I)
    if re.search(r"\b(?:utm|zone|zona|huso)\b|\butm\d|^\d{1,2}[C-X]\s+\d{6}", text, re.I):
        point = _projected(text, country)
    else:
        lat, lon = (re.search(p, text, re.I) for p in (r"\blat", r"\blon"))
        text = re.sub(r"\b(?:lat|lon)[a-z]*\b\.?", " ", text, flags=re.I)
        text = re.sub(r"\s+", " ", text).strip(" ,;")
        point = _geographic(text, bool(lat and lon and lon.start() < lat.start()))
    if inside(point, country) is False:
        raise PlaceError("Ese punto cae fuera del país del proyecto. Revisa el signo y el orden.")
    return round(point[0], 5), round(point[1], 5)


@lru_cache
def _shapes() -> dict[str, list[list[Point]]]:
    out: dict[str, list[list[Point]]] = {}
    for name, path in re.findall(
        r'data-pais="([^"]+)" d="([^"]+)"', DRAWN.read_text(encoding="utf-8")
    ):
        for ring in path.split("M")[1:]:
            n = [float(x) for x in re.findall(r"-?[\d.]+", ring)]
            out.setdefault(name, []).append(list(zip(n[::2], n[1::2], strict=True)))
    return out


def _near(x: float, y: float, a: Point, b: Point) -> bool:
    dx, dy = b[0] - a[0], b[1] - a[1]
    size = dx * dx + dy * dy
    t = max(0.0, min(1.0, ((x - a[0]) * dx + (y - a[1]) * dy) / size)) if size else 0.0
    return math.hypot(x - a[0] - t * dx, y - a[1] - t * dy) <= MARGIN


def inside(point: Point, country: str) -> bool | None:
    """¿Cae en ese país, con un margen? None si el mapa no lo tiene."""
    rings = _shapes().get(country)
    if not rings:
        return None
    x, y = 4 * (point[1] + 170), 4.8 * (80 - point[0])  # la proyección de mapa.svg
    within = False
    for ring in rings:
        for a, b in zip(ring, [*ring[1:], ring[0]], strict=True):
            if _near(x, y, a, b):
                return True
            if (a[1] > y) != (b[1] > y) and x < (b[0] - a[0]) * (y - a[1]) / (b[1] - a[1]) + a[0]:
                within = not within
    return within
