"""Enlaces a los registros oficiales de Canadá, Australia y Reino Unido y a webs de inversores.

La aplicación no los abre ni descarga nada de ellos: SEDAR+, SEDI, ASX, Yahoo, CEO.CA, X y
Google Maps no admiten programas sin permiso. Solo los abre el usuario al pulsarlos, y la dirección
no dice desde qué página llega.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass
from urllib.parse import quote

# Mineras de la TSXV y la CSE que se negocian mucho más que de costumbre.
UNUSUAL_VOLUME = "https://juniorminingstocks.org/unusual-volume/"
YAHOO = "https://finance.yahoo.com/"
# YouTube pide enlazar sus condiciones y la privacidad de Google donde se enseñan sus datos.
YOUTUBE_TERMS = "https://www.youtube.com/t/terms"
GOOGLE_PRIVACY = "https://policies.google.com/privacy"
SUFFIXES = {"US": "", "AU": ".AX", "GB": ".L"}
CANADA = {"CT": ".TO", "CV": ".V", "CF": ".CN"}  # por bolsa, con el código de OpenFIGI


@dataclass(frozen=True)
class Link:
    name: str
    url: str
    use: str  # qué hay y qué escribir al llegar


def official(company: str, listings: Iterable[tuple[str, str]]) -> list[Link]:
    """Enlaces según dónde cotiza. `listings` son pares de mercado y símbolo."""
    symbols: dict[str, str] = {}
    for market, symbol in listings:
        symbols.setdefault(market, symbol)
    out = []
    if "CA" in symbols:
        out += [
            Link("SEDAR+", "https://www.sedarplus.ca/",
                 f"Notas de prensa e informes técnicos. Busca «{company}»."),
            Link("SEDI", "https://www.sedi.ca/sedi/SVTAccessPublicFiling",
                 f"Compras y ventas de insiders. Busca el emisor «{company}»."),
        ]
    if "AU" in symbols:
        code = symbols["AU"]
        out.append(Link(
            "ASX", "https://www.asx.com.au/markets/trade-our-cash-market/announcements."
            + quote(code.lower(), safe=""),
            "Anuncios. Los de insiders se llaman «Change of Director's Interest Notice». "
            f"Si no sale la compañía, busca «{code}».",
        ))
    if "GB" in symbols:
        out.append(Link(
            "RNS", "https://www.londonstockexchange.com/news?tab=news-explorer",
            "Anuncios. Los de insiders se llaman «Director/PDMR Shareholding». "
            f"Busca «{symbols['GB']}» en los filtros.",
        ))
    return out


def ceo(listings: Iterable[tuple[str, str]]) -> list[Link]:
    """La página en CEO.CA de una compañía que cotiza en Canadá. No es un registro oficial."""
    symbol = next((s for market, s in listings if market == "CA"), None)
    return [Link(
        "CEO.CA", f"https://ceo.ca/{quote(symbol.lower(), safe='')}",
        "Notas de prensa y comentarios. Es un foro: lo que se opina ahí no está comprobado.",
    )] if symbol else []


def x(company: str, listings: Iterable[tuple[str, str]]) -> Link:
    """Lo último que se dice en X de su símbolo, como `$ABC`.

    X solo reconoce los símbolos con letras. Con los demás se busca el nombre.
    """
    symbol = next((s for _, s in listings), "")
    letters = re.fullmatch(r"[A-Za-z]{1,6}(\.[A-Za-z]{1,2})?", symbol)
    text = f"${symbol.upper()}" if letters else f'"{company}"'
    return Link(
        "X", f"https://x.com/search?q={quote(text, safe='')}&f=live",
        f"Mensajes que nombran {text}. Son opiniones sin comprobar, y otro valor puede usar el "
        "mismo símbolo.",
    )


def maps(project: str, country: str) -> str:
    """La búsqueda de un proyecto en Google Maps. No nombra a la compañía: casi nunca ayuda.

    Con «mine» encuentra antes la mina que el pueblo o la calle que se llaman igual.
    """
    kind = "" if re.search(r"\b(mine|mina|project|proyecto)\b", project, re.I) else " mine"
    place = "" if country == "Sin dato" else f", {country}"
    return "https://www.google.com/maps/search/?api=1&query=" + quote(
        f"{project}{kind}{place}", safe="")


def youtube(video: str) -> str:
    return f"https://www.youtube.com/watch?v={quote(video, safe='')}"


def yahoo(market: str, symbol: str, exchanges: Iterable[str] = ()) -> str:
    """La página de la compañía en Yahoo Finance.

    El catálogo dice que cotiza en Canadá, no en cuál de sus bolsas: `exchanges` son aquellas donde
    consta el símbolo. Si no se sabe, abre el buscador de Yahoo en vez de adivinar.
    """
    if market == "CA":
        found = [CANADA[e] for e in exchanges if e in CANADA]
        suffix = found[0] if len(found) == 1 else None
    else:
        suffix = SUFFIXES.get(market)
    if suffix is None:
        return f"{YAHOO}lookup/?s={quote(symbol, safe='')}"
    code = symbol.replace(".", "-").replace("/", "-")
    return f"{YAHOO}quote/{quote(code + suffix, safe='')}/"
