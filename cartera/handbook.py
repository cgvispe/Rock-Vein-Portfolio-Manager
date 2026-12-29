"""La ayuda de la aplicación, en cada idioma.

El mismo texto se enseña en `/guia` y se le da al asistente, así que solo hay uno que mantener por
idioma: `data/ayuda.md` y `data/ayuda.<idioma>.md`. Es Markdown con lo justo: `##` y `###`, listas,
negrita y enlaces a pantallas. Cada apartado lleva en el título su pantalla, `(/valores)`, o un
nombre, `[inicio]`, que es igual en todos los idiomas.
"""

import re
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from markupsafe import Markup, escape

from . import i18n

FOLDER = Path(__file__).parent / "data"
HOME = "cartera"  # el nombre del apartado de «/»
_HEADING = re.compile(r"^## (.+?) (?:\((/[a-z]*)\)|\[([a-z]+)\])$", re.M)
_ITEM = re.compile(r"( *)(- |\d+\. )(.*)")
_LINK = re.compile(r"\[([^\]]+)\]\((/[a-z]*)\)")
_BOLD = re.compile(r"\*\*(.+?)\*\*")


@dataclass(frozen=True)
class Section:
    key: str
    title: Markup  # así no pasa por el traductor de las plantillas
    path: str  # la pantalla que explica, o nada
    body: Markup


@cache
def text(language: str) -> str:
    name = "ayuda.md" if language == i18n.SOURCE else f"ayuda.{language}.md"
    return (FOLDER / name).read_text(encoding="utf-8")


def key_of(path: str) -> str:
    return path.strip("/") or HOME


def _inline(line: str) -> str:
    out = _BOLD.sub(r"<strong>\1</strong>", str(escape(line)))
    return _LINK.sub(r'<a href="\2">\1</a>', out)


def _blocks(source: str) -> list[str]:
    """Junta las líneas partidas de un mismo párrafo o elemento."""
    out: list[str] = []
    fresh = True
    for line in source.splitlines():
        if not line.strip():
            fresh = True
        elif fresh or _ITEM.match(line) or line.startswith("###"):
            out.append(line)
            fresh = line.startswith("###")
        else:
            out[-1] += " " + line.strip()
    return out


def render(source: str) -> Markup:
    out: list[str] = []
    open_lists: list[tuple[int, str]] = []

    def close(depth: int) -> None:
        while open_lists and open_lists[-1][0] > depth:
            out.append(f"</li></{open_lists.pop()[1]}>")

    for block in _blocks(source):
        item = _ITEM.fullmatch(block)
        if not item:
            close(-1)
            title = block.startswith("### ")
            out.append(f"<h3>{_inline(block[4:])}</h3>" if title else f"<p>{_inline(block)}</p>")
            continue
        depth, tag = len(item[1]), "ul" if item[2] == "- " else "ol"
        close(depth)
        if open_lists and open_lists[-1][0] == depth and open_lists[-1][1] != tag:
            close(depth - 1)
        if open_lists and open_lists[-1][0] == depth:
            out.append("</li>")
        else:
            open_lists.append((depth, tag))
            out.append(f"<{tag}>")
        out.append(f"<li>{_inline(item[3])}")
    close(-1)
    return Markup("".join(out))  # todo lo escrito ha pasado por `escape`


@cache
def sections(language: str) -> tuple[Section, ...]:
    # Al partir por el título quedan, detrás de la entrada: título, pantalla, nombre y texto.
    _, *parts = _HEADING.split(text(language))
    return tuple(
        Section(name or key_of(path), Markup(escape(title)), path or "", render(body))
        for title, path, name, body in zip(*(parts[i::4] for i in range(4)), strict=True)
    )
