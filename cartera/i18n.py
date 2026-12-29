"""Idioma de las pantallas. El español es el original; cada otro idioma es un catálogo.

El código y las plantillas se escriben en español y no llaman a nada. `data/idiomas/<idioma>.json`
relaciona cada frase con su traducción, y se aplica en dos momentos:

- El texto fijo de una plantilla, al cargarla (`Translate`).
- Lo que sale de Python o de la base de datos, al dibujarlo (`tr`). Así lo guardado se queda en
  español y se lee en el idioma de hoy.

El JavaScript sí llama a una función, `T`, que está en `static/idioma.js`.

En una frase, `{1}` es la primera variable. En la traducción puede cambiar de sitio y llevar un
formato: `{1:n}` pasa un número español al otro idioma y `{1:raw}` lo deja como está.
Una frase sin traducir se ve en español. `tests/test_i18n.py` enumera las que faltan.
"""

import json
import re
from collections.abc import Callable, Iterator
from contextvars import ContextVar
from datetime import date, datetime
from functools import cache, lru_cache
from pathlib import Path

from jinja2 import Environment
from jinja2.ext import Extension

LANGUAGES = {"es": "Español", "en": "English"}
SOURCE = "es"
FOLDER = Path(__file__).parent / "data" / "idiomas"
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
LONGEST = 1500  # más largo no es un mensaje de la aplicación, sino un documento

_language: ContextVar[str] = ContextVar("idioma", default=SOURCE)


def language() -> str:
    return _language.get()


def use(value: str | None) -> str:
    """Fija el idioma de esta petición. Los hilos de fondo no lo heredan: guardan en español."""
    _language.set(value if value in LANGUAGES else SOURCE)
    return language()


def preferred(header: str) -> str:
    """El idioma del navegador, para quien todavía no ha entrado."""
    for item in header.lower().split(","):
        code = item.split(";")[0].strip()[:2]
        if code in LANGUAGES:
            return code
    return SOURCE


# --- Números y fechas --------------------------------------------------------------------------

_SWAP = str.maketrans(",.", ".,")


def number(value: str) -> str:
    """De 1.234,5, como se escribe en español, a la forma del idioma en uso, y al revés."""
    return value if language() == SOURCE else value.translate(_SWAP)


def decimals(value: str) -> str:
    """Un número sin separador de miles, con la coma o el punto del idioma en uso."""
    return value if language() == SOURCE else value.replace(",", ".")


def percent(value: str) -> str:
    return f"{value} %" if language() == SOURCE else f"{value}%"


def day(value: date) -> str:
    # Con el mes en letra: 03/04/2026 es marzo o abril según quién lo lea.
    if language() == SOURCE:
        return value.strftime("%d/%m/%Y")
    return f"{value.day} {MONTHS[value.month - 1]} {value.year}"


def moment(value: datetime) -> str:
    return day(value) + value.strftime(" a las %H:%M" if language() == SOURCE else ", %H:%M")


# --- Catálogo ----------------------------------------------------------------------------------

_HOLE = re.compile(r"\{(\d+)(?::(\w+))?\}")
_BALANCED = r"([^()]*(?:\([^()]*\)[^()]*)*)"
_DAY = re.compile(r"\d{2}/\d{2}/\d{4}")


class Pattern:
    """Una frase con huecos."""

    def __init__(self, source: str, target: str):
        self.target = target
        parts = _HOLE.split(source)[::3]
        self.holes = [int(m[1]) for m in _HOLE.finditer(source)]
        self.head = parts[0]
        self.key = max(parts, key=len)  # si no aparece, la frase no puede encajar
        self.weight = sum(map(len, parts))
        text = re.escape(parts[0])
        for before, after in zip(parts, parts[1:], strict=False):
            # Lo que va entre paréntesis no se confunde con los de un nombre que lleve los suyos.
            inside = before.endswith("(") and after.startswith(")")
            text += (_BALANCED if inside else "(.+?)") + re.escape(after)
        self.regex = re.compile(text, re.S)

    def fill(self, text: str) -> str | None:
        found = self.regex.fullmatch(text)
        if not found:
            return None
        values = dict(zip(self.holes, found.groups(), strict=True))

        def put(hole: re.Match) -> str:
            value = values[int(hole[1])]
            if hole[2] == "n":
                return value.translate(_SWAP)
            return value if hole[2] == "raw" else _translate(language(), value)

        return _HOLE.sub(put, self.target)


class Catalog:
    def __init__(self, data: dict):
        self.data = data
        self.templates: dict[str, dict[str, str]] = data["plantillas"]
        self.script: dict[str, str] = data["navegador"]
        self.terms: dict[str, str] = data["terminos"]
        every = {**data["comunes"], **self.script, **data["mensajes"], **self.terms}
        self.exact = {k: v for k, v in every.items() if not _HOLE.search(k)}
        self.lower = {k.lower(): v for k, v in self.exact.items()}
        # Primero lo más concreto: «{1}: sin precio» antes que «{1}: {2}».
        # Solo de los mensajes: un hueco corto, como «En {1}», encajaría en textos ajenos.
        self.patterns = sorted(
            (Pattern(k, v) for k, v in data["mensajes"].items() if _HOLE.search(k)),
            key=lambda p: -p.weight,
        )
        # Frases que el programa junta, una detrás de otra.
        joined = {**data["trozos"], **data["mensajes"], ".": "."}
        self.pieces = sorted((Pattern(k, v) for k, v in joined.items()), key=lambda p: -p.weight)

    def segment(self, name: str, text: str) -> str | None:
        """La traducción de un texto fijo de una plantilla."""
        return self.templates.get(name, {}).get(text) or self.data["comunes"].get(text)


@cache
def catalog(code: str) -> Catalog:
    return Catalog(json.loads((FOLDER / f"{code}.json").read_text(encoding="utf-8")))


def _known(book: Catalog, text: str) -> str | None:
    if text in book.exact:
        return book.exact[text]
    # La aplicación pone en minúscula algunos nombres para meterlos en una frase.
    return book.lower[text].lower() if text in book.lower else None


def _figure(text: str) -> str | None:
    """Una fecha u otro dato sin letras, que va entre los elementos de una lista."""
    return None if _LETTER.search(text) else _translate(language(), text)


def _joined(book: Catalog, text: str) -> str | None:
    """Varias frases seguidas, cada una con su traducción."""
    usable = [p for p in book.pieces if p.key in text]
    starts = {len(text)}
    for p in usable:
        if p.head:
            starts.update(m.start() for m in re.finditer(re.escape(p.head), text))
    ends = sorted(starts)
    failed: set[int] = set()

    def rest(at: int) -> list[str] | None:
        if at == len(text):
            return []
        if at in failed:
            return None
        for end in ends:
            if end <= at:
                continue
            for p in usable:
                if not text.startswith(p.head, at) or (at and not p.head):
                    continue
                done = p.fill(text[at:end])
                if done is not None and (after := rest(end)) is not None:
                    return [done, *after]
        failed.add(at)
        return None

    out = rest(0)
    return "".join(out) if out and len(out) > 1 else None


@lru_cache(maxsize=8192)
def _translate(code: str, text: str) -> str:
    book = catalog(code)
    clean = text.strip()
    if not clean or len(clean) > LONGEST:
        return text
    if _DAY.fullmatch(clean):
        try:
            return text.replace(clean, day(datetime.strptime(clean, "%d/%m/%Y").date()))
        except ValueError:
            return text
    done = _known(book, text) or _known(book, clean)
    if done is None and ", " in clean:
        items = [_known(book, x) or _figure(x) for x in clean.split(", ")]
        done = ", ".join(x for x in items if x) if all(items) else None
    if done is None and ". " in clean:
        done = _joined(book, clean)  # antes de que un hueco se trague la frase siguiente
    if done is None:
        done = next(
            (x for p in book.patterns if p.key in clean and (x := p.fill(clean)) is not None), None
        )
    if done is None:
        done = _joined(book, clean)
    return text if done is None else done if text == clean else text.replace(clean, done)


def tr[T](value: T) -> T | str:
    """Traduce una frase de la aplicación. Lo que no conoce lo devuelve igual."""
    if language() == SOURCE or type(value) is not str:
        return value  # tampoco toca el HTML ya preparado, que es Markup
    return _translate(language(), value)


def script() -> dict[str, str]:
    """Las frases que usa el JavaScript de las páginas."""
    if language() == SOURCE:
        return {}
    book = catalog(language())
    return {**book.terms, **book.script}


# --- Plantillas --------------------------------------------------------------------------------

# El informe de un análisis va en el idioma del análisis y trae sus textos en `report.TEXTS`.
FIXED = {
    "_informe.html", "_geologia.html", "_prospecciones.html", "_dinero.html", "curva.html",
    "informe_analisis.html",
}
# El informe fiscal es para un gestor español.
SPANISH_ONLY = {"informe.html"}

_JINJA = re.compile(r"\{\{.*?\}\}|\{%.*?%\}|\{#.*?#\}", re.S)
_MARK = re.compile("\ue000(\\d+)\ue001")
_TAG = re.compile(r"<(/?)([a-zA-Z!][\w-]*)[^>]*>", re.S)
_SPOKEN = re.compile(r'(\s(?:title|aria-label|placeholder|alt|data-confirma)=")([^"]*)(")')
_SILENT = {"script", "style", "code", "textarea"}
_CODE = re.compile(r"[\w-]+=|https?://")
_LETTER = re.compile(r"[^\W\d_]")


def _pieces(source: str, change: Callable[[str], str], wrap: bool) -> str:
    """Recorre una plantilla y cambia sus textos, con `{1}` donde había una expresión."""
    codes: list[str] = []

    def hide(found: re.Match) -> str:
        codes.append(found[0])
        return f"\ue000{len(codes) - 1}\ue001"

    def show(code: str) -> str:
        return "{{ (" + code[2:-2].strip() + ")|tr }}" if wrap else code

    def words(text: str) -> str:
        """Un texto sin etiquetas. Los bloques `{% %}` lo cortan; las expresiones, no."""
        out = []
        for part in re.split("(\ue000\\d+\ue001)", text):
            mark = _MARK.fullmatch(part)
            if mark and not codes[int(mark[1])].startswith("{{"):
                out += ["\0", codes[int(mark[1])], "\0"]
            else:
                out.append(part)
        return "".join(
            x if x.startswith(("{%", "{#")) else phrase(x) for x in "".join(out).split("\0")
        )

    def phrase(text: str) -> str:
        used: list[str] = []

        def hole(found: re.Match) -> str:
            used.append(codes[int(found[1])])
            return f"{{{len(used)}}}"

        plain = _MARK.sub(hole, text)
        clean = plain.strip()
        if _LETTER.search(_HOLE.sub("", clean)) and not _CODE.match(clean):
            key = re.sub(r"\s+", " ", clean)
            new = change(key)
            if new[0] in ",.;:" and clean[0] not in ",.;:":
                plain = plain.lstrip()
            plain = plain.replace(clean, new)
        return _HOLE.sub(lambda m: show(used[int(m[1]) - 1]), plain)

    text, out, at, silent = _JINJA.sub(hide, source), [], 0, ""
    restore = lambda x: _MARK.sub(lambda m: codes[int(m[1])], x)  # noqa: E731
    for tag in _TAG.finditer(text):
        before = text[at:tag.start()]
        out.append(restore(before) if silent else words(before))
        out.append(restore(_SPOKEN.sub(lambda m: m[1] + words(m[2]) + m[3], tag[0])))
        at = tag.end()
        if tag[2].lower() in _SILENT:
            silent = "" if tag[1] else tag[2]
    out.append(words(text[at:]))
    return "".join(out)


def phrases(name: str, source: str) -> Iterator[str]:
    """Los textos fijos de una plantilla, tal como van en el catálogo."""
    found: list[str] = []

    def note(key: str) -> str:
        found.append(key)
        return key

    if name not in SPANISH_ONLY:
        _pieces(source, note, True)
    yield from dict.fromkeys(found)


def translated(env: Environment, code: str) -> Environment:
    """El mismo entorno de plantillas, en otro idioma."""
    out = env.overlay(extensions=[Translate])
    out.extend(idioma=code)
    return out


class Translate(Extension):
    """Traduce los textos fijos al cargar una plantilla y pasa el resto por `tr`."""

    def preprocess(self, source: str, name: str | None, filename: str | None = None) -> str:
        if name is None or name in SPANISH_ONLY:
            return source
        book = catalog(self.environment.idioma)  # type: ignore[attr-defined]
        text = _pieces(
            source, lambda key: book.segment(name, key) or key, name not in FIXED
        )
        return text.replace("}} %", "}}%")
