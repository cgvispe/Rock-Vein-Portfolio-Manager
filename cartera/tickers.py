"""El símbolo de cada compañía y la bolsa en la que cotiza, para ponerlos junto a su nombre.

Interactive Brokers, el catálogo y la lista de OpenFIGI llaman de forma distinta a cada bolsa. Aquí
se dicen siempre igual, y si de una compañía solo se sabe el país, se dice el país.
"""

from collections import defaultdict
from collections.abc import Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import companies, i18n, symbols
from .models import Instrument, Symbol, User

# Interactive Brokers llama TSE a la de Toronto, que es también el nombre corto de la de Tokio.
EXCHANGES = {
    "TSE": "TSX", "VENTURE": "TSXV", "PURE": "CSE", "NEO": "Cboe Canada", "AEQLIT": "Cboe Canada",
    "AMEX": "NYSE American", "ARCA": "NYSE Arca", "PINK": "OTC", "LSEIOB1": "LSE",
}
COUNTRIES = {"CA": "Canadá", "US": "EE. UU.", "AU": "Australia", "GB": "Reino Unido"}
# De Canadá y EE. UU. el catálogo no dice en cuál de sus bolsas cotiza. Aquí solo puede ser una.
ONLY = {"AU": "ASX", "GB": "LSE"}


def country(market: str) -> str:
    return i18n.tr(COUNTRIES[market]) if market in COUNTRIES else ""


def place(instrument: Instrument) -> str:
    """La bolsa de un valor del usuario, o el país si no consta."""
    code = (instrument.exchange or "").upper()
    if code:
        return EXCHANGES.get(code, code)
    if instrument.asset_class != "STK":
        return ""
    return country(companies.market(instrument) or "")


def join(symbol: str, where: str) -> str:
    return f"{symbol} · {where}" if where else symbol


def own(instrument: Instrument) -> str:
    """«PNB · TSX»."""
    return join(instrument.symbol, place(instrument))


class Tickers:
    """Los de una página. Las dos consultas que necesita se hacen una vez, y solo si hacen falta."""

    def __init__(self, session: Session, user: User) -> None:
        self._session, self._user = session, user
        self._places: dict[tuple[str, str], str] | None = None
        self._instruments: dict[int, Instrument] | None = None
        self._names: dict[int, str] = {}

    def name(self, instrument: Instrument) -> str:
        """El del catálogo si la compañía está en él; el del bróker suele venir en mayúsculas."""
        if instrument.id not in self._names:
            chosen = instrument.company_key
            company = companies.catalog().get(chosen) if chosen else companies.match(instrument)
            self._names[instrument.id] = (
                company.name if company else instrument.name or instrument.symbol
            )
        return self._names[instrument.id]

    def _own(self, number: str) -> Instrument | None:
        if self._instruments is None:
            query = select(Instrument).where(Instrument.user_id == self._user.id)
            self._instruments = {i.id: i for i in self._session.scalars(query)}
        return self._instruments.get(int(number)) if number.isdecimal() else None

    def place(self, market: str, symbol: str) -> str:
        if market in ONLY:
            return ONLY[market]
        if self._places is None:
            self._places = self._read()
        return self._places.get((market, companies.ticker(symbol))) or country(market)

    def _read(self) -> dict[tuple[str, str], str]:
        # En la lista de EE. UU. no se distingue NYSE de NASDAQ: solo sirve la de Canadá.
        codes = [e.code for e in symbols.EXCHANGES.values() if e.market == "CA"]
        wanted = {s for c in companies.catalog().values() for m, s in c.listings if m == "CA"}
        found: dict[str, set[str]] = defaultdict(set)
        rows = self._session.execute(select(Symbol.symbol, Symbol.code).where(
            Symbol.code.in_(codes), Symbol.symbol.in_(wanted)
        ))
        for symbol, code in rows:
            found[symbol].add(symbols.EXCHANGES[code].name)
        # El mismo símbolo en dos bolsas canadienses puede ser de dos compañías: no se adivina.
        return {("CA", s): next(iter(names)) for s, names in found.items() if len(names) == 1}

    def all(self, listings: Iterable[tuple[str, str]]) -> str:
        return ", ".join(join(s, self.place(m, s)) for m, s in listings)

    def traded(
        self, listings: Iterable[tuple[str, str]], instrument: Instrument | None = None,
    ) -> list[tuple[str, str]]:
        """Bolsa y símbolo de donde se sabe en qué bolsa cotiza, primero la del valor propio."""
        out = [(self.place(m, s), s, m) for m, s in listings]
        if instrument is not None:
            out.insert(0, (
                place(instrument), instrument.symbol, companies.market(instrument) or ""))
        return [(where, s) for where, s, m in out if where and where != country(m)]

    def of(self, key: str, market: str = "") -> str:
        """El primero de una compañía, o el de `market`. Vacío si no se conoce."""
        if key.startswith("valor:"):
            instrument = self._own(key.removeprefix("valor:"))
            return own(instrument) if instrument else ""
        if key.startswith("libre:"):
            _, where, symbol = key.split(":", 2)
            return join(symbol, self.place(where, symbol))
        company = companies.catalog().get(key)
        listings = company.listings if company else ()
        pair = next((x for x in listings if x[0] == market), None) or next(iter(listings), None)
        return join(pair[1], self.place(*pair)) if pair else ""
