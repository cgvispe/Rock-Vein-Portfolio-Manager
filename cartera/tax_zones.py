"""Zonas fiscales de España: en qué se separa cada una del IRPF de territorio común.

Navarra y los tres territorios vascos tienen su propio impuesto. Las fuentes de cada cifra y lo que
es interpretación están en docs/fiscalidad.md. Lo que no figura aquí no está comprobado.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from decimal import Decimal

ZERO = Decimal(0)
Brackets = list[tuple[Decimal | None, Decimal]]


def _scale(*steps: tuple[int | None, str]) -> Brackets:
    return [(None if top is None else Decimal(top), Decimal(rate) / 100) for top, rate in steps]


COMMON_SCALE = _scale((6_000, "19"), (50_000, "21"), (200_000, "23"), (300_000, "27"), (None, "30"))
NAVARRE_SCALE = _scale(
    (6_000, "20"), (10_000, "22"), (15_000, "24"), (200_000, "26"), (300_000, "27"), (None, "28"),
)
BASQUE_SCALE_2025 = _scale(
    (2_500, "20"), (10_000, "21"), (15_000, "22"), (30_000, "23"), (None, "25"),
)
BASQUE_SCALE = _scale(
    (7_500, "19"), (15_000, "20"), (30_000, "22"), (50_000, "24"), (90_000, "25.5"),
    (120_000, "26"), (240_000, "26.5"), (300_000, "27"), (None, "28"),
)

FIRST_PURCHASE = 1994  # «1994 y anteriores»


def _coefficients(sold: int, thousandths: str) -> dict[int, Decimal]:
    values = [Decimal(x) / 1000 for x in thousandths.split()]
    assert len(values) == sold - FIRST_PURCHASE + 1
    return dict(enumerate(values, FIRST_PURCHASE))


# Por año de venta, y dentro por año de compra. Los tres territorios publican los mismos.
BASQUE_UPDATES = {year: _coefficients(year, values) for year, values in {
    2021: "1645 1747 1682 1645 1608 1564 1511 1455 1404 1365 1325 1283 1240 1206 1159 1155 1136 "
          "1102 1077 1060 1059 1059 1059 1038 1022 1012 1012 1000",
    2022: "1700 1805 1739 1700 1662 1617 1562 1504 1451 1411 1370 1326 1282 1247 1198 1194 1174 "
          "1139 1113 1096 1094 1094 1094 1073 1056 1046 1046 1020 1000",
    2023: "1908 2026 1952 1908 1866 1815 1753 1688 1628 1584 1537 1488 1439 1399 1344 1340 1318 "
          "1279 1250 1230 1228 1228 1228 1204 1185 1174 1174 1139 1048 1000",
    2024: "1945 2066 1989 1945 1902 1850 1787 1721 1660 1614 1567 1517 1467 1426 1370 1366 1344 "
          "1303 1274 1254 1252 1252 1252 1228 1208 1197 1197 1161 1074 1036 1000",
    2025: "1969 2091 2014 1969 1925 1873 1809 1742 1680 1634 1586 1536 1485 1444 1387 1383 1360 "
          "1319 1290 1270 1268 1268 1267 1243 1223 1212 1212 1175 1088 1050 1018 1000",
    2026: "2030 2156 2076 2030 1985 1931 1866 1796 1732 1685 1635 1583 1531 1489 1430 1426 1402 "
          "1360 1330 1309 1307 1307 1307 1281 1261 1249 1249 1212 1121 1082 1050 1020 1000",
}.items()}


@dataclass(frozen=True)
class Zone:
    key: str
    name: str
    law: str
    scales: Sequence[tuple[int, Brackets]]  # desde qué año, de más reciente a más antigua
    cross: Decimal = Decimal("0.25")  # parte de dividendos e intereses que rebajan las pérdidas
    exempt_dividends: Decimal = ZERO  # al año
    updates: dict[int, dict[int, Decimal]] | None = None
    notes: tuple[str, ...] = field(default=())

    @property
    def common(self) -> bool:
        return self.key == COMMON

    def scale(self, year: int) -> Brackets | None:
        return next((s for since, s in self.scales if year >= since), None)

    def update(self, bought: int, sold: int) -> Decimal | None:
        """Por cuánto se multiplica el coste. None si no se conoce la tabla de ese año."""
        if self.updates is None:
            return Decimal(1)
        table = self.updates.get(sold)
        return None if table is None else table.get(max(bought, FIRST_PURCHASE))


COMMON = "comun"
NAVARRE_NOTES = (
    "Si todas tus ventas del año no pasan de 3.000 €, la ganancia puede quedar exenta en Navarra. "
    "Aquí no se descuenta.",
)
BASQUE_NOTES = (
    "Los primeros 1.500 € de dividendos al año están exentos. No vale para los fondos, ni si "
    "compraste en los dos meses anteriores al cobro y vendiste en los dos siguientes: la "
    "aplicación no lo comprueba.",
    "Si vendes acciones cotizadas por menos de 10.000 € en el año, puede que te convenga elegir el "
    "gravamen especial del 3 % de lo vendido. Aquí no se calcula.",
)


def _basque(key: str, name: str, law: str) -> Zone:
    return Zone(
        key, name, law, ((2026, BASQUE_SCALE), (2025, BASQUE_SCALE_2025)), cross=ZERO,
        exempt_dividends=Decimal(1_500), updates=BASQUE_UPDATES, notes=BASQUE_NOTES,
    )


ZONES = {z.key: z for z in (
    Zone(COMMON, "Territorio común", "Ley 35/2006", ((2025, COMMON_SCALE),)),
    Zone("navarra", "Navarra", "Decreto Foral Legislativo 4/2008", ((2025, NAVARRE_SCALE),),
         notes=NAVARRE_NOTES),
    _basque("alava", "Álava", "Norma Foral 33/2013"),
    _basque("bizkaia", "Bizkaia", "Norma Foral 13/2013"),
    _basque("gipuzkoa", "Gipuzkoa", "Norma Foral 3/2014"),
)}
