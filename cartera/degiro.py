"""Importa los archivos CSV que cada persona descarga de DeGiro.

DeGiro no ofrece una API y no admite programas de terceros que entren en la cuenta, así que esta
aplicación nunca pide su usuario ni su contraseña. Se leen tres archivos, en `docs/degiro.md`:

- Transacciones: compras y ventas.
- Estado de cuenta: dividendos, retenciones, comisiones e intereses.
- Cartera: precio de cierre de cada valor y títulos, para comprobar que todo cuadra.

Las columnas se reconocen por su posición, porque los títulos cambian con el idioma y las divisas
van en columnas sin título. Lo que no se entiende no se guarda y se dice en qué línea está.
"""

import csv
import hashlib
import io
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from . import companies, portfolio
from .models import Account, Entry, ImportRun, Instrument, Price, User

REF = "degiro"
NAME = "DeGiro"
MAX_VALUE = Decimal(10) ** 15
ZERO = Decimal(0)
ISIN = re.compile(r"[A-Z]{2}[A-Z0-9]{9}\d")
CURRENCY = re.compile(r"[A-Z]{3}")
# Bolsa de referencia de DeGiro, con el nombre que le da Interactive Brokers. De ella depende el
# plazo de recompra en «Fiscalidad»: las que faltan quedan en blanco y se aplica el más exigente.
EXCHANGES = {
    "NDQ": "NASDAQ", "NSY": "NYSE", "ASE": "AMEX", "TOR": "TSE", "TSV": "VENTURE", "ASX": "ASX",
    "LSE": "LSE", "EAM": "AEB", "EPA": "SBF", "XET": "IBIS", "MAD": "BM", "MIL": "BVME",
}
TAX_REVIEW = (
    "Impuesto de una compra. Comprueba si DeGiro ya lo incluye en los costes de la operación."
)
ODD_REVIEW = (
    "DeGiro no indica orden ni bolsa: puede ser un canje u otra operación societaria. "
    "Comprueba el coste."
)
UNKNOWN = (
    "No reconozco el archivo. Sirven los CSV de DeGiro de Transacciones, Estado de cuenta y "
    "Cartera, tal como se descargan."
)
CHANGED_REVIEW = "DeGiro envía ahora otro importe para este apunte."

# Estado de cuenta, en español e inglés. Se mira en este orden. None: no se guarda, porque ya está
# en Transacciones o porque mueve el saldo, que las cuentas manuales no llevan.
KINDS: list[tuple[str, str | None]] = [
    (r"\b(compra|venta|buy|sell)\b.*@", None),
    (r"(conversion )?fondos? del mercado monetario|money market fund", None),
    (r"(degiro )?(costes de transaccion|transaction and/or third|transaction (fee|cost))", None),
    (r"(ingreso|retirada) cambio de divisa|fx (credit|debit|withdrawal)", None),
    (r"degiro cash sweep|transferir (desde|a) su cuenta|transfer (from|to) your cash", None),
    (r"(flatex )?(ingreso|retirada|deposito|deposit|withdrawal)$|(reservation )?(ideal|sofort)\b",
     None),
    (r"(dividendo|dividend|fund distribution)$", "dividend"),
    (r"retencion del dividendo|dividend tax", "withholding"),
    (r"comision de conectividad|(de)?giro exchange connection|adr/gdr pass|degiro corporate action",
     "fee"),
    (r"impuesto de transaccion|.*\btransaction tax\b|.*\bstamp duty\b", "tax"),
    (r"(flatex )?(interest|interes(es)?)\b|ingresos por prestamo de valores|securities lending",
     "interest"),
]


class DegiroError(Exception):
    """Mensaje propio, sin datos de la cuenta: se puede enseñar."""


@dataclass
class Item:
    """Un apunte por guardar. `amount` lleva signo."""

    at: datetime
    kind: str
    isin: str
    name: str
    currency: str
    amount: Decimal
    key: str
    exchange: str = ""
    quantity: Decimal = ZERO
    price: Decimal | None = None
    # Gastos, en positivo, y su divisa, que suele ser el euro aunque el valor cotice en otra.
    fees: Decimal = ZERO
    fee_currency: str = ""
    note: str = ""
    review: str | None = None


@dataclass
class Holding:
    isin: str
    currency: str
    quantity: Decimal
    price: Decimal


@dataclass
class File:
    kind: str  # trades, account o portfolio
    items: list[Item] = field(default_factory=list)
    holdings: list[Holding] = field(default_factory=list)
    skipped: list[int] = field(default_factory=list)  # líneas que no se han entendido


@dataclass
class Result:
    new: int = 0
    known: int = 0
    changed: int = 0
    review: int = 0
    prices: int = 0
    skipped: dict[str, list[int]] = field(default_factory=dict)
    mismatched: list[str] = field(default_factory=list)

    @property
    def clean(self) -> bool:
        return not self.skipped and not self.mismatched


# --- Lectura ----------------------------------------------------------------------------------


def _decimal_mark(cells: list[str]) -> str:
    """El signo decimal del archivo: DeGiro usa la coma o el punto, y no depende del idioma."""
    marks = set()
    for cell in cells:
        if "," in cell and "." in cell:
            marks.add(max(",.", key=cell.rfind))
        elif re.fullmatch(r"-?\d+[.,](\d{1,2}|\d{4,})", cell):
            marks.add("," if "," in cell else ".")
    if len(marks) > 1:
        raise DegiroError(
            "El archivo mezcla comas y puntos decimales. Descárgalo otra vez de DeGiro y súbelo "
            "sin abrirlo antes con Excel."
        )
    return marks.pop() if marks else ","


def _number(text: str, mark: str) -> Decimal | None:
    plain = text.replace("." if mark == "," else ",", "").replace(mark, ".")
    if not re.fullmatch(r"-?\d+(\.\d+)?", plain):
        return None
    value = Decimal(plain)
    return value if abs(value) < MAX_VALUE else None


def _money(amount: Decimal, currency: str) -> tuple[Decimal, str]:
    """Londres cotiza en peniques; se guarda siempre en libras."""
    return (amount / 100, "GBP") if currency == "GBX" else (amount, currency)


def _moment(day: str, time: str, line: int) -> datetime:
    for fmt in ("%d-%m-%Y", "%d/%m/%Y", "%Y-%m-%d"):
        try:
            at = datetime.strptime(f"{day} {time or '00:00'}", f"{fmt} %H:%M")
        except ValueError:
            continue
        if at.date() > date.today():
            raise DegiroError(f"Línea {line}: la fecha está en el futuro. No se ha importado nada.")
        return at
    raise DegiroError(f"Línea {line}: fecha no reconocida. No se ha importado nada.")


def _rows(content: bytes) -> tuple[list[str], list[tuple[int, list[str]]]]:
    if content[:4] in (b"PK\x03\x04", b"\xd0\xcf\x11\xe0") or content[:4] == b"%PDF":
        raise DegiroError("DeGiro ofrece varios formatos al exportar. Elige CSV, no Excel ni PDF.")
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = content.decode("cp1252", errors="replace")
    head = text.split("\n", 1)[0]
    reader = csv.reader(io.StringIO(text), delimiter=max(",;\t", key=head.count))
    try:
        rows = [(reader.line_num, [c.strip() for c in row]) for row in reader]
    except csv.Error:
        raise DegiroError("El archivo no es un CSV válido.") from None
    if not rows:
        raise DegiroError("El archivo está vacío.")
    header = rows[0][1]
    width = len(header)
    # Un identificador de orden largo se parte a veces en otra línea, sin fecha ni producto.
    body = [(n, (row + [""] * width)[:width]) for n, row in rows[1:] if row and row[0]]
    return header, body


def parse(content: bytes) -> File:
    header, rows = _rows(content)
    titles = [companies.plain(h) for h in header]

    def isin(column: int) -> bool:
        return len(titles) > column and "isin" in titles[column]

    def unnamed(*columns: int) -> bool:
        return all(len(titles) > c and not titles[c] for c in columns)

    if isin(3) and unnamed(8, 10) and 16 <= len(titles) <= 20:
        return _trades(header, titles, rows)
    if isin(4) and unnamed(8, 10) and len(titles) >= 12:
        if titles[:2] not in (["fecha", "hora"], ["date", "time"]):
            raise DegiroError(
                "El estado de cuenta está en otro idioma. Pon DeGiro en español o en inglés y "
                "descárgalo otra vez."
            )
        return _account(rows)
    if len(titles) == 7 and unnamed(5) and (isin(1) or titles[1] == "codice"):
        return _portfolio(rows)
    raise DegiroError(UNKNOWN)


def _trades(header: list[str], titles: list[str], rows: list[tuple[int, list[str]]]) -> File:
    """Fecha, hora, producto, ISIN, bolsa, centro, títulos, precio, divisa, valor local, divisa,
    valor, [divisa], cambio, [AutoFX], costes, [divisa], total, [divisa], orden."""
    own = titles[12] == ""  # antes, cada importe llevaba su divisa en la columna siguiente
    at = 14 if own else 13
    auto = at if "autofx" in titles[at] else None
    costs = at if auto is None else at + 1
    order = costs + (4 if own else 2)
    if len(titles) <= order:
        raise DegiroError(UNKNOWN)
    named = CURRENCY.search(header[costs + 1])  # «Total EUR»
    numeric = [6, 7, 9, 11, costs, costs + (2 if own else 1)] + ([] if auto is None else [auto])
    mark = _decimal_mark([row[c] for _, row in rows for c in numeric])

    out = File("trades")
    read: list[tuple[int, Item, bool]] = []
    for line, row in rows:
        when = _moment(row[0], row[1], line)
        quantity, price, local = (_number(row[c], mark) for c in (6, 7, 9))
        fees = [ZERO if not row[c] else _number(row[c], mark)
                for c in ([costs] if auto is None else [auto, costs])]
        fee_currency = row[costs + 1] if own else named[0] if named else ""
        known = [f for f in fees if f is not None]
        if (
            not ISIN.fullmatch(row[3]) or not quantity or price is None or local is None
            or len(known) != len(fees) or not CURRENCY.fullmatch(row[8])
            or (any(known) and not CURRENCY.fullmatch(fee_currency))
        ):
            out.skipped.append(line)
            continue
        unit, currency = _money(price, row[8])
        value, other = _money(local, row[10])
        # El precio llega redondeado, y en un valor de céntimos eso pesa. Si aun así no cuadra es un
        # bono, una opción u otro producto con otro multiplicador.
        exponent = price.as_tuple().exponent
        assert isinstance(exponent, int)
        step, _ = _money(Decimal(1).scaleb(exponent), row[8])
        margin = abs(quantity) * step + Decimal("0.02")
        if currency != other or abs(abs(quantity * unit) - abs(value)) > margin:
            out.skipped.append(line)
            continue
        # La fecha, el valor, los títulos y el precio son iguales en cualquier idioma y formato.
        key = "|".join([
            "T", when.isoformat(), row[3], f"{quantity.normalize():f}", f"{unit.normalize():f}",
            currency,
        ])
        read.append((line, Item(
            at=when, kind="buy" if quantity > 0 else "sell", isin=row[3], name=row[2],
            currency=currency, amount=-abs(value) if quantity > 0 else abs(value), key=key,
            exchange=EXCHANGES.get(row[4], ""), quantity=quantity, price=unit, note=row[2],
            fees=-sum(known, ZERO), fee_currency=fee_currency,
        ), not row[5] and not any(row[order:]) and not any(known)))

    # Un desdoblamiento llega como la venta de los títulos viejos y la compra de los nuevos.
    unordered: dict[tuple[datetime, str], list[Item]] = defaultdict(list)
    for _, item, odd in read:
        if odd:
            unordered[item.at, item.isin].append(item)
        else:
            out.items.append(item)
    for items in unordered.values():
        if (
            len(items) == 2 and items[0].quantity * items[1].quantity < 0
            and abs(items[0].amount + items[1].amount) <= abs(items[0].amount) / 100
        ):
            sold, bought = sorted(items, key=lambda i: i.quantity)
            bought.kind, bought.key = "split", f"S|{sold.key}|{bought.key}"
            bought.note = f"{-sold.quantity.normalize():f} → {bought.quantity.normalize():f}"
            bought.quantity += sold.quantity
            bought.amount, bought.price = ZERO, None
            if bought.quantity:
                out.items.append(bought)
            continue
        for item in items:
            item.review = ODD_REVIEW
            out.items.append(item)
    return out


def _account(rows: list[tuple[int, list[str]]]) -> File:
    """Fecha, hora, fecha valor, producto, ISIN, descripción, cambio, divisa, importe, divisa,
    saldo, orden."""
    mark = _decimal_mark([row[c] for _, row in rows for c in (8, 10)])
    out = File("account")
    for line, row in rows:
        if not row[8]:
            continue  # avisos sin importe
        text = companies.plain(row[5])
        rule = next((kind for pattern, kind in KINDS if re.match(pattern, text)), "")
        if rule is None:
            continue
        amount = _number(row[8], mark)
        if amount == 0:
            continue
        if not rule or amount is None or not CURRENCY.fullmatch(row[7]):
            out.skipped.append(line)
            continue
        amount, currency = _money(amount, row[7])
        when = _moment(row[2] or row[0], "", line)
        out.items.append(Item(
            at=when, kind="fee" if rule == "tax" else rule,
            isin=row[4] if ISIN.fullmatch(row[4]) else "", name=row[3], currency=currency,
            amount=amount, note=row[5], review=TAX_REVIEW if rule == "tax" else None,
            key="|".join([
                "A", _moment(row[0], row[1], line).isoformat(), when.isoformat(), row[4], rule,
                f"{amount.normalize():f}", currency,
            ]),
        ))
    return out


def _portfolio(rows: list[tuple[int, list[str]]]) -> File:
    """Producto, ISIN, títulos, precio de cierre, divisa, valor local, valor."""
    mark = _decimal_mark([row[c] for _, row in rows for c in (2, 3, 5, 6)])
    out = File("portfolio")
    for line, row in rows:
        if not row[1] and not row[2]:
            continue  # el efectivo
        quantity, price = _number(row[2], mark), _number(row[3], mark)
        if (
            quantity is None or price is None or price < 0
            or not ISIN.fullmatch(row[1]) or not CURRENCY.fullmatch(row[4])
        ):
            out.skipped.append(line)
            continue
        unit, currency = _money(price, row[4])
        out.holdings.append(Holding(row[1], currency, quantity, unit))
    return out


# --- Guardado ---------------------------------------------------------------------------------


def _own_account(session: Session, user: User) -> Account:
    accounts = session.scalars(select(Account).where(Account.user_id == user.id)).all()
    found = next((a for a in accounts if a.external_ref == REF), None)
    if found is not None:
        return found
    found = next((a for a in accounts if a.name.lower() == NAME.lower()), None)
    if found is None:
        found = Account(user_id=user.id, name=NAME, kind="manual", external_ref=REF)
        session.add(found)
    elif found.kind != "manual" or session.scalar(
        select(Entry.id).where(Entry.account_id == found.id, Entry.voided_at.is_(None)).limit(1)
    ):
        raise DegiroError(
            f"Tu cuenta «{found.name}» ya tiene operaciones escritas a mano y se contarían dos "
            "veces. Anúlalas en Operaciones y vuelve a importar."
        )
    else:
        found.external_ref = REF
    session.flush()
    return found


def _symbol(instrument: Instrument) -> str:
    """DeGiro no da el símbolo. Se usa el del catálogo si no hay duda; si no, queda el ISIN."""
    company = companies.match(instrument)
    where = companies.market(instrument)
    listed = [s for m, s in company.listings if m == where] if company else []
    return listed[0] if len(listed) == 1 else instrument.symbol


class _Instruments:
    def __init__(self, session: Session, account: Account):
        self.session, self.account = session, account
        self.all = list(session.scalars(
            select(Instrument).where(Instrument.user_id == account.user_id).order_by(Instrument.id)
        ))
        self.own = set(session.scalars(
            select(Entry.instrument_id).where(Entry.account_id == account.id)
        ))

    def find(self, isin: str, currency: str) -> Instrument | None:
        """Primero, el que ya tiene esta cuenta."""
        found = [i for i in self.all if i.isin == isin and i.currency == currency]
        return min(found, key=lambda i: i.id not in self.own, default=None)

    def get(self, item: Item) -> Instrument | None:
        if not item.isin:
            return None
        found = self.find(item.isin, item.currency)
        if found is None and not item.quantity:
            # Un dividendo puede cobrarse en otra divisa: sigue siendo del valor que ya hay.
            same = [i for i in self.all if i.isin == item.isin]
            found = min(same, key=lambda i: i.id not in self.own, default=None)
        if found is None:
            found = Instrument(
                user_id=self.account.user_id, symbol=item.isin, name=item.name[:200],
                exchange=item.exchange, currency=item.currency, isin=item.isin, asset_class="STK",
                multiplier=Decimal(1),
            )
            found.symbol = _symbol(found)
            self.session.add(found)
            self.session.flush()
            self.all.append(found)
        elif not found.exchange and item.exchange:
            found.exchange = item.exchange
        self.own.add(found.id)
        return found


def _entries(item: Item, external_id: str) -> list[Entry]:
    same = item.fee_currency in ("", item.currency)
    entry = Entry(
        kind=item.kind, trade_date=item.at.date(), quantity=item.quantity, price=item.price,
        amount=item.amount - (item.fees if same else ZERO), fees=item.fees if same else ZERO,
        currency=item.currency, source=REF, external_id=external_id, note=item.note,
        review=item.review,
    )
    if same or not item.fees:
        return [entry]
    # En otra divisa no se puede sumar al importe. «Fiscalidad» la une a su operación por el final
    # del identificador, igual que las de Interactive Brokers.
    return [entry, Entry(
        kind="fee", trade_date=item.at.date(), quantity=ZERO, price=None, amount=-item.fees,
        fees=item.fees, currency=item.fee_currency, source=REF,
        external_id=f"{external_id}-comision", note=f"Comisión de {item.name}",
    )]


def _save(session: Session, account: Account, items: list[Item], result: Result) -> None:
    instruments = _Instruments(session, account)
    known = {
        e.external_id: e for e in session.scalars(
            select(Entry).where(Entry.account_id == account.id, Entry.source == REF)
        )
    }
    seen: Counter[str] = Counter()
    # DeGiro pone lo último primero. Una orden ejecutada en partes puede repetir fila: son compras
    # distintas y se distinguen por su orden, siempre el mismo.
    for item in sorted(items, key=lambda i: (i.at, i.key, i.fees)):
        seen[item.key] += 1
        code = hashlib.sha256(f"{item.key}#{seen[item.key]}".encode()).hexdigest()
        instrument = None
        for i, entry in enumerate(_entries(item, f"D{code}")):
            old = known.get(entry.external_id)
            if old is not None:
                result.known += i == 0
                if abs(old.amount - entry.amount) > Decimal("0.000001") and not old.voided_at:
                    old.review = CHANGED_REVIEW
                    result.changed += 1
                continue
            instrument = instrument or instruments.get(item)
            entry.account_id = account.id
            entry.instrument_id = instrument.id if instrument else None
            session.add(entry)
            result.new += i == 0
            result.review += entry.review is not None
    session.flush()


def _check(
    session: Session, account: Account, holdings: list[Holding], on: date, result: Result
) -> None:
    """Guarda los precios de la cartera descargada y compara sus títulos con los apuntes."""
    instruments = _Instruments(session, account)
    held = {k: h.quantity for k, h in portfolio.ledger(session, account, on).items() if h.quantity}
    for x in holdings:
        found = instruments.find(x.isin, x.currency)
        if found is None or found.id not in instruments.own:
            result.mismatched.append(x.isin)
            continue
        if abs(held.pop(found.id, ZERO) - x.quantity) >= Decimal("0.0001"):
            result.mismatched.append(found.symbol)
        price = insert(Price).values(
            instrument_id=found.id, price_date=on, close=x.price, source=REF
        )
        session.execute(price.on_conflict_do_update(
            index_elements=["instrument_id", "price_date"],
            set_={"close": price.excluded.close, "source": REF}, where=Price.source != "ibkr",
        ))
        result.prices += 1
    result.mismatched += [session.get_one(Instrument, k).symbol for k in held]


def import_files(
    session: Session, user: User, files: list[tuple[str, bytes]], on: date
) -> Result:
    """Todo o nada: si un archivo no se puede leer, no se guarda ninguno.

    `on` es el día de la cartera descargada, que el archivo no dice.
    """
    read = [(name, parse(content)) for name, content in files]
    if sum(f.kind == "portfolio" for _, f in read) > 1:
        raise DegiroError("Sube una sola cartera cada vez: el archivo no dice de qué día es.")
    account = _own_account(session, user)
    result = Result(skipped={name: f.skipped for name, f in read if f.skipped})
    # Las operaciones primero: crean el valor con su divisa y su bolsa.
    for kind in ("trades", "account"):
        # Dos archivos pueden traer los mismos días: cada uno se cuenta por separado.
        for _, f in read:
            if f.kind == kind:
                _save(session, account, f.items, result)
    for _, f in read:
        if f.kind == "portfolio":
            _check(session, account, f.holdings, on, result)
    session.add(ImportRun(user_id=user.id, source=REF, ok=True, summary={
        "new": result.new, "known": result.known, "changed": result.changed,
        "review": result.review, "prices": result.prices,
        "skipped": sum(map(len, result.skipped.values())),
        "mismatched": len(result.mismatched),
    }))
    session.flush()
    return result


def _few(items: list[str]) -> str:
    return ", ".join(items[:8]) + ("…" if len(items) > 8 else "")


def summary(result: Result) -> str:
    """Qué ha pasado, en frases enteras para poder traducirlas."""
    out = [f"DeGiro: {result.new} operaciones nuevas y {result.known} ya guardadas."]
    if result.review + result.changed:
        out.append(f" Hay {result.review + result.changed} por revisar.")
    if result.prices:
        out.append(f" Precios guardados: {result.prices}.")
    if result.mismatched:
        out.append(
            f" Los títulos no cuadran con tu cartera de DeGiro en: {_few(result.mismatched)}. "
            "Comprueba que el archivo de Transacciones empieza en tu primera compra."
        )
    for name, lines in result.skipped.items():
        out.append(
            f" Sin importar, en {name[:60]}, estas líneas: {_few([str(n) for n in lines])}. No las "
            "reconozco: míralas y, si hacen falta, apúntalas a mano."
        )
    return "".join(out)
