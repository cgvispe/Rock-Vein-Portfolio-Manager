"""El menú: primero lo que ya funciona con lo configurado; después, y señalado, lo que no.

Solo cuenta la conexión sin la que una pestaña se queda sin lo principal. Lo que falta dentro de una
pestaña que sí funciona se avisa en ella.
"""

from dataclasses import dataclass

from . import connections, tax
from .models import User

READY, LOCKED, SOON = "", "activar", "pronto"
ORDER = (READY, LOCKED, SOON)
TABS = (
    ("/", "Cartera"), ("/seguimiento", "Seguimiento"), ("/screener", "Screener"),
    ("/ideas", "Ideas"), ("/mercado", "Mercado"), ("/analisis", "Análisis"),
    ("/fiscalidad", "Fiscalidad"),
)
NEEDS = {"/analisis": "ia", "/seguimiento": "sec"}


@dataclass(frozen=True)
class Tab:
    url: str
    label: str
    state: str


def _state(url: str, user: User) -> str:
    if url == "/fiscalidad" and not tax.available(user):
        return SOON
    if url in NEEDS and not connections.on(NEEDS[url], user):
        return LOCKED
    return READY


def menu(user: User) -> list[Tab]:
    tabs = [Tab(url, label, _state(url, user)) for url, label in TABS]
    return sorted(tabs, key=lambda t: ORDER.index(t.state))
