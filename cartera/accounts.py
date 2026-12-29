"""Caja, ritmo de gasto y acciones de una compañía, a partir de las cuentas que publica la SEC.

Lee el formato «companyfacts»: cada dato lleva una etiqueta estándar, sus fechas y el documento del
que sale. Aquí no hay conexiones: las hace `sec`.
"""

from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from .models import SecAccounts

# En cada lista, la primera etiqueta es la preferida.
CASH = (
    ("us-gaap", "CashAndCashEquivalentsAtCarryingValue"), ("us-gaap", "Cash"),
    ("ifrs-full", "CashAndCashEquivalents"), ("ifrs-full", "Cash"),
)
# Dinero colocado a corto plazo. Son maneras de llamar a lo mismo: no se suman.
INVESTMENTS = (
    ("us-gaap", "ShortTermInvestments"), ("us-gaap", "MarketableSecuritiesCurrent"),
    ("us-gaap", "AvailableForSaleSecuritiesDebtSecuritiesCurrent"),
    ("ifrs-full", "CurrentInvestments"),
    ("ifrs-full", "ShorttermDepositsNotClassifiedAsCashEquivalents"),
)
OPERATING = (
    ("us-gaap", "NetCashProvidedByUsedInOperatingActivities"),
    ("us-gaap", "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations"),
    ("ifrs-full", "CashFlowsFromUsedInOperatingActivities"),
    ("ifrs-full", "CashFlowsFromUsedInOperatingActivitiesContinuingOperations"),
)
# Cada grupo es una partida distinta y se suman; dentro de un grupo, son la misma con otro nombre.
INVESTED = (
    (("us-gaap", "PaymentsToAcquirePropertyPlantAndEquipment"),
     ("us-gaap", "PaymentsToAcquireProductiveAssets"),
     ("us-gaap", "PaymentsToAcquireMiningAssets"),
     ("ifrs-full", "PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities")),
    (("ifrs-full", "PurchaseOfExplorationAndEvaluationAssets"),),
    (("ifrs-full", "PurchaseOfMiningAssets"),),
)
SHARES = (
    ("dei", "EntityCommonStockSharesOutstanding"), ("us-gaap", "CommonStockSharesOutstanding"),
    ("ifrs-full", "NumberOfSharesOutstanding"),
)
LIMIT = Decimal(10) ** 15
SPLIT = 3  # tantas veces más acciones suele ser un desdoblamiento


@dataclass(frozen=True)
class Fact:
    value: Decimal
    end: date
    filed: date
    unit: str
    accession: str
    start: date | None = None
    rank: int = 0  # menor cuanto más arriba está su etiqueta en la lista

    @property
    def days(self) -> int:
        return (self.end - self.start).days + 1 if self.start else 0


def _facts(data: dict, tags: Iterable[tuple[str, str]]) -> Iterator[Fact]:
    for rank, (taxonomy, tag) in enumerate(tags):
        units = data["facts"].get(taxonomy, {}).get(tag, {}).get("units", {})
        for unit, rows in units.items():
            for row in rows:
                value = Decimal(str(row["val"]))
                end, filed = date.fromisoformat(row["end"]), date.fromisoformat(row["filed"])
                # Hay fechas mal escritas en los originales, como un 2033.
                if value.is_finite() and abs(value) < LIMIT and end <= filed:
                    yield Fact(
                        value, end, filed, unit, str(row["accn"])[:20],
                        date.fromisoformat(row["start"]) if row.get("start") else None, rank,
                    )


def _latest(facts: Iterable[Fact]) -> Fact | None:
    """El de fecha más reciente y, si se corrigió, la corrección."""
    return max(facts, key=lambda f: (f.end, -f.rank, f.filed), default=None)


def read(data: dict) -> dict:
    """Lo que se guarda en `SecAccounts`. Vacío lo que falta."""
    out: dict = {}
    cash = _latest(f for f in _facts(data, CASH) if len(f.unit) == 3 and f.value >= 0)
    if cash:
        out |= {"cash": cash.value, "cash_on": cash.end, "currency": cash.unit,
                "accession": cash.accession}
        short = [f.value for f in _facts(data, INVESTMENTS)
                 if (f.end, f.unit) == (cash.end, cash.unit) and f.value > 0]
        out["investments"] = max(short, default=Decimal(0))
        # El periodo más largo que acaba ese día: un trimestre suelto engaña más.
        flow = max(
            (f for f in _facts(data, OPERATING)
             if f.end == cash.end and f.unit == cash.unit and 80 <= f.days <= 480),
            key=lambda f: (f.days, -f.rank, f.filed), default=None,
        )
        if flow:
            same = (flow.start, flow.end, flow.unit)
            spent = [
                abs(found.value) for group in INVESTED
                if (found := _latest(
                    f for f in _facts(data, group) if (f.start, f.end, f.unit) == same
                ))
            ]
            out |= {"pace": round((flow.value - sum(spent)) * 365 / flow.days),
                    "invested": bool(spent)}
    counts = [f for f in _facts(data, SHARES) if f.unit == "shares" and f.value > 0]
    shares = _latest(counts)
    if shares:
        out |= {"shares": shares.value, "shares_on": shares.end}
        before = _latest(
            f for f in counts
            if timedelta(days=300) <= shares.end - f.end <= timedelta(days=430)
        )
        if before:
            out |= {"shares_before": before.value, "shares_before_on": before.end}
    return out


def liquid(a: SecAccounts) -> Decimal | None:
    """El dinero disponible: caja y colocado a corto plazo."""
    return None if a.cash is None else a.cash + (a.investments or 0)


def growth(a: SecAccounts) -> Decimal | None:
    """Cuánto ha crecido en un año su número de acciones, en tanto por uno."""
    return a.shares / a.shares_before - 1 if a.shares and a.shares_before else None


def regrouped(grown: Decimal) -> bool:
    """Un cambio así de grande suele ser un desdoblamiento, una agrupación o una fusión."""
    return grown >= SPLIT - 1 or grown <= Decimal("-0.5")
