"""Lista de valores cotizados, para encontrar compañías que no están en el catálogo.

Se descarga entera de OpenFIGI, bolsa a bolsa, y se busca en local. OpenFIGI solo sabe qué bolsas se
piden, que son siempre las mismas: nunca lo que alguien busca, tiene o sigue.
"""

import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

import httpx
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from . import companies
from .db import describe
from .models import Symbol, SymbolList

URL = "https://api.openfigi.com/v3/filter"
LOCK = 7_625_004
PAUSE = 12.5  # sin clave admite cinco peticiones por minuto
FRESH = timedelta(days=30)
MAX_PAGES = 150  # lo más que devuelve OpenFIGI de una consulta
WAITS = (30, 60, 120, 240, 480)  # OpenFIGI a veces deja de contestar unos minutos
_pause: Callable[[float], None] = time.sleep


@dataclass(frozen=True)
class Exchange:
    code: str  # el de OpenFIGI
    market: str
    name: str


# Primero las bolsas con más mineras pequeñas, porque la primera descarga tarda.
EXCHANGES = {e.code: e for e in (
    Exchange("CV", "CA", "TSXV"), Exchange("CF", "CA", "CSE"), Exchange("AT", "AU", "ASX"),
    Exchange("CT", "CA", "TSX"), Exchange("LN", "GB", "Londres"),
    # En la de Nueva York figuran también los valores de NASDAQ y NYSE American.
    Exchange("UN", "US", "EE. UU."),
)}
KINDS = ("Common Stock", "Depositary Receipt")
LISTS = [
    (e.code, kind) for kind in KINDS for e in EXCHANGES.values()
    if kind == KINDS[0] or e.market == "US"
]


class SymbolError(Exception):
    """Mensaje propio, apto para enseñarlo."""


def pretty(name: str) -> str:
    """OpenFIGI escribe los nombres en mayúsculas y los corta a unas treinta letras."""
    return " ".join(
        "plc" if w == "PLC" else w.capitalize() for w in name.split()
    )[:200]


def _page(client: httpx.Client, code: str, kind: str, start: str | None) -> dict[str, Any]:
    body = {"exchCode": code, "securityType2": kind}
    if code == "LN":  # en Londres también figuran miles de valores extranjeros
        body["currency"] = "GBp"
    if start:
        body["start"] = start
    for wait in (*WAITS, 0):
        response = client.post(URL, json=body)
        data = response.json() if response.status_code == 200 else {}
        # A veces contesta 200 sin datos, aunque la misma petición funcione un momento después.
        if isinstance(data, dict) and isinstance(data.get("data"), list) and data.get("total"):
            return data
        if wait:
            _pause(wait)
    if response.status_code != 200:
        raise SymbolError(f"OpenFIGI respondió con el error {response.status_code}.")
    raise SymbolError("OpenFIGI no devolvió la lista.")


def _save(session: Session, code: str, kind: str, rows: list[dict[str, Any]], day: date) -> None:
    found = {}
    for row in rows:
        ticker, name = companies.ticker(str(row.get("ticker") or "")), str(row.get("name") or "")
        if 0 < len(ticker) <= 20 and name:
            found[ticker] = {
                "code": code, "symbol": ticker, "kind": kind, "name": pretty(name), "seen_on": day,
            }
    if found:
        new = insert(Symbol).values(list(found.values()))
        session.execute(new.on_conflict_do_update(
            index_elements=["code", "symbol"],
            set_={k: new.excluded[k] for k in ("kind", "name", "seen_on")},
        ))


def update(session: Session, today: date) -> int:
    """Descarga las listas que falten o tengan más de un mes. Un corte no pierde lo hecho."""
    pages, problem = 0, None
    with httpx.Client(timeout=40) as client:
        for code, kind in LISTS:
            try:
                pages += _list(session, client, code, kind, today, pages > 0)
            except SymbolError as exc:  # las demás listas no dependen de esta
                session.rollback()
                problem = problem or exc
                _pause(PAUSE)
    if problem:
        raise problem
    return pages


def _list(
    session: Session, client: httpx.Client, code: str, kind: str, today: date, wait: bool
) -> int:
    """Descarga una lista desde donde se quedó y devuelve las páginas leídas."""
    state = session.get(SymbolList, (code, kind))
    if state is None:
        state = SymbolList(code=code, kind=kind, started_on=today)
        session.add(state)
    elif state.next is None and state.finished_on:
        if today - state.finished_on < FRESH:
            return 0
        state.started_on, state.finished_on = today, None
    elif today - state.started_on > timedelta(days=7):
        state.started_on, state.next = today, None  # la descarga a medias ya no enlaza
    pages = 0
    for _ in range(MAX_PAGES):
        if pages or wait:
            _pause(PAUSE)
        data = _page(client, code, kind, state.next)
        pages += 1
        _save(session, code, kind, data["data"], today)
        state.next = data.get("next") or None
        if state.next is None:
            break
        session.commit()
    got = session.scalar(select(func.count()).select_from(Symbol).where(
        Symbol.code == code, Symbol.kind == kind, Symbol.seen_on >= state.started_on
    )) or 0
    if got < data["total"] * 0.8:  # algunos símbolos vienen repetidos
        raise SymbolError(f"La lista {code} de OpenFIGI llegó incompleta.")
    state.next, state.finished_on = None, today
    # Lo que ya no viene en la lista ha dejado de cotizar o ha cambiado de símbolo.
    session.execute(delete(Symbol).where(
        Symbol.code == code, Symbol.kind == kind, Symbol.seen_on < state.started_on
    ))
    session.commit()
    return pages


def run(session: Session, today: date) -> str | None:
    """Actualiza la lista. Devuelve el error, si lo hay."""
    try:
        update(session, today)
        return None
    except Exception as exc:
        session.rollback()
        if isinstance(exc, SymbolError):
            return str(exc)
        if isinstance(exc, SQLAlchemyError):
            return f"Error de base de datos ({describe(exc)})."
        if isinstance(exc, httpx.HTTPError):
            return f"No se pudo conectar con OpenFIGI ({type(exc).__name__})."
        return f"Error inesperado ({type(exc).__name__})."


# --- Lo que leen las pantallas -----------------------------------------------------------------


def outside(session: Session) -> list[dict[str, Any]]:
    """Valores que no están en el catálogo, con la forma que espera el buscador."""
    listed = {x for c in companies.catalog().values() for x in c.listings}
    out: dict[tuple[str, str], dict[str, Any]] = {}
    order = list(EXCHANGES)
    for s in sorted(session.scalars(select(Symbol)), key=lambda s: order.index(s.code)):
        e = EXCHANGES[s.code]
        if (e.market, s.symbol) not in listed:
            out.setdefault((e.market, s.symbol), {
                "k": f"libre:{e.market}:{s.symbol}", "n": s.name, "t": [s.symbol], "o": False,
                "b": e.name,
            })
    return list(out.values())


def get(session: Session, market: str, symbol: str) -> Symbol | None:
    codes = [e.code for e in EXCHANGES.values() if e.market == market]
    found = {s.code: s for s in session.scalars(select(Symbol).where(
        Symbol.code.in_(codes), Symbol.symbol == companies.ticker(symbol)
    ))}
    return next((found[c] for c in codes if c in found), None)


def exchanges(session: Session, market: str, symbols: Iterable[str]) -> dict[str, list[str]]:
    """En qué bolsas de ese mercado consta cada símbolo, según la lista descargada."""
    codes = [e.code for e in EXCHANGES.values() if e.market == market]
    out: dict[str, list[str]] = {}
    for s in session.scalars(select(Symbol).where(
        Symbol.code.in_(codes), Symbol.symbol.in_(list(symbols))
    )):
        out.setdefault(s.symbol, []).append(s.code)
    return out


def progress(session: Session) -> tuple[int, int]:
    """Cuántos valores hay y cuántas listas faltan por terminar."""
    done = session.scalar(select(func.count()).select_from(SymbolList).where(
        SymbolList.finished_on.is_not(None)
    )) or 0
    return session.scalar(select(func.count()).select_from(Symbol)) or 0, len(LISTS) - done
