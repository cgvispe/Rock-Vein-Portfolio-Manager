"""Apuntes manuales y por CSV de otros brókers y bancos."""

import csv
import hashlib
import io
import re
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from . import i18n
from .models import Account, Entry, ImportRun, Instrument, Price

ASSET_CLASSES = {
    "STK": "Acción o ETF",
    "FUND": "Fondo de inversión",
    "PRIV": "Participación privada",
}
KINDS = {
    "compra": "buy",
    "venta": "sell",
    "dividendo": "dividend",
    "retencion": "withholding",
    "gasto": "fee",
}
COLUMNS = [
    "fecha", "tipo", "simbolo", "isin", "nombre", "clase", "divisa",
    "cantidad", "precio", "gastos", "importe", "nota",
]
MAX_VALUE = Decimal(10) ** 15


class ManualError(Exception):
    pass


def number(raw: str, label: str, language: str | None = None) -> Decimal:
    """Lee un número escrito a la española o a la inglesa; si es ambiguo, lo rechaza.

    Lo ambiguo depende del idioma de la pantalla: 1.234 en español, 1,234 en inglés.
    """
    text = raw.strip().replace(" ", "").replace("\u00a0", "")
    thousands, point = (".", ",") if (language or i18n.language()) == "es" else (",", ".")
    if re.fullmatch(rf"-?[1-9]\d{{0,2}}\{thousands}\d{{3}}", text):
        raise ManualError(
            f"{label}: «{raw}» es ambiguo. Escribe {text.replace(thousands, '')} si son miles "
            f"o {text.replace(thousands, point)} si son decimales."
        )
    if "," in text and "." in text:
        decimal_mark = max(",", ".", key=text.rfind)
        text = text.replace("." if decimal_mark == "," else ",", "")
    elif re.fullmatch(r"-?\d{1,3}(?:([.,])\d{3})(?:\1\d{3})+", text):
        text = text.replace(".", "").replace(",", "")
    try:
        value = Decimal(text.replace(",", "."))
    except InvalidOperation:
        raise ManualError(f"{label}: «{raw}» no es un número.") from None
    if not value.is_finite() or abs(value) >= MAX_VALUE:
        raise ManualError(f"{label}: «{raw}» no es un número válido.")
    return value


def day(raw: str) -> date:
    for fmt in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            value = datetime.strptime(raw.strip(), fmt).date()
        except ValueError:
            continue
        if value > date.today():
            raise ManualError(f"La fecha {raw} está en el futuro.")
        return value
    raise ManualError(f"Fecha no reconocida: «{raw}». Usa 31/12/2026 o 2026-12-31.")


@dataclass
class ManualEntry:
    kind: str
    trade_date: date
    symbol: str
    isin: str | None
    name: str
    asset_class: str
    currency: str
    quantity: Decimal
    price: Decimal | None
    fees: Decimal
    amount: Decimal
    note: str


def read(row: dict[str, str], language: str | None = None) -> ManualEntry:
    def text(name: str) -> str:
        return (row.get(name) or "").strip()

    kind = KINDS.get(text("tipo").lower().replace("ó", "o"))
    if kind is None:
        raise ManualError(f"Tipo no reconocido: «{text('tipo')}». Usa {', '.join(KINDS)}.")
    currency = text("divisa").upper()
    # Londres cotiza en peniques; se guarda siempre en libras.
    scale = Decimal(100) if currency == "GBX" else Decimal(1)
    currency = "GBP" if currency == "GBX" else currency
    if not re.fullmatch(r"[A-Z]{3}", currency):
        raise ManualError("La divisa debe tener tres letras, por ejemplo EUR.")
    isin = text("isin").upper() or None
    if isin and not re.fullmatch(r"[A-Z]{2}[A-Z0-9]{9}\d", isin):
        raise ManualError(f"El ISIN «{isin}» no tiene el formato correcto.")
    symbol = (text("simbolo") or isin or "").upper()
    if not symbol or len(symbol) > 40:
        raise ManualError("Indica un símbolo (hasta 40 caracteres) o un ISIN.")
    asset_class = text("clase").upper() or "STK"
    if asset_class not in ASSET_CLASSES:
        raise ManualError(f"Clase no reconocida: «{asset_class}». Usa {', '.join(ASSET_CLASSES)}.")

    # Los gastos se escriben en la divisa principal (libras, no peniques).
    fees = number(text("gastos"), "Gastos", language) if text("gastos") else Decimal(0)
    quantity, price = Decimal(0), None
    if kind in ("buy", "sell"):
        quantity = number(text("cantidad"), "Cantidad", language)
        price = number(text("precio"), "Precio", language) / scale
        if quantity <= 0 or price < 0 or fees < 0:
            raise ManualError("La cantidad debe ser positiva; precio y gastos, no negativos.")
        gross = quantity * price
        amount = -(gross + fees) if kind == "buy" else gross - fees
        quantity = quantity if kind == "buy" else -quantity
    else:
        amount = number(text("importe"), "Importe", language) / scale
        if amount <= 0:
            raise ManualError("El importe debe ser positivo; el signo lo pone la aplicación.")
        amount = amount if kind == "dividend" else -amount
    return ManualEntry(
        kind, day(text("fecha")), symbol, isin, text("nombre")[:200], asset_class, currency,
        quantity, price, fees, amount, text("nota"),
    )


def _instrument(session: Session, user_id: int, data: ManualEntry) -> Instrument:
    query = select(Instrument).where(
        Instrument.user_id == user_id, Instrument.currency == data.currency
    )
    if data.isin:
        found = session.scalars(query.where(Instrument.isin == data.isin)).first()
    else:
        found = session.scalars(
            query.where(
                Instrument.symbol == data.symbol, Instrument.asset_class == data.asset_class
            )
        ).first()
    if found is None:
        found = Instrument(
            user_id=user_id, symbol=data.symbol, name=data.name, currency=data.currency,
            isin=data.isin, asset_class=data.asset_class,
        )
        session.add(found)
        session.flush()
    return found


def save(
    session: Session, account: Account, data: ManualEntry, external_id: str | None = None
) -> None:
    session.add(
        Entry(
            account_id=account.id,
            instrument_id=_instrument(session, account.user_id, data).id,
            kind=data.kind, trade_date=data.trade_date, quantity=data.quantity, price=data.price,
            amount=data.amount, fees=data.fees, currency=data.currency,
            source="csv" if external_id else "manual", external_id=external_id, note=data.note,
        )
    )
    session.flush()


def save_missing_buy(
    session: Session, account: Account, instrument: Instrument, row: dict[str, str]
) -> None:
    """Compra que el bróker ya no entrega, en la divisa del valor."""
    quantity = number(row.get("cantidad", ""), "Títulos")
    price = number(row.get("precio", ""), "Precio")
    fees = number(row["gastos"], "Gastos") if row.get("gastos", "").strip() else Decimal(0)
    if quantity <= 0 or price < 0 or fees < 0:
        raise ManualError("Los títulos deben ser positivos; precio y gastos, no negativos.")
    session.add(
        Entry(
            account_id=account.id, instrument_id=instrument.id, kind="buy",
            trade_date=day(row.get("fecha", "")), quantity=quantity, price=price,
            amount=-(quantity * price * instrument.multiplier + fees), fees=fees,
            currency=instrument.currency, source="manual",
            note="Añadida a mano: Interactive Brokers no la entrega.",
        )
    )
    session.flush()


def import_csv(session: Session, account: Account, content: bytes) -> dict:
    """Todo o nada: si una fila falla, no se guarda ninguna."""
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = content.decode("cp1252", errors="replace")
    header = text.split("\n", 1)[0]
    delimiter = ";" if header.count(";") >= header.count(",") else ","
    reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
    names = [(n or "").strip().lower() for n in reader.fieldnames or []]
    missing = {"fecha", "tipo", "divisa"} - set(names)
    if missing:
        raise ManualError(f"Faltan columnas en el CSV: {', '.join(sorted(missing))}.")
    reader.fieldnames = names
    summary = {"new": 0, "known": 0}
    seen: Counter[str] = Counter()
    for raw in reader:
        row = {k: v or "" for k, v in raw.items() if k in COLUMNS}
        if not any(v.strip() for v in row.values()):
            continue
        try:
            data = read(row, i18n.SOURCE)  # el formato del archivo no cambia con la pantalla
        except ManualError as exc:
            raise ManualError(f"Línea {reader.line_num}: {exc} No se ha importado nada.") from None
        key = "|".join(row.get(c, "").strip().lower() for c in COLUMNS)
        # Dos compras idénticas el mismo día son legítimas: se distinguen por su orden.
        seen[key] += 1
        external_id = "V" + hashlib.sha256(f"{key}#{seen[key]}".encode()).hexdigest()
        known = session.scalar(
            select(Entry.id).where(
                Entry.account_id == account.id, Entry.external_id == external_id
            )
        )
        if known:
            summary["known"] += 1
            continue
        save(session, account, data, external_id)
        summary["new"] += 1
    session.add(ImportRun(user_id=account.user_id, source="csv", ok=True, summary=summary))
    return summary


def set_price(session: Session, instrument: Instrument, on: date, close: Decimal) -> None:
    if close < 0:
        raise ManualError("El precio no puede ser negativo.")
    row = insert(Price).values(
        instrument_id=instrument.id, price_date=on, close=close, source="manual"
    )
    session.execute(
        row.on_conflict_do_update(
            index_elements=["instrument_id", "price_date"],
            set_={"close": row.excluded.close, "source": "manual"},
        )
    )
