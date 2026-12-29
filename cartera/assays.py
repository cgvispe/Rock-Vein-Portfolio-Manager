"""Cuentas con las leyes de los ensayos: óxidos, valor del metal, ley de corte y ancho real.

Son cuentas de manual con datos publicados, sin IA. No sirven para estimar recursos ni para informar
de ellos: solo ayudan a leer lo que publica una compañía.
"""

import math
import re
from collections.abc import Iterable
from typing import Any

GRAMS_PER_OUNCE = 31.1035
GRAMS_PER_POUND = 453.59237

# Masas atómicas.
_OXYGEN = 15.999
_MASS = {
    "Li": 6.94, "W": 183.84, "U": 238.03, "V": 50.942, "Nb": 92.906, "Ta": 180.95, "Y": 88.906,
    "La": 138.91, "Ce": 140.12, "Pr": 140.91, "Nd": 144.24, "Sm": 150.36, "Eu": 151.96,
    "Gd": 157.25, "Tb": 158.93, "Dy": 162.50, "Ho": 164.93, "Er": 167.26, "Tm": 168.93,
    "Yb": 173.05, "Lu": 174.97,
}
# El óxido con el que se vende cada elemento: nombre, átomos del elemento y de oxígeno.
_OXIDES = {
    "Li": ("Li2O", 2, 1), "W": ("WO3", 1, 3), "U": ("U3O8", 3, 8), "V": ("V2O5", 2, 5),
    "Nb": ("Nb2O5", 2, 5), "Ta": ("Ta2O5", 2, 5), "Ce": ("CeO2", 1, 2), "Pr": ("Pr6O11", 6, 11),
    "Tb": ("Tb4O7", 4, 7),
    **{x: (f"{x}2O3", 2, 3)
       for x in ("Y", "La", "Nd", "Sm", "Eu", "Gd", "Dy", "Ho", "Er", "Tm", "Yb", "Lu")},
}
RARE = {_OXIDES[x][0] for x in _MASS if x not in ("Li", "W", "U", "V", "Nb", "Ta")}
MAGNETS = ("Nd2O3", "Pr6O11", "Dy2O3", "Tb4O7")  # los de los imanes, casi todo el valor
# Con menos de estos cuatro, que son casi todo el peso, la suma no se parece al total.
MAIN_RARE = ("La2O3", "CeO2", "Pr6O11", "Nd2O3")
LITHIUM = 0.4645  # litio en el óxido, en peso
CARBONATE = 5.3228  # carbonato de litio por litio, en peso


def oxide(symbol: str) -> tuple[str, float] | None:
    """El óxido de un elemento y por cuánto se multiplica su ley. None si se vende como metal."""
    if symbol not in _OXIDES:
        return None
    name, atoms, oxygen = _OXIDES[symbol]
    return name, 1 + oxygen * _OXYGEN / (atoms * _MASS[symbol])


# --- Valor -------------------------------------------------------------------------------------

# Metales con precio en la aplicación, con los gramos que lleva la unidad en la que se paga.
PRICED = {
    "Au": ("oro", GRAMS_PER_OUNCE), "Ag": ("plata", GRAMS_PER_OUNCE),
    "Pt": ("platino", GRAMS_PER_OUNCE), "Cu": ("cobre", GRAMS_PER_POUND),
    "Ni": ("niquel", GRAMS_PER_POUND), "Sn": ("estano", GRAMS_PER_POUND),
}


def per_gram(symbol: str, prices: dict[str, dict[str, str]]) -> float | None:
    """Dólares por gramo de metal. None si no hay precio."""
    name, grams = PRICED.get(symbol, ("", 1.0))
    return float(prices[name]["precio"]) / grams if name in prices else None


def breakeven(costs: float, recovery: float, royalty: float, price: float) -> float:
    """Gramos por tonelada que pagan los costes de una tonelada. Porcentajes, de 0 a 100."""
    return costs / (price * recovery / 100 * (1 - royalty / 100))


def _written(value: float, text: str) -> bool:
    """El número está en el texto, con punto o coma y con o sin ceros detrás."""
    seen = re.findall(r"\d+(?:[.,]\d+)?", text)
    return any(abs(float(x.replace(",", ".")) - value) < 1e-6 for x in seen)


def check(answer: dict[str, Any], figures: dict[str, dict]) -> dict[str, Any]:
    """Marca si la ley de corte se puede calcular: cada número debe estar en una cifra citada."""
    answer["cifras"] = [c for c in answer["cifras"] if c in figures]
    text = " ; ".join(f"{figures[c]['valor']}" for c in answer["cifras"])
    numbers = [*answer["costes"], answer["recuperacion"], *(
        [answer["regalia"]] if answer["regalia"] else [])]
    answer["comprobado"] = (
        answer["metal"] != "ninguno" and bool(answer["costes"])
        and all(x > 0 for x in answer["costes"]) and 0 < answer["recuperacion"] <= 100
        and 0 <= answer["regalia"] < 100 and all(_written(x, text) for x in numbers)
    )
    return answer


# --- Ancho real --------------------------------------------------------------------------------

TOWARDS = {"N": 0, "NE": 45, "E": 90, "SE": 135, "S": 180, "SO": 225, "O": 270, "NO": 315}
_NORTH, _SOUTH = r"(?:north|norte|nord?)", r"(?:south|sur|sud)"
_EAST, _WEST = r"(?:east|este)", r"(?:west|oeste)"
_WORDS = {
    "N": (_NORTH, "N"), "S": (_SOUTH, "S"), "E": (_EAST, "E"), "O": (_WEST, "W|O"),
    "NE": (rf"{_NORTH}[- ]?{_EAST}", "NE"), "NO": (rf"{_NORTH}[- ]?{_WEST}", "NW|NO"),
    "SE": (rf"{_SOUTH}[- ]?{_EAST}", "SE"), "SO": (rf"{_SOUTH}[- ]?{_WEST}", "SW|SO"),
}


def says(towards: str, quote: str) -> bool:
    """¿Nombra la cita esa dirección? «southwest» no vale por «west»."""
    word, short = _WORDS[towards]
    # Las siglas, solo en mayúsculas: «no» es también una palabra.
    whole = rf"(?<![\w-]){word}(?:erly|wards?|ern)?(?!\w|[- ]?(?:{_EAST}|{_WEST}))"
    return bool(
        re.search(whole, quote, re.I)
        or re.search(rf"(?<![\w-])(?:{short})(?!\w)", quote))


def true_width(length: float, azimuth: float, dip: float, towards: float, slope: float) -> float:
    """Grosor de una capa plana que cruza un pozo recto. `dip` y `slope`, hacia abajo, de 0 a 90;
    `towards` es hacia dónde baja la capa."""
    down, fall, turn = math.radians(dip), math.radians(slope), math.radians(azimuth - towards)
    return length * abs(
        math.sin(down) * math.cos(fall) + math.cos(down) * math.sin(fall) * math.cos(turn - math.pi)
    )


# --- Control de calidad ------------------------------------------------------------------------

# Lo que debería contar una compañía de sus ensayos, y cómo lo anota quien copia la tabla.
CONTROLS = ("blancos", "patrones", "duplicados", "laboratorio", "recuperación")


def controls(said: Iterable[str]) -> tuple[list[str], list[str]]:
    """Lo que se publica y lo que no se ha encontrado."""
    seen = set(said)
    return [x for x in CONTROLS if x in seen], [x for x in CONTROLS if x not in seen]
