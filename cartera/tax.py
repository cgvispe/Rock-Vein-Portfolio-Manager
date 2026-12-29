"""Informe fiscal: lee los apuntes, los agrupa por valor y aplica las reglas del país elegido."""

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from . import fx, portfolio, tax_es, tax_zones
from .models import Account, BrokerPosition, Entry, Instrument, User
from .tax_es import ZERO, Move, Rate, Result, Sale, Window, YearTax
from .tax_zones import Zone

SPAIN, OTHER = "ES", "XX"
COUNTRIES = {
    SPAIN: "España", "DE": "Alemania", "AD": "Andorra", "AR": "Argentina", "AU": "Australia",
    "AT": "Austria", "BE": "Bélgica", "BR": "Brasil", "CA": "Canadá", "CL": "Chile",
    "CO": "Colombia", "DK": "Dinamarca", "US": "Estados Unidos", "FI": "Finlandia",
    "FR": "Francia", "GR": "Grecia", "IE": "Irlanda", "IT": "Italia", "LU": "Luxemburgo",
    "MX": "México", "NO": "Noruega", "NL": "Países Bajos", "PE": "Perú", "PL": "Polonia",
    "PT": "Portugal", "GB": "Reino Unido", "SE": "Suecia", "CH": "Suiza", "UY": "Uruguay",
    OTHER: "Otro país",
}
# Derivados y bonos siguen otras reglas: se avisa de ellos, no se calculan.
SUPPORTED = {"STK", "FUND", "PRIV", "WAR", "RIGHT"}
TRANSFER_MARGIN = timedelta(days=10)


def available(user: User) -> bool:
    """Si hay reglas para su país. Si no, «Fiscalidad» sale como «Próximamente»."""
    return user.tax_country == SPAIN


def zone(user: User) -> Zone | None:
    """Su zona fiscal en España, o None si aún no la ha elegido o reside fuera."""
    return tax_zones.ZONES.get(user.tax_region or "") if available(user) else None


@dataclass
class Group:
    """Un valor a efectos fiscales: el mismo ISIN en cualquier cuenta, o el que lo sustituyó."""

    instruments: list[Instrument]
    moves: list[Move]
    window: Window
    fund: bool
    broken: bool
    result: Result
    notes: list[str] = field(default_factory=list)

    @property
    def id(self) -> int:
        return self.instruments[-1].id

    @property
    def symbol(self) -> str:
        return self.instruments[-1].symbol


@dataclass
class Latent:
    group: Group
    quantity: Decimal
    price: Decimal | None = None
    price_date: date | None = None
    sale: Sale | None = None  # vender hoy toda la posición
    problem: str | None = None


@dataclass
class Report:
    year: int
    years: list[int]
    sales: list[Sale]
    tax: YearTax
    latent: list[Latent]
    simulation: YearTax | None
    chosen: set[int]
    avoid: list[tuple[str, date]]
    pending: list[tuple[str, Decimal]]
    warnings: list[str]
    deadlines: list[tuple[str, date]]
    gain_by_date: Decimal | None
    groups: list[Group]
    entries: list[Entry]
    rate: Rate
    zone: Zone

    @property
    def unknown(self) -> int:
        return sum(s.gain is None for s in self.sales)


def _entries(session: Session, user: User) -> list[Entry]:
    return list(
        session.scalars(
            select(Entry)
            .join(Account)
            .where(Account.user_id == user.id, Entry.voided_at.is_(None))
            .options(joinedload(Entry.instrument), joinedload(Entry.account))
            .order_by(Entry.trade_date, Entry.id)
        )
    )


def _split_key(e: Entry) -> tuple | None:
    """Une las dos mitades de una agrupación con cambio de ISIN, que comparten descripción."""
    text = e.note.rsplit("(", 1)[0].strip()
    return (e.account_id, e.trade_date, text) if e.kind == "split" and text else None


def _group_entries(entries: list[Entry]) -> list[list[Entry]]:
    parent: dict[object, object] = {}

    def root(key: object) -> object:
        parent.setdefault(key, key)
        while parent[key] != key:
            key = parent[key]
        return key

    def own(e: Entry) -> object:
        assert e.instrument is not None
        return e.instrument.isin or e.instrument.id

    halves: dict[tuple, Entry] = {}
    for e in entries:
        root(own(e))
        if key := _split_key(e):
            other = halves.setdefault(key, e)
            if (other.quantity < 0) != (e.quantity < 0):
                parent[root(own(other))] = root(own(e))
    grouped: dict[object, list[Entry]] = defaultdict(list)
    for e in entries:
        grouped[root(own(e))].append(e)
    return list(grouped.values())


def _inner_transfers(entries: list[Entry]) -> set[int]:
    """Traspasos entre cuentas propias: ni venden ni compran."""
    outs = [e for e in entries if e.kind == "transfer" and e.quantity < 0]
    inner: set[int] = set()
    for e in entries:
        if e.kind != "transfer" or e.quantity <= 0:
            continue
        for out in outs:
            if (
                out.id not in inner and out.account_id != e.account_id
                and out.quantity == -e.quantity
                and abs(out.trade_date - e.trade_date) <= TRANSFER_MARGIN
            ):
                inner |= {out.id, e.id}
                break
    return inner


def _moves(
    entries: list[Entry], commissions: dict[tuple[int, str], list[Entry]], rate: Rate
) -> tuple[list[Move], list[str]]:
    moves: list[Move] = []
    notes: list[str] = []
    splits: dict[object, Move] = {}
    inner = _inner_transfers(entries)
    for e in entries:
        if not e.quantity or e.id in inner:
            continue
        assert e.instrument is not None
        symbol = e.instrument.symbol
        when = f"{symbol}, {e.trade_date:%d/%m/%Y}"
        amount: Decimal | None = e.amount
        fees = e.fees
        for fee in commissions.get((e.account_id, e.external_id or ""), []):
            change = rate(fee.currency, e.currency, e.trade_date)
            amount = None if amount is None or change is None else amount + fee.amount * change
            fees -= fee.amount * (change or ZERO)
        kind = e.kind
        if kind == "split":
            # Las dos mitades de una agrupación con cambio de ISIN suman un solo ajuste.
            key = _split_key(e) or e.id
            if key in splits:
                splits[key].quantity += e.quantity
                continue
        elif kind == "transfer":
            amount, kind = None, "buy" if e.quantity > 0 else "remove"
            notes.append(f"{when}: traspaso con otra entidad. No consta el coste original.")
        elif kind == "corporate":
            sold = e.quantity < 0 and e.amount > 0
            kind = "sell" if sold else "buy" if e.quantity > 0 else "remove"
            amount = e.amount if sold else None
            notes.append(f"{when}: operación societaria. Comprueba cómo tributa.")
        elif kind not in ("buy", "sell"):
            continue
        elif e.review:
            notes.append(f"{when}: la operación está por revisar.")
        move = Move(e.trade_date, kind, e.quantity, amount, e.currency, symbol, fees)
        moves.append(move)
        if kind == "split":
            splits[_split_key(e) or e.id] = move
    return moves, notes


def _declared(session: Session, user: User) -> tuple[dict[int, Decimal], set[int]]:
    """Títulos que hay según el bróker y las cuentas manuales, y cuentas sin informe."""
    held: dict[int, Decimal] = defaultdict(lambda: ZERO)
    unknown: set[int] = set()
    for account in session.scalars(select(Account).where(Account.user_id == user.id)):
        if account.kind == "manual":
            for key, holding in portfolio.ledger(session, account).items():
                held[key] += holding.quantity
            continue
        report = portfolio.last_report(session, account)
        if report is None:
            unknown.add(account.id)
            continue
        for position in session.scalars(
            select(BrokerPosition).where(
                BrokerPosition.account_id == account.id,
                BrokerPosition.report_date == report.report_date,
            )
        ):
            held[position.instrument_id] += position.quantity
    return held, unknown


def _income(
    entries: list[Entry], rate: Rate, warnings: list[str]
) -> tuple[dict[int, Decimal], dict[int, Decimal]]:
    """Dividendos e intereses brutos y, aparte, los dividendos que no son de fondos.

    Los intereses pagados no se restan.
    """
    dividends: dict[int, Decimal] = defaultdict(lambda: ZERO)
    out: dict[int, Decimal] = defaultdict(lambda: ZERO)
    missing: set[tuple[str, int]] = set()
    for e in entries:
        if e.kind == "dividend" or (e.kind == "interest" and e.amount > 0):
            change = rate(e.currency, "EUR", e.trade_date)
            if change is None:
                missing.add((e.currency, e.trade_date.year))
            else:
                out[e.trade_date.year] += e.amount * change
                fund = e.instrument is not None and e.instrument.asset_class == "FUND"
                if e.kind == "dividend" and not fund:
                    dividends[e.trade_date.year] += e.amount * change
    for currency, year in sorted(missing):
        warnings.append(f"Hay dividendos o intereses de {year} en {currency} sin tipo de cambio.")
    return dict(out), dict(dividends)


def is_commission(e: Entry) -> bool:
    """Comisión de una operación en otra divisa: ya está dentro de su coste."""
    return e.kind == "fee" and (e.external_id or "").endswith("-comision")


def _simulated_day(currency: str, today: date) -> date:
    return tax_es.next_session(today, tax_es.market(currency))


def _latent(
    session: Session, group: Group, rate: Rate, today: date, where: Zone
) -> Latent | None:
    quantity = group.result.quantity
    if quantity <= tax_es.DUST:
        return None
    out = Latent(group, quantity)
    if group.broken:
        out.problem = "Los títulos no cuadran. Míralo en Cuadre."
        return out
    # Si cotiza en varias divisas, manda el instrumento con el precio más reciente.
    prices = [
        (price.price_date, i, inst, price.close)
        for i, inst in enumerate(group.instruments)
        if (price := portfolio._price(session, inst, today))
    ]
    if not prices:
        out.problem = "Sin precio."
        return out
    out.price_date, _, inst, out.price = max(prices, key=lambda p: p[:2])
    day = _simulated_day(inst.currency, today)
    sale = Move(
        day, "sell", -quantity, quantity * out.price * inst.multiplier, inst.currency, group.symbol
    )
    # La venta hipotética es de un día sin tipo publicado todavía: se usa el último.
    result = tax_es.compute(
        [*group.moves, sale], group.window,
        lambda a, b, on: rate(a, b, min(on, today)), day, fund=group.fund, simulated=day,
        zone=where,
    )
    out.sale = next(s for s in reversed(result.sales) if s.simulated)
    out.problem = out.sale.problem
    return out


def build(
    session: Session, user: User, today: date, year: int | None = None,
    chosen: set[int] | None = None,
) -> Report:
    where = zone(user)
    if where is None:
        raise ValueError("Falta la zona fiscal.")
    rate = fx.Rates(session)
    entries = _entries(session, user)
    warnings: list[str] = []
    commissions: dict[tuple[int, str], list[Entry]] = defaultdict(list)
    for e in entries:
        if is_commission(e):
            trade = (e.external_id or "").removesuffix("-comision")
            commissions[(e.account_id, trade)].append(e)

    traded = [e for e in entries if e.instrument is not None and e.quantity]
    excluded = {
        e.instrument.symbol for e in traded
        if e.instrument and e.instrument.asset_class not in SUPPORTED
    }
    if excluded:
        warnings.append(
            f"No se calculan los derivados ni los bonos: {', '.join(sorted(excluded))}."
        )
    held, no_report = _declared(session, user)
    groups: list[Group] = []
    for items in _group_entries(
        [e for e in traded if e.instrument and e.instrument.asset_class in SUPPORTED]
    ):
        instruments = list({e.instrument.id: e.instrument for e in items if e.instrument}.values())
        moves, notes = _moves(items, commissions, rate)
        fund = instruments[-1].asset_class == "FUND"
        window = tax_es.window_for(
            instruments[-1].asset_class, {i.exchange.upper() for i in instruments}
        )
        result = tax_es.compute(moves, window, rate, today, fund=fund, zone=where)
        # Un saldo negativo ya se explica en sus ventas: falta una compra.
        expected = max(sum((held.get(i.id, ZERO) for i in instruments), ZERO), ZERO)
        checkable = not any(e.account_id in no_report for e in items)
        broken = checkable and abs(result.quantity - expected) > Decimal("0.0001")
        if broken:
            result = tax_es.compute(
                moves, window, rate, today, fund=fund, broken=True, zone=where
            )
        groups.append(Group(instruments, moves, window, fund, broken, result, notes))

    all_sales = [s for g in groups for s in g.result.sales]
    income, dividends = _income(entries, rate, warnings)
    years = sorted({s.year for s in all_sales} | set(income) | {today.year}, reverse=True)
    year = year if year in years else today.year
    sales = sorted((s for s in all_sales if s.year == year), key=lambda s: (s.day, s.symbol))
    settled = tax_es.settle_years(tax_es.by_year(all_sales), income, year, where, dividends)

    unknown_before = sum(
        s.gain is None for s in all_sales if year - tax_es.CARRY_YEARS <= s.year < year
    )
    if unknown_before:
        warnings.append(
            f"Hay {unknown_before} ventas de los cuatro años anteriores sin resultado: las "
            "pérdidas pendientes que se arrastran pueden estar incompletas."
        )
    for g in groups:
        relevant = any(s.year == year for s in g.result.sales) or g.result.lots
        if relevant:
            warnings += g.notes

    latent: list[Latent] = []
    simulation = None
    chosen = chosen or set()
    if year == today.year:
        latent = [x for g in groups if (x := _latent(session, g, rate, today, where))]
        latent.sort(key=lambda x: (
            x.sale is None or x.sale.gain is None,
            x.sale.gain if x.sale and x.sale.gain is not None else ZERO,
        ))
        picked = [x for x in latent if x.group.id in chosen and x.sale and x.sale.gain is not None]
        chosen = {x.group.id for x in picked}
        if picked:
            # Solo cuentan las que se liquidan este año.
            extra = [x.sale for x in picked if x.sale]
            simulation = tax_es.settle_years(
                tax_es.by_year([*all_sales, *extra]), income, year, where, dividends
            )

    avoid: dict[str, date] = {}
    for s in all_sales:
        if s.no_rebuy_until:
            avoid[s.symbol] = max(s.no_rebuy_until, avoid.get(s.symbol, s.no_rebuy_until))
    dated = [s.gain_by_date for s in sales if s.gain is not None]
    markets = {tax_es.market(x.group.instruments[-1].currency) for x in latent}
    return Report(
        year=year, years=years, sales=sales, tax=settled, latent=latent, simulation=simulation,
        chosen=chosen, avoid=sorted(avoid.items(), key=lambda kv: kv[1]),
        pending=[(g.symbol, g.result.pending) for g in groups if g.result.pending < 0],
        warnings=warnings,
        deadlines=sorted(
            ((m, tax_es.last_safe_day(year, m)) for m in markets), key=lambda kv: (kv[1], kv[0])
        ),
        gain_by_date=None if None in dated else sum((d for d in dated if d is not None), ZERO),
        groups=groups, entries=entries, rate=rate, zone=where,
    )
