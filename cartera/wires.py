"""Notas de agencias y noticias de prensa, de los canales RSS públicos de dos webs.

Se lee cada canal entero, igual para cualquiera, y las compañías del catálogo se buscan en local:
la web no sabe cuáles interesan. Solo se guardan el titular, la fecha y el enlace de lo que nombra a
una compañía del catálogo; el texto es de quien lo publica y se lee en su web.
"""

import logging
import re
import threading
from collections.abc import Collection, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from html import unescape
from urllib.parse import urlsplit
from xml.etree.ElementTree import Element, ParseError

import httpx
from defusedxml import DefusedXmlException
from defusedxml.ElementTree import fromstring
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from . import companies, keys, refresh
from .db import describe, engine
from .models import SecFiling, WireFeed, WireNote

LOCK = 7_625_010
AGENT = "RockVeinPortfolioManager"
OFF = "no"
CAREFUL = timedelta(hours=1)  # tras un fallo
AGAIN = timedelta(minutes=5)  # lo mínimo entre dos lecturas, aunque se pulse el botón
KEEP = timedelta(days=180)
MAX_BYTES = 3_000_000
MAX_LINK = 500
MAX_TITLE = 300

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Feed:
    key: str
    source: str
    url: str
    every: timedelta
    press: bool = False  # lo escribe un periodista, no la compañía


_WEEKLY = "https://www.miningweekly.com/page/{}/feed"
_SLOW = timedelta(hours=3)  # sus canales guardan varios días
FEEDS = (
    # Solo enseña las diez últimas: en una mañana normal se renueva en unas dos horas.
    Feed("newsfile", "Newsfile", "https://feeds.newsfilecorp.com/industry/mining-metals",
         timedelta(minutes=20)),
    Feed("weekly-au", "Mining Weekly", _WEEKLY.format("australasia"), _SLOW, press=True),
    Feed("weekly-eu", "Mining Weekly", _WEEKLY.format("europe"), _SLOW, press=True),
)
SOURCES = list(dict.fromkeys(f.source for f in FEEDS))


class WireError(Exception):
    """Mensaje propio, apto para enseñarlo."""


def configured() -> bool:
    return keys.get("NEWS_FEEDS").lower() != OFF


# --- De qué compañía habla ---------------------------------------------------------------------

_EXCHANGE = {
    "TSX": "CA", "TSXV": "CA", "TSXVENTURE": "CA", "CSE": "CA", "NEO": "CA", "CBOECANADA": "CA",
    "NYSE": "US", "NYSEAMERICAN": "US", "NASDAQ": "US", "OTC": "US", "OTCQB": "US", "OTCQX": "US",
    "OTCMARKETS": "US", "OTHEROTC": "US", "OTCPINK": "US", "ASX": "AU", "AUST": "AU", "LSE": "GB",
    "AIM": "GB", "LONDON": "GB",
}
_SYMBOL = re.compile(r"([A-Za-z][A-Za-z .-]*?)\s*:\s*([A-Z0-9][A-Z0-9.-]*)")
_GROUPS = re.compile(r"\([^()]*:[^()]*\)(?:\s*(?:and|,)?\s*\([^()]*:[^()]*\))*")
# También son nombres de ciudades o palabras corrientes: hace falta algo más que el nombre.
_PLACES = {"Antofagasta", "Fresnillo", "Largo"}


def _by_symbol(text: str) -> set[str]:
    found = set()
    for exchange, symbol in _SYMBOL.findall(text):
        market = _EXCHANGE.get(re.sub(r"[^A-Z]", "", exchange.upper()))
        company = market and companies.listed(market, symbol)
        if company:
            found.add(company.key)
    return found


def _by_name(text: str, start: bool = False) -> set[str]:
    """Las que se nombran enteras. En una nota basta con quien abre el titular."""
    found = set()
    for company in companies.catalog().values():
        if company.name not in text:
            continue
        more = r"\s+(?:plc|PLC|Inc|Minerals)" if company.name in _PLACES else ""
        here = re.compile(rf"(?<![\w-]){re.escape(company.name)}{more}(?![\w-])")
        if here.match(text) if start else here.search(text):
            found.add(company.key)
    return found


def _about(item: Element, title: str, press: bool) -> set[str]:
    summary = re.sub(r"<[^>]*>", " ", unescape(item.findtext("description") or ""))
    if press:
        return _by_name(f"{title}\n{summary}")
    # Quien firma la nota va primero, con sus símbolos; después puede nombrar a otras compañías.
    first = _GROUPS.search(summary)
    return _by_symbol(first[0] if first else "") or _by_name(title, start=True)


# --- Descarga ----------------------------------------------------------------------------------


def _read(feed: Feed, content: bytes, now: datetime) -> list[dict]:
    try:
        root = fromstring(content)
    except (ParseError, DefusedXmlException, ValueError) as exc:
        raise WireError("No se entiende su respuesta.") from exc
    if root.tag != "rss" or root.find("channel") is None:
        raise WireError("No se entiende su respuesta.")
    home = _site(urlsplit(feed.url).hostname)
    out = []
    for item in root.iter("item"):
        title = " ".join((item.findtext("title") or "").split())
        link = (item.findtext("link") or "").strip()
        if not title or len(link) > MAX_LINK:
            continue
        try:
            at = parsedate_to_datetime(item.findtext("pubDate") or "")
        except ValueError:
            continue
        # Un enlace a otra web, o con otro esquema, no es una noticia suya.
        address = urlsplit(link)
        if address.scheme != "https" or _site(address.hostname) != home:
            continue
        at = at if at.tzinfo else at.replace(tzinfo=UTC)
        out += [
            {"company_key": key, "link": link, "title": title[:MAX_TITLE], "source": feed.source,
             "press": feed.press, "published_at": min(at, now)}
            for key in sorted(_about(item, title, feed.press))
        ]
    return out


def _site(host: str | None) -> str:
    return ".".join((host or "").split(".")[-2:])


def _download(client: httpx.Client, feed: Feed) -> bytes:
    with client.stream("GET", feed.url) as response:
        if response.status_code in (401, 403):
            raise WireError("No admite la lectura desde esta conexión.")
        if response.status_code != 200:
            raise WireError(f"Respondió con el error {response.status_code}.")
        content = b""
        for part in response.iter_bytes():
            content += part
            if len(content) > MAX_BYTES:
                raise WireError("Su respuesta es demasiado grande.")
        return content


def _message(exc: Exception) -> str:
    if isinstance(exc, WireError):
        return str(exc)
    if isinstance(exc, SQLAlchemyError):
        return f"Error de base de datos ({describe(exc)})."
    if isinstance(exc, httpx.HTTPError):
        return f"No se pudo conectar ({type(exc).__name__})."
    return f"Error inesperado ({type(exc).__name__})."


def due(session: Session, now: datetime, asked: bool = False) -> list[Feed]:
    """Los canales que toca leer. `asked`: lo ha pedido la persona."""
    state = {f.key: f for f in session.scalars(select(WireFeed))}

    def wait(feed: Feed) -> timedelta:
        if asked:
            return AGAIN
        return max(feed.every, CAREFUL) if state[feed.key].error else feed.every

    return [f for f in FEEDS if f.key not in state or now - state[f.key].asked_at >= wait(f)]


def run(session: Session, feeds: Iterable[Feed], now: datetime | None = None) -> None:
    """Lee esos canales. Si uno falla, los demás siguen."""
    now = now or datetime.now(UTC)
    with httpx.Client(timeout=20, headers={"User-Agent": AGENT}) as client:
        for feed in feeds:
            error = None
            try:
                rows = _read(feed, _download(client, feed), now)
                if rows:
                    session.execute(insert(WireNote).values(rows).on_conflict_do_nothing())
                session.commit()
            except Exception as exc:
                session.rollback()
                error = _message(exc)
                log.warning("%s: %s", feed.source, error)
            state = session.get(WireFeed, feed.key) or WireFeed(key=feed.key)
            state.asked_at, state.error = now, error
            session.add(state)
            session.commit()
    session.execute(delete(WireNote).where(WireNote.published_at < now - KEEP))
    session.commit()


def start(asked: bool = False) -> threading.Thread | None:
    """Lee en segundo plano lo que toque. None si está apagado, no toca o ya se está leyendo."""
    if not configured():
        return None
    with Session(engine()) as session:
        feeds = due(session, datetime.now(UTC), asked)
    lock = refresh.acquire(LOCK) if feeds else None
    if lock is None:
        return None

    def work() -> None:
        try:
            with Session(engine()) as session:
                run(session, feeds)
        except Exception as exc:
            log.error("Lectura de noticias interrumpida: %s", _message(exc))
        finally:
            refresh.release(lock, LOCK)

    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    return thread


def keep_fresh() -> bool:
    return start() is not None


# --- Lo que leen las pantallas -----------------------------------------------------------------


def status(session: Session) -> dict:
    """Cuándo se leyó por última vez y qué webs fallan."""
    state = {f.key: f for f in session.scalars(select(WireFeed))} if configured() else {}
    failed: dict[str, str] = {}
    for feed in FEEDS:
        if feed.key in state and (error := state[feed.key].error):
            failed.setdefault(feed.source, error)
    return {
        "on": configured(), "failed": failed, "sources": SOURCES,
        "last": max((f.asked_at for f in state.values()), default=None),
    }


def notes(session: Session, keys: Collection[str], limit: int = 10) -> list[WireNote]:
    if not configured():
        return []
    return list(session.scalars(
        select(WireNote).where(WireNote.company_key.in_(keys))
        .order_by(WireNote.published_at.desc(), WireNote.id.desc()).limit(limit)
    ))


def together(
    filings: Iterable[SecFiling], found: Iterable[WireNote], limit: int
) -> list[SecFiling | WireNote]:
    """Lo de la SEC y lo de los canales, primero lo más nuevo y sin titulares repetidos."""
    def plain(title: str) -> str:
        return " ".join(sorted(companies.words(title)))

    kept = list(filings)
    seen = {(f.company_key, plain(f.title)) for f in kept if f.title}
    out: list[SecFiling | WireNote] = [*kept]
    for note in found:
        mark = (note.company_key, plain(note.title))
        if mark not in seen:
            seen.add(mark)
            out.append(note)
    return sorted(out, key=lambda n: n.filed_on, reverse=True)[:limit]
