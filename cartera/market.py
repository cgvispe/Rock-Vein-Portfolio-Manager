"""Pulso del mercado: qué indicadores hay, qué significan y cómo están.

Los datos son públicos e iguales para todos los usuarios. Los descarga `market_sources` durante la
actualización; la pantalla solo lee lo guardado, así que abrirla no espera a nadie.
"""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import fx
from . import technical as ta
from .models import FxRate, Instrument, MarketPoint
from .panel import Book, Position

# Dos años de medias de 200 sesiones y tres de gráfica.
HISTORY = timedelta(days=4 * 366)
CHART = timedelta(days=3 * 366)
# Un dato más viejo que esto se avisa: la fuente o la actualización ha fallado.
# La Reserva Federal publica los lunes los datos de la semana anterior.
STALE = {ta.DAILY: 14, ta.MONTHLY: 100}
OUNCE = 31.1034768  # gramos

METALS, ENERGY, MONEY, CURRENCIES, STOCKS = (
    "Metales", "Energía", "Dólar y tipos", "Divisas mineras", "Bolsas",
)
GROUPS = {
    METALS: "Es lo que venden las mineras: si el metal sube, cada tonelada u onza deja más margen.",
    ENERGY: "Mover roca gasta mucho gasóleo y electricidad: si suben, la mina gana menos. Para las "
            "petroleras es al revés, porque es lo que venden.",
    MONEY: "Los metales se pagan en dólares y no dan intereses. Un dólar fuerte o unos tipos altos "
           "suelen restarles atractivo.",
    CURRENCIES: "Una mina cobra en dólares y paga sueldos y energía en la moneda local. Si esa "
                "moneda baja, sus costes bajan.",
    STOCKS: "Cuando las bolsas suben hay más apetito por el riesgo, y a las mineras pequeñas les "
            "cuesta menos conseguir dinero.",
}
ECB, NBP, TREASURY, FED, WORLD_BANK, OECD = (
    "Banco Central Europeo", "Banco Nacional de Polonia y Banco Central Europeo",
    "Tesoro de EE. UU.", "Reserva Federal de EE. UU.", "Banco Mundial", "OCDE",
)


@dataclass(frozen=True)
class Series:
    key: str
    group: str
    name: str
    unit: str
    decimals: int
    source: str
    good: int  # 1 si subir favorece a las mineras, −1 si las perjudica
    about: str
    freq: ta.Frequency = ta.DAILY
    points: bool = False  # tipos de interés: se comparan en puntos


def _currency(code: str, name: str, about: str) -> Series:
    return Series(code.lower(), CURRENCIES, name, "USD", 4, ECB, -1, about)


SERIES = {s.key: s for s in (
    Series("oro", METALS, "Oro", "USD/oz", 0, NBP, 1,
           "Precio de la onza. Manda en las mineras de oro y arrastra a las de plata. Sale del "
           "precio diario en eslotis del banco central polaco, pasado a dólares; sigue la "
           "referencia de Londres con un día de retraso."),
    Series("plata", METALS, "Plata", "USD/oz", 2, WORLD_BANK, 1,
           "Mitad metal precioso, mitad industrial: suele seguir al oro, pero con más fuerza.",
           ta.MONTHLY),
    Series("cobre", METALS, "Cobre", "USD/t", 0, WORLD_BANK, 1,
           "Se usa en cables, motores y obra: sube cuando se espera más actividad económica.",
           ta.MONTHLY),
    Series("platino", METALS, "Platino", "USD/oz", 0, WORLD_BANK, 1,
           "Lo compran sobre todo la automoción y la joyería.", ta.MONTHLY),
    Series("niquel", METALS, "Níquel", "USD/t", 0, WORLD_BANK, 1,
           "Va al acero inoxidable y a parte de las baterías.", ta.MONTHLY),
    Series("estano", METALS, "Estaño", "USD/t", 0, WORLD_BANK, 1,
           "Es la soldadura de la electrónica. Mercado pequeño, con movimientos bruscos.",
           ta.MONTHLY),
    Series("aluminio", METALS, "Aluminio", "USD/t", 0, WORLD_BANK, 1,
           "Va a coches, envases y obra. Producirlo gasta mucha electricidad.", ta.MONTHLY),
    Series("zinc", METALS, "Zinc", "USD/t", 0, WORLD_BANK, 1,
           "Protege el acero del óxido. Muchas minas de plata lo producen a la vez.", ta.MONTHLY),
    Series("plomo", METALS, "Plomo", "USD/t", 0, WORLD_BANK, 1,
           "Casi todo va a baterías de coche. Suele salir de las mismas minas que el zinc y la "
           "plata.", ta.MONTHLY),
    Series("hierro", METALS, "Mineral de hierro", "USD/t", 1, WORLD_BANK, 1,
           "Es la materia prima del acero, puesta en puerto chino. Depende sobre todo de China.",
           ta.MONTHLY),
    Series("brent", ENERGY, "Petróleo Brent", "USD/barril", 1, WORLD_BANK, -1,
           "La referencia mundial del petróleo. Marca el precio del gasóleo de los camiones y la "
           "maquinaria.", ta.MONTHLY),
    Series("gas_ue", ENERGY, "Gas en Europa", "USD/MMBtu", 1, WORLD_BANK, -1,
           "Precio del gas natural en Europa. Encarece la electricidad de minas y fundiciones "
           "europeas.", ta.MONTHLY),
    Series("gas_us", ENERGY, "Gas en EE. UU.", "USD/MMBtu", 2, WORLD_BANK, -1,
           "Precio del gas natural en Estados Unidos, casi siempre más barato que el europeo.",
           ta.MONTHLY),
    Series("carbon", ENERGY, "Carbón australiano", "USD/t", 1, WORLD_BANK, -1,
           "Carbón para centrales eléctricas, no el del acero. Encarece la luz de muchas minas; a "
           "quien lo produce le favorece.", ta.MONTHLY),
    Series("dolar", MONEY, "Dólar", "", 2, FED, -1,
           "El dólar frente a las monedas de los países con los que más comercia EE. UU. Si sube, "
           "los metales se encarecen para quien compra en otra moneda."),
    Series("real10", MONEY, "Tipo real a 10 años", "%", 2, TREASURY, -1,
           "Lo que paga la deuda de EE. UU. por encima de la inflación. Es el gran rival del oro: "
           "si sube, tener oro, que no da intereses, sale más caro.", points=True),
    Series("tipo10", MONEY, "Tipo a 10 años", "%", 2, TREASURY, -1,
           "El interés de la deuda de EE. UU. a 10 años. Encarece la financiación de las minas en "
           "construcción y resta valor a los beneficios lejanos.", points=True),
    _currency("CAD", "Dólar canadiense", "Dólares de EE. UU. por cada dólar canadiense. Afecta a "
              "las minas de Canadá."),
    _currency("AUD", "Dólar australiano", "Dólares de EE. UU. por cada dólar australiano. Afecta "
              "a las minas de Australia."),
    _currency("MXN", "Peso mexicano", "Dólares por cada peso. México es el primer productor de "
              "plata."),
    _currency("BRL", "Real brasileño", "Dólares por cada real. Afecta a las minas de Brasil."),
    _currency("ZAR", "Rand sudafricano", "Dólares por cada rand. Afecta a las minas de oro y "
              "platino de Sudáfrica."),
    *(Series(f"bolsa_{code}", STOCKS, name, "", 1, OECD, 1,
             f"{about} Índice que vale 100 en la media de 2015.", ta.MONTHLY)
      for code, name, about in (
          ("ca", "Bolsa de Canadá", "La bolsa con más mineras del mundo."),
          ("us", "Bolsa de EE. UU.", "Marca el ánimo del resto de bolsas."),
          ("au", "Bolsa de Australia", "Con mucho peso de las grandes mineras."),
          ("gb", "Bolsa del Reino Unido", "Donde cotizan varias de las mayores mineras."),
      )),
)}


@dataclass
class Indicator:
    series: Series
    reading: ta.Reading
    chart: list[list]  # día, valor, media corta y media larga
    stale: bool

    @property
    def wind(self) -> int | None:
        """1 si favorece a las mineras, −1 si las perjudica, 0 si no hay tendencia clara."""
        way = {ta.UP: 1, ta.DOWN: -1, ta.FLAT: 0}.get(self.reading.trend or "")
        return None if way is None else way * self.series.good


def _fx(session: Session, currencies: set[str], since: date) -> dict[str, dict[date, float]]:
    out: dict[str, dict[date, float]] = defaultdict(dict)
    for currency, day, per_eur in session.execute(
        select(FxRate.currency, FxRate.rate_date, FxRate.per_eur)
        .where(FxRate.currency.in_(currencies), FxRate.rate_date >= since)
        .order_by(FxRate.rate_date)
    ):
        out[currency][day] = float(per_eur)
    return out


def indicators(session: Session, today: date) -> list[Indicator]:
    """Los indicadores que tienen datos, en el orden de la pantalla."""
    since = today - HISTORY
    stored: dict[str, ta.Points] = defaultdict(list)
    for key, day, value in session.execute(
        select(MarketPoint.series, MarketPoint.day, MarketPoint.value)
        .where(MarketPoint.day >= since).order_by(MarketPoint.day)
    ):
        stored[key].append((day, value))
    codes = {k.upper(): k for k, s in SERIES.items() if s.group == CURRENCIES}
    rates = _fx(session, {"USD", "PLN", *codes}, since)
    zloty = {d: rates["PLN"][d] / usd for d, usd in rates["USD"].items() if d in rates["PLN"]}
    # Se guarda como se publica, en eslotis por gramo.
    stored["oro"] = [(d, v * OUNCE / zloty[d]) for d, v in stored["oro"] if d in zloty]
    for code, key in codes.items():
        stored[key] = [
            (day, rates["USD"][day] / per_eur)
            for day, per_eur in rates[code].items() if day in rates["USD"]
        ]
    out = []
    for key, series in SERIES.items():
        reading = ta.read(stored[key], series.freq, series.points)
        if reading:
            out.append(Indicator(
                series, reading, ta.chart(stored[key], series.freq, today - CHART),
                (today - reading.day).days > STALE[series.freq],
            ))
    return out


@dataclass(frozen=True)
class Spot:
    """Último precio publicado, en la unidad de las valoraciones."""

    name: str
    price: Decimal
    unit: str
    day: date
    source: str

    @property
    def daily(self) -> bool:
        return self.source == NBP


POUNDS = Decimal("2204.6226")  # en una tonelada
SPOTS = {  # nombre, unidad y cuántas hay en la que se publica
    "oro": ("Oro", "USD por onza", Decimal(1)), "plata": ("Plata", "USD por onza", Decimal(1)),
    "platino": ("Platino", "USD por onza", Decimal(1)),
    "cobre": ("Cobre", "USD por libra", POUNDS), "niquel": ("Níquel", "USD por libra", POUNDS),
    "estano": ("Estaño", "USD por libra", POUNDS),
    "brent": ("Petróleo Brent", "USD por barril", Decimal(1)),
    # Un millar de pies cúbicos lleva, más o menos, un millón de BTU.
    "gas_ue": ("Gas en Europa", "USD por millar de pies cúbicos", Decimal(1)),
    "gas_us": ("Gas en EE. UU.", "USD por millar de pies cúbicos", Decimal(1)),
}


def spots(session: Session, today: date) -> dict[str, Spot]:
    """Precios de hoy, o los del último mes publicado. Los demasiado viejos no salen."""
    out = {}
    for key, (name, unit, size) in SPOTS.items():
        point = session.scalar(
            select(MarketPoint).where(MarketPoint.series == key, MarketPoint.day <= today)
            .order_by(MarketPoint.day.desc()).limit(1)
        )
        daily = key == "oro"
        if point is None or (today - point.day).days > STALE[ta.DAILY if daily else ta.MONTHLY]:
            continue
        price = Decimal(str(point.value)) / size
        if daily:  # se guarda como se publica, en eslotis por gramo
            zloty = fx.rate(session, "PLN", "USD", point.day)
            if zloty is None:
                continue
            price *= zloty * Decimal(str(OUNCE))
        out[key] = Spot(name, price, unit, point.day, NBP if daily else WORLD_BANK)
    return out


@dataclass
class Group:
    name: str
    about: str
    items: list[Indicator]

    @property
    def good(self) -> int:
        return sum(x.wind == 1 for x in self.items)

    @property
    def bad(self) -> int:
        return sum(x.wind == -1 for x in self.items)

    @property
    def wind(self) -> int:
        """A dónde apunta más de la mitad del grupo."""
        half = len(self.items) / 2
        return 1 if self.good > half else -1 if self.bad > half else 0


def groups(items: list[Indicator]) -> list[Group]:
    out = [Group(k, v, [x for x in items if x.series.group == k]) for k, v in GROUPS.items()]
    return [g for g in out if g.items]


def missing(items: list[Indicator]) -> list[str]:
    have = {x.series.key for x in items}
    return [s.name for s in SERIES.values() if s.key not in have]


def payload(items: list[Indicator]) -> dict:
    return {
        x.series.key: {
            "name": x.series.name, "unit": x.series.unit, "decimals": x.series.decimals,
            "means": [
                f"{n} {x.series.freq.unit}" for n in (x.series.freq.short, x.series.freq.long)
            ],
            "points": x.chart,
        }
        for x in items
    }


@dataclass
class Own:
    """Tendencia de un valor de la cartera."""

    position: Position
    reading: ta.Reading


def prices(book: Book, instrument: Instrument) -> ta.Points:
    return [(day, float(price)) for day, price in book.series(instrument.id)]


def own(book: Book, held: list[Position]) -> list[Own]:
    return [
        Own(p, reading) for p in held
        if p.instrument.asset_class == "STK"
        and (reading := ta.read(prices(book, p.instrument)))
    ]
