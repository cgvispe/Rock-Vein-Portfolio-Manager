"""Informe de un ejercicio para el gestor: el mismo contenido en pantalla y en Excel."""

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal

from . import xlsx
from .models import Entry, Instrument
from .tax import Report, is_commission
from .tax_es import ZERO, Lot, Sale
from .tax_zones import Zone
from .xlsx import DAY, HEADER, MONEY, QUANTITY, RATE, TITLE, TOTAL, WRAP, Cell, Formula, Sheet

CRITERIA = [
    ("Orden de venta", "FIFO por ISIN, con todas las cuentas juntas. Comisiones y tasas incluidas.",
     "Art. 37.2 LIRPF."),
    ("Divisa en acciones", "La ganancia se calcula en la divisa y se pasa a euros al cambio del "
     "BCE del día de la venta. El detalle incluye también el resultado convirtiendo compra y venta "
     "cada una a su día.", "DGT V0282-22 y V1740-17."),
    ("Divisa en fondos", "Compra y venta se convierten cada una al cambio de su día.",
     "DGT V0775-21."),
    ("Recompra, EE. UU.", "Dos meses antes o después de la venta.", "DGT V0778-25."),
    ("Recompra, Australia", "Dos meses. Interpretación: no se ha localizado ninguna consulta.",
     "Decisión (UE) 2017/2318."),
    ("Recompra, Canadá y Reino Unido", "Un año. Interpretación prudente: no se ha localizado "
     "ninguna consulta.", "Art. 33.5.g LIRPF."),
    ("Pérdidas aplazadas", "Se recuperan con ventas sin nueva recompra, por orden de antigüedad.",
     "Art. 33.5 LIRPF, DGT V0248-18."),
    ("Ejercicio de la venta", "El de la fecha de liquidación, que es estimada. Interpretación.",
     "DGT V5289-26, conocida por una fuente secundaria."),
    ("Compensación", "Saldo negativo de ventas contra dividendos e intereses hasta el 25 %; el "
     "resto, en los cuatro años siguientes.", "Art. 49 LIRPF."),
]
NOT_INCLUDED = [
    "Ganancias o pérdidas por cambiar a euros las divisas cobradas.",
    "Deducción por doble imposición: se dan los importes retenidos, no la deducción.",
    "Otras rentas, mínimo personal y pérdidas pendientes que no salgan de estas operaciones.",
    "Derivados y bonos.",
]


# En una zona foral no rige la Ley del IRPF, aunque estas reglas dicen lo mismo.
STATE_LAW = {
    "Orden de venta": "", "Recompra, Canadá y Reino Unido": "",
    "Pérdidas aplazadas": "DGT V0248-18.",
}


def criteria(zone: Zone) -> list[tuple[str, str, str]]:
    if zone.common:
        return CRITERIA
    rows = []
    for rule, text, basis in CRITERIA:
        if rule in STATE_LAW:
            basis = f"{zone.law}. {STATE_LAW[rule]}".strip()
        if rule == "Compensación":
            basis = f"{zone.law}, art. {'66' if zone.updates else '54'}."
            if not zone.cross:
                text = ("Las pérdidas de ventas solo se compensan con ganancias de ventas, del año "
                        "o de los cuatro siguientes. No restan de dividendos ni de intereses.")
        rows.append((rule, text, basis))
    if zone.updates:
        rows.append((
            "Coste actualizado", "El coste se multiplica por el coeficiente del año de compra para "
            "el año de venta. Aplicarlo en la divisa original es una interpretación.",
            f"{zone.law}, art. 45.2, y coeficientes de cada año.",
        ))
        rows.append((
            "Dividendos exentos", "Los primeros 1.500 € al año, sin contar fondos. No se comprueba "
            "si se compró y se vendió cerca del cobro.", f"{zone.law}, art. 9.24.",
        ))
    rows.append((
        "Consultas de la DGT", "Son criterios estatales y no vinculan a la hacienda foral. Se "
        "siguen a falta de uno propio localizado.", "Interpretación.",
    ))
    return rows


@dataclass
class SaleRow:
    sale: Sale
    instrument: Instrument
    published: Decimal | None  # unidades de divisa por euro, como las publica el BCE


@dataclass
class LotRow:
    sale: Sale
    lot: Lot
    published: Decimal | None

    @property
    def eur(self) -> Decimal | None:
        if self.lot.cost is None or self.published is None:
            return None
        return self.lot.cost / self.published


@dataclass
class IssuerRow:
    symbol: str
    name: str
    isin: str
    proceeds: Decimal = ZERO
    cost: Decimal = ZERO
    gain: Decimal = ZERO
    blocked: Decimal = ZERO
    released: Decimal = ZERO

    @property
    def counted(self) -> Decimal:
        return self.gain - self.blocked + self.released


@dataclass
class IncomeRow:
    entry: Entry
    label: str
    country: str
    published: Decimal | None

    @property
    def eur(self) -> Decimal | None:
        return None if self.published is None else self.entry.amount / self.published


@dataclass
class CountryRow:
    country: str
    gross: Decimal = ZERO
    withheld: Decimal = ZERO


@dataclass
class AdviserReport:
    made: datetime
    provisional: bool
    tax: Report
    accounts: list[str]
    sales: list[SaleRow] = field(default_factory=list)
    lots: list[LotRow] = field(default_factory=list)
    issuers: list[IssuerRow] = field(default_factory=list)
    income: list[IncomeRow] = field(default_factory=list)
    costs: list[IncomeRow] = field(default_factory=list)
    countries: list[CountryRow] = field(default_factory=list)
    deferred: list[tuple[str, Decimal]] = field(default_factory=list)
    criteria: list[tuple[str, str, str]] = field(default_factory=lambda: CRITERIA)
    not_included: list[str] = field(default_factory=lambda: NOT_INCLUDED)

    @property
    def place(self) -> str:
        zone = self.tax.zone
        return "España, territorio común" if zone.common else f"{zone.name} (norma foral)"

    @property
    def year(self) -> int:
        return self.tax.year


def build(report: Report, now: datetime) -> AdviserReport:
    year = report.year
    out = AdviserReport(
        now, year >= now.year, report,
        sorted({e.account.name for e in report.entries if e.trade_date.year <= year}),
        criteria=criteria(report.zone), not_included=[*NOT_INCLUDED, *report.zone.notes],
    )

    def published(currency: str, on: date) -> Decimal | None:
        rate = report.rate(currency, "EUR", on)
        return round(1 / rate, 6) if rate else None

    issuers: dict[int, IssuerRow] = {}
    for g in report.groups:
        by_symbol = {i.symbol: i for i in g.instruments}
        pending = ZERO
        for s in g.result.sales:
            if s.year <= year:
                pending = s.pending_after
            if s.year != year:
                continue
            inst = by_symbol[s.symbol]
            out.sales.append(SaleRow(s, inst, published(s.currency, s.day)))
            if s.gain is None or s.proceeds is None or s.cost is None:
                continue
            out.lots += [LotRow(s, lot, published(lot.currency, lot.day)) for lot in s.used]
            row = issuers.setdefault(g.id, IssuerRow(inst.symbol, inst.name, inst.isin or ""))
            row.proceeds += s.proceeds
            row.cost += s.cost
            row.gain += s.gain
            row.blocked += s.blocked
            row.released += s.released
        if pending < 0:
            out.deferred.append((g.symbol, pending))
    out.sales.sort(key=lambda r: (r.sale.day, r.sale.symbol))
    out.lots.sort(key=lambda r: (r.sale.day, r.sale.symbol, r.lot.day))
    out.issuers = sorted(issuers.values(), key=lambda r: r.symbol)

    countries: dict[str, CountryRow] = defaultdict(lambda: CountryRow(""))
    for e in report.entries:
        if e.trade_date.year != year or is_commission(e):
            continue
        # El prefijo del ISIN es el país del emisor, que suele ser el que retiene.
        country = (e.instrument.isin or "")[:2] if e.instrument else ""
        row_in = IncomeRow(e, "", country, published(e.currency, e.trade_date))
        if e.kind == "dividend":
            row_in.label = "Dividendo"
        elif e.kind == "withholding":
            row_in.label = "Retención"
        elif e.kind == "interest":
            row_in.label = "Intereses cobrados" if e.amount > 0 else "Intereses pagados"
        elif e.kind == "fee":
            row_in.label = "Gasto"
        else:
            continue
        if row_in.label in ("Intereses pagados", "Gasto"):
            out.costs.append(row_in)
            continue
        out.income.append(row_in)
        total = countries[country or "Sin ISIN"]
        total.country = country or "Sin ISIN"
        if e.kind == "withholding":
            total.withheld -= row_in.eur or ZERO
        else:
            total.gross += row_in.eur or ZERO
    out.countries = sorted(countries.values(), key=lambda c: c.country)
    return out


# --- Excel ------------------------------------------------------------------------------------


def _heads(*names: str) -> list[Cell]:
    return [Cell(n, HEADER) for n in names]


def _money(value: Decimal | None) -> Cell:
    return Cell(value, MONEY)


def _to_eur(amount: str, published: str, value: Decimal | None) -> Cell:
    return Cell(None if value is None else Formula(f"{amount}/{published}", value), MONEY)


def _total(
    label: str, first: int, last: int, columns: dict[int, Decimal], width: int
) -> list[Cell]:
    row = [Cell(None) for _ in range(width)]
    row[0] = Cell(label, TOTAL)
    for index, value in columns.items():
        name = xlsx.column(index)
        row[index] = Cell(Formula(f"SUM({name}{first}:{name}{last})", value), TOTAL)
    return row


def _sum(values: list[Decimal | None]) -> Decimal:
    return sum((v for v in values if v is not None), ZERO)


def _summary(r: AdviserReport) -> Sheet:
    t = r.tax.tax
    sheet = Sheet("Resumen", [58, 18, 60])
    rows = sheet.rows
    rows.append([Cell(f"Informe fiscal de {r.year}", TITLE)])
    rows.append([Cell(f"IRPF, {r.place}. Importes en euros.")])
    state = "Provisional: el ejercicio no ha terminado. " if r.provisional else ""
    rows.append([Cell(f"{state}Generado el {r.made:%d/%m/%Y a las %H:%M}.")])
    rows.append([Cell(f"Cuentas: {', '.join(r.accounts)}.")])
    rows.append([Cell("Estimación con las operaciones registradas. No es una declaración.")])
    if r.tax.unknown:
        rows.append([Cell(f"INCOMPLETO: {r.tax.unknown} ventas sin calcular. Ver la hoja Ventas.",
                          TOTAL)])
    rows.append([])
    rows.append(_heads("Concepto", "Importe", "Nota"))
    for label, value, note in (
        ("Ganancias y pérdidas que computan", t.gains, "Tras la regla de recompra"),
        ("Pérdidas de años anteriores aplicadas a ganancias", -t.carried, ""),
        ("Saldo de ganancias", t.gains_left, ""),
        ("Dividendos e intereses brutos", t.income, ""),
        *([("Dividendos exentos", -t.exempt, "Hasta 1.500 € al año")] if t.exempt else []),
        *([("Pérdidas aplicadas a dividendos e intereses", -t.crossed, "Límite del 25 %")]
          if t.zone.cross else []),
        ("Base del ahorro", t.base, ""),
        ("Cuota orientativa", t.tax,
         "Sin otras rentas ni deducciones" if t.tax is not None else "No calculada"),
        ("Retenciones soportadas", _sum([c.withheld for c in r.countries]),
         "Detalle en Dividendos"),
    ):
        rows.append([Cell(label), _money(value), Cell(note)])
    rows += [[], _heads("Pérdidas pendientes tras el ejercicio", "Importe", "Último ejercicio")]
    rows += [[Cell(f"De {c.year}"), _money(c.amount), Cell(c.expires)] for c in t.carries]
    rows.append([Cell("Según estas operaciones. Prevalecen las declaraciones presentadas.")])
    if r.deferred:
        rows += [[], _heads("Pérdidas aplazadas por recompra", "Importe", "")]
        rows += [[Cell(symbol), _money(loss)] for symbol, loss in r.deferred]
    return sheet


def _sales(r: AdviserReport) -> Sheet:
    names = (
        "Fecha de venta", "Liquidación estimada", "Valor", "Nombre", "ISIN", "Títulos", "Divisa",
        "Venta neta (divisa)", "Coste (divisa)", "Cambio BCE (divisa por €)", "Venta (€)",
        "Coste (€)", "Resultado (€)", "Aplazado por recompra (€)", "Recuperado (€)",
        "Computa (€)", "Resultado con cambio de cada día (€)", "Títulos recomprados",
        "Plazo de recompra (meses)", "Comisiones de la venta, ya restadas (divisa)",
        "Observaciones",
    )
    sheet = Sheet("Ventas", [12, 12, 10, 28, 15, 11, 8, *[14] * 10, 12, 12, 14, 44], frozen=1)
    heads = list(names)
    if r.tax.zone.updates:
        heads = [x.replace("Coste (", "Coste actualizado (") for x in names]
    sheet.rows.append(_heads(*heads))
    for n, row in enumerate(r.sales, 2):
        s, known = row.sale, row.sale.gain is not None
        notes = [s.problem or ""]
        if s.doubtful_year:
            notes.append("Se vendió y se liquidó en años distintos.")
        if not s.window.certain:
            notes.append("Plazo de recompra: interpretación.")
        # En fondos, el coste en euros sale de la hoja Compras, no del cambio de la venta.
        direct = (
            known and row.published is not None and s.native_cost is not None
            and s.cost is not None
            and abs(s.native_cost / row.published - s.cost) < Decimal("0.01")
        )
        values: list[Cell] = [
            Cell(s.day, DAY), Cell(s.settles, DAY), Cell(s.symbol), Cell(row.instrument.name),
            Cell(row.instrument.isin), Cell(s.quantity, QUANTITY), Cell(s.currency),
            _money(s.amount), _money(s.native_cost if known else None), Cell(row.published, RATE),
            _to_eur(f"H{n}", f"J{n}", s.proceeds if known else None),
            _to_eur(f"I{n}", f"J{n}", s.cost) if direct else _money(s.cost if known else None),
        ]
        if s.gain is not None and s.counted is not None:
            values += [
                Cell(Formula(f"K{n}-L{n}", s.gain), MONEY), _money(s.blocked), _money(s.released),
                Cell(Formula(f"M{n}-N{n}+O{n}", s.counted), MONEY), _money(s.gain_by_date),
                Cell(s.blocked_quantity, QUANTITY),
            ]
        else:
            values += [Cell(None)] * 6
        values += [Cell(s.window.months), _money(s.fees), Cell(" ".join(filter(None, notes)))]
        sheet.rows.append(values)
    if r.sales:
        done = [row.sale for row in r.sales if row.sale.gain is not None]
        sheet.rows.append(_total("Total", 2, len(r.sales) + 1, {
            10: _sum([s.proceeds for s in done]), 11: _sum([s.cost for s in done]),
            12: _sum([s.gain for s in done]), 13: _sum([s.blocked for s in done]),
            14: _sum([s.released for s in done]), 15: _sum([s.counted for s in done]),
            16: _sum([s.gain_by_date for s in done]),
        }, len(names)))
    return sheet


def _lots(r: AdviserReport) -> Sheet:
    updated = r.tax.zone.updates is not None
    sheet = Sheet("Compras", [12, 10, 12, 12, 8, 16, 16, 16, 18, 18], frozen=1)
    sheet.rows.append(_heads(
        "Fecha de venta", "Valor", "Fecha de compra", "Títulos", "Divisa", "Coste (divisa)",
        "Cambio BCE de la compra", "Coste con ese cambio (€)",
        "Comisiones de la compra, ya incluidas (divisa)",
        *(["Coeficiente de actualización, sin aplicar en esta hoja"] if updated else []),
    ))
    for n, row in enumerate(r.lots, 2):
        lot = row.lot
        sheet.rows.append([
            Cell(row.sale.day, DAY), Cell(row.sale.symbol), Cell(lot.day, DAY),
            Cell(lot.quantity, QUANTITY), Cell(lot.currency), _money(lot.cost),
            Cell(row.published, RATE), _to_eur(f"F{n}", f"G{n}", row.eur),
            _money(lot.fees), *([Cell(lot.update, RATE)] if updated else []),
        ])
    return sheet


def _issuers(r: AdviserReport) -> Sheet:
    names = ("Valor", "Nombre", "ISIN", "Valor de transmisión (€)", "Valor de adquisición (€)",
             "Resultado (€)", "Aplazado por recompra (€)", "Recuperado (€)", "Computa (€)")
    sheet = Sheet("Por valor", [12, 32, 15, *[17] * 6], frozen=1)
    sheet.rows.append(_heads(*names))
    for n, i in enumerate(r.issuers, 2):
        sheet.rows.append([
            Cell(i.symbol), Cell(i.name), Cell(i.isin), _money(i.proceeds), _money(i.cost),
            Cell(Formula(f"D{n}-E{n}", i.gain), MONEY), _money(i.blocked), _money(i.released),
            Cell(Formula(f"F{n}-G{n}+H{n}", i.counted), MONEY),
        ])
    if r.issuers:
        sheet.rows.append(_total("Total", 2, len(r.issuers) + 1, {
            3: _sum([i.proceeds for i in r.issuers]), 4: _sum([i.cost for i in r.issuers]),
            5: _sum([i.gain for i in r.issuers]), 6: _sum([i.blocked for i in r.issuers]),
            7: _sum([i.released for i in r.issuers]), 8: _sum([i.counted for i in r.issuers]),
        }, len(names)))
    return sheet


def _income(r: AdviserReport) -> Sheet:
    sheet = Sheet("Dividendos", [20, 19, 12, 30, 15, 10, 8, 15, 15, 15])
    rows = sheet.rows
    rows.append(_heads("País del emisor (ISIN)", "Dividendos e intereses (€)", "Retenido (€)"))
    rows += [[Cell(c.country), _money(c.gross), _money(c.withheld)] for c in r.countries]
    names = ("Fecha", "Tipo", "Valor", "Nombre", "ISIN", "País", "Divisa", "Importe (divisa)",
             "Cambio BCE", "Importe (€)")
    for title, items in (
        ("Dividendos, intereses y retenciones", r.income),
        ("Intereses pagados y gastos, no restados en el cálculo", r.costs),
    ):
        if not items:
            continue
        rows += [[], [Cell(title, TITLE)], _heads(*names)]
        for i in items:
            n, e = len(rows) + 1, i.entry
            rows.append([
                Cell(e.trade_date, DAY), Cell(i.label),
                Cell(e.instrument.symbol if e.instrument else None),
                Cell(e.instrument.name if e.instrument else None),
                Cell(e.instrument.isin if e.instrument else None), Cell(i.country),
                Cell(e.currency), _money(e.amount), Cell(i.published, RATE),
                _to_eur(f"H{n}", f"I{n}", i.eur),
            ])
    return sheet


def _criteria(r: AdviserReport) -> Sheet:
    sheet = Sheet("Criterios", [34, 80, 46])
    sheet.rows.append(_heads("Regla", "Qué se ha hecho", "Apoyo"))
    sheet.rows += [[Cell(text, WRAP) for text in row] for row in r.criteria]
    sheet.rows += [[], _heads("No incluido", "", "")]
    sheet.rows += [[Cell(None), Cell(text, WRAP)] for text in r.not_included]
    if r.tax.warnings:
        sheet.rows += [[], _heads("Avisos", "", "")]
        sheet.rows += [[Cell(None), Cell(text, WRAP)] for text in r.tax.warnings]
    return sheet


def workbook(r: AdviserReport) -> bytes:
    return xlsx.write([_summary(r), _issuers(r), _sales(r), _lots(r), _income(r), _criteria(r)])
