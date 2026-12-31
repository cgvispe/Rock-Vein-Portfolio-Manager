"""Fondos cotizados en EE. UU. que sirven para seguir en directo metales, energía y bolsas.

Es una lista fija, igual para todos. El precio de un fondo no es el del metal ni el del índice: lo
que vale para seguirlos es cuánto cambia en el día.
"""

from dataclasses import dataclass

PREFIX = "fondo:"  # para no confundirlos con la clave de una compañía


@dataclass(frozen=True)
class Fund:
    symbol: str
    group: str
    name: str  # qué sigue
    note: str = ""

    @property
    def key(self) -> str:
        return PREFIX + self.symbol


METALS, ENERGY, MINERS, STOCKS = "Fondos de metales", "Energía", "Mineras", "Bolsas y dólar"
FUTURES = "Con contratos de futuros"
FUNDS = {f.key: f for f in (
    Fund("GLD", METALS, "Oro", "Guarda lingotes"),
    Fund("SLV", METALS, "Plata", "Guarda lingotes"),
    Fund("PPLT", METALS, "Platino", "Guarda lingotes"),
    Fund("CPER", METALS, "Cobre", FUTURES),
    Fund("USO", ENERGY, "Petróleo WTI", FUTURES),
    Fund("BNO", ENERGY, "Petróleo Brent", FUTURES),
    Fund("UNG", ENERGY, "Gas de EE. UU.", FUTURES),
    Fund("GDX", MINERS, "Mineras de oro", "Las grandes"),
    Fund("GDXJ", MINERS, "Mineras de oro pequeñas"),
    Fund("SIL", MINERS, "Mineras de plata"),
    Fund("COPX", MINERS, "Mineras de cobre"),
    Fund("URA", MINERS, "Uranio", "Compañías del sector"),
    Fund("LIT", MINERS, "Litio y baterías", "Compañías del sector"),
    Fund("REMX", MINERS, "Tierras raras", "Compañías del sector"),
    Fund("SPY", STOCKS, "Bolsa de EE. UU."),
    Fund("EWC", STOCKS, "Bolsa de Canadá", "En dólares de EE. UU."),
    Fund("EWA", STOCKS, "Bolsa de Australia", "En dólares de EE. UU."),
    Fund("EWU", STOCKS, "Bolsa del Reino Unido", "En dólares de EE. UU."),
    Fund("UUP", STOCKS, "Dólar", FUTURES),
)}
