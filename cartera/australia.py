"""Recursos y sondeos que publica Geoscience Australia, el servicio geológico de Australia.

Vienen en un archivo con la aplicación, sacado de su revisión de la exploración de 2025, y se buscan
en local: nadie sabe qué compañía se mira. El archivo conserva el texto original, con los números a
la inglesa. Las direcciones van en él o en `licence` y solo las abre el usuario.
"""

import json
import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from pathlib import Path

from markupsafe import Markup, escape

from . import companies, i18n

DATA = Path(__file__).parent / "data" / "australia.json"
CATEGORIES = {
    "Measured": "Medidos", "Indicated": "Indicados", "Inferred": "Inferidos",
    "Probable": "Reservas probables",
}
KINDS = {
    "exploracion": "Exploración inicial", "ampliacion": "Para ampliar recursos",
    "mejora": "Para afianzar recursos",
}
STATES = {
    "WA": "Australia Occidental", "NSW": "Nueva Gales del Sur", "QLD": "Queensland",
    "SA": "Australia Meridional", "VIC": "Victoria", "TAS": "Tasmania",
    "NT": "Territorio del Norte",
}
CONTAINED = {
    "Gold": "Oro", "Silver": "Plata", "Copper": "Cobre", "Zinc": "Zinc", "Lead": "Plomo",
    "Tin": "Estaño", "Iron": "Hierro", "Uranium": "Uranio", "Lithium": "Litio",
    "Niobium": "Niobio", "Phosphate": "Fosfato", "Indium": "Indio", "Antimony": "Antimonio",
    "Gallium": "Galio", "Scandium": "Escandio", "Bismuth": "Bismuto", "Vanadium": "Vanadio",
    "Tungsten": "Wolframio", "Nickel": "Níquel", "Cobalt": "Cobalto", "TiO₂": "Óxido de titanio",
    "TREO": "Óxidos de tierras raras", "HMS": "Arenas minerales", "HPSi": "Sílice de gran pureza",
    "PGE": "Platino y paladio",
}

SPANISH = {"at": "con", "@": "con", "from": "desde", "surface": "superficie", "and": "y"}


@dataclass(frozen=True)
class Resource:
    place: str
    state: str
    kinds: list[str]
    grade: list[Markup]
    contained: list[tuple[str, Markup]]


@dataclass(frozen=True)
class Hole:
    place: str
    state: str
    kind: str
    cut: Markup


@dataclass(frozen=True)
class Sheet:
    resources: list[Resource]
    holes: list[Hole]
    sources: list[str]
    licence: str
    checked: date


@lru_cache
def _data() -> dict:
    return json.loads(DATA.read_text(encoding="utf-8"))


def _own_words(name: str) -> set[str]:
    return companies.words(name) - companies.SHARE_WORDS


def _is(row: dict, name: str, listings: set[tuple[str, str]]) -> bool:
    """Por símbolo y nombre, porque las bolsas reutilizan los símbolos, o por el nombre completo."""
    if any((market, symbol) in listings for market, symbol in row["valores"]):
        # Un apunte manual puede no llevar nombre, o llevar el símbolo en su lugar.
        unnamed = not name or companies.ticker(name) in {symbol for _, symbol in listings}
        return unnamed or companies.same_name(name, row["compania"])
    own = _own_words(name)
    return bool(own - companies.GENERIC) and own == _own_words(row["compania"])


def written(text: str) -> Markup:
    """Una ley o un tramo en el idioma de la pantalla, con sus números. Ya no hay que traducirlo."""
    if i18n.language() == i18n.SOURCE:
        text = re.sub(r"\d[\d.,]*\d", lambda m: m[0].translate(str.maketrans(",.", ".,")), text)
        text = re.sub(r"(?<= )[a-z@]+(?= |$)", lambda m: SPANISH.get(m[0], m[0]), text)
        text = re.sub(r"(?<=\d)%", " %", text)
    return escape(text.replace("@", "at"))


def about(name: str, listings: Iterable[tuple[str, str]]) -> Sheet | None:
    """Lo que consta de una compañía, o nada."""
    data = _data()
    signs = {(market, companies.ticker(symbol)) for market, symbol in listings}
    resources = [x for x in data["recursos"] if _is(x, name, signs)]
    holes = [x for x in data["sondeos"] if _is(x, name, signs)]
    if not resources and not holes:
        return None
    pages = ([data["pagina_recursos"]] if resources else []) + [x["pagina"] for x in holes]
    return Sheet(
        [Resource(
            x["deposito"], STATES[x["estado"]], [CATEGORIES[c] for c in x["categoria"]],
            [written(g) for g in x["ley"]],
            [(CONTAINED[metal], written(amount)) for metal, amount in x["contenido"]],
        ) for x in resources],
        [Hole(
            x["deposito"], STATES[x["estado"]], KINDS[x["tipo"]], written(x["tramo"]),
        ) for x in holes],
        [data["fuente"] + page for page in dict.fromkeys(pages)], data["licencia"],
        date.fromisoformat(data["consultado"]),
    )
