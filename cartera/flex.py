"""Informes Flex de Interactive Brokers: descarga y lectura del XML.

La lectura es estricta: si falta un dato necesario se detiene con un mensaje que dice qué
campo añadir a la consulta, en lugar de importar una cartera incompleta.
"""

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from xml.etree.ElementTree import Element, ParseError

import httpx
from defusedxml import DefusedXmlException
from defusedxml.ElementTree import fromstring

BASE_URL = "https://ndcdyn.interactivebrokers.com/AccountManagement/FlexWebService"
# Errores que se resuelven esperando, según la documentación de Interactive Brokers.
RETRY_CODES = {"1001", "1004", "1005", "1006", "1007", "1008", "1009", "1018", "1019", "1021"}
REJECTIONS = {
    "1011": "El servicio Flex Web Service está inactivo: actívalo en el portal.",
    "1012": "La clave ha caducado: genera otra y cámbiala en la configuración.",
    "1013": "La clave está limitada a otra dirección IP.",
    "1014": "El número de consulta no es válido: revisa FLEX_QUERY_ID.",
    "1015": "La clave no es válida: revisa FLEX_TOKEN.",
    "1016": "La cuenta no es válida.",
    "1020": "No se pudo validar la petición: revisa la clave y el número de consulta.",
}

CASH_KINDS = {
    "Dividends": "dividend",
    "Payment In Lieu Of Dividends": "dividend",
    "Withholding Tax": "withholding",
    "Broker Interest Paid": "interest",
    "Broker Interest Received": "interest",
    "Bond Interest Paid": "interest",
    "Bond Interest Received": "interest",
    "Other Fees": "fee",
    "Commission Adjustments": "fee",
}


# En nivel INFO, httpx escribe la URL completa, y la URL lleva la clave.
logging.getLogger("httpx").setLevel(logging.WARNING)


class FlexError(Exception):
    pass


class FlexRejected(FlexError):
    """Interactive Brokers contestó, pero no quiso dar el informe."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


class FlexNoAccounts(FlexError):
    pass


@dataclass
class FlexInstrument:
    conid: str
    symbol: str
    name: str
    exchange: str
    currency: str
    isin: str | None
    asset_class: str
    multiplier: Decimal


@dataclass
class FlexEntry:
    external_id: str
    kind: str
    trade_date: date
    currency: str
    amount: Decimal
    quantity: Decimal = Decimal(0)
    price: Decimal | None = None
    fees: Decimal = Decimal(0)
    instrument: FlexInstrument | None = None
    note: str = ""
    review: str | None = None


@dataclass
class FlexPosition:
    instrument: FlexInstrument
    quantity: Decimal
    mark_price: Decimal
    cost: Decimal | None


@dataclass
class FlexStatement:
    account_ref: str
    from_date: date
    to_date: date
    entries: list[FlexEntry] = field(default_factory=list)
    positions: list[FlexPosition] = field(default_factory=list)
    cash: dict[str, Decimal] | None = None
    # Secciones que la consulta no pide y sin las que el cuadre puede fallar.
    missing: list[str] = field(default_factory=list)

    @property
    def empty(self) -> bool:
        return not (self.entries or self.positions or any((self.cash or {}).values()))


def _need(el: Element, name: str) -> str:
    value = el.get(name, "").strip()
    if not value:
        raise FlexError(
            f"Falta el campo «{name}» en la sección {el.tag}. "
            "Añádelo a la consulta Flex y vuelve a importar."
        )
    return value


def _dec(el: Element, name: str, default: str | None = None) -> Decimal:
    raw = _need(el, name) if default is None else (el.get(name, "").strip() or default)
    try:
        value = Decimal(raw.replace(",", ""))
    except InvalidOperation:
        raise FlexError(f"El campo «{name}» de {el.tag} no es un número.") from None
    if not value.is_finite():
        raise FlexError(f"El campo «{name}» de {el.tag} no es un número.")
    return value


def _date(raw: str) -> date:
    day = raw.replace(";", " ").replace(",", " ").replace("T", " ").split()[0]
    for fmt in ("%Y%m%d", "%Y-%m-%d"):
        try:
            return datetime.strptime(day, fmt).date()
        except ValueError:
            continue
    raise FlexError("Fecha no reconocida. Usa el formato yyyyMMdd en la consulta.")


def _instrument(el: Element) -> FlexInstrument:
    return FlexInstrument(
        conid=_need(el, "conid"),
        symbol=_need(el, "symbol"),
        name=el.get("description", ""),
        exchange=el.get("listingExchange", ""),
        currency=_need(el, "currency"),
        isin=el.get("isin") or None,
        asset_class=_need(el, "assetCategory"),
        multiplier=_dec(el, "multiplier", "1"),
    )


def _trade(el: Element) -> list[FlexEntry]:
    inst = _instrument(el)
    side = _need(el, "buySell").upper()
    quantity = _dec(el, "quantity")
    commission = _dec(el, "ibCommission")
    taxes = _dec(el, "taxes", "0")
    review = None
    is_fx = inst.asset_class == "CASH"
    day = _date(_need(el, "tradeDate"))
    transaction = "T" + _need(el, "transactionID")
    extra = []
    commission_currency = el.get("ibCommissionCurrency") or inst.currency
    if commission_currency != inst.currency and commission:
        # No se puede sumar a un importe en otra divisa: va en su propio apunte.
        extra.append(
            FlexEntry(
                external_id=transaction + "-comision", kind="fee", trade_date=day,
                currency=commission_currency, amount=commission, fees=-commission,
                instrument=None if is_fx else inst, note=f"Comisión de {inst.symbol} {quantity}",
            )
        )
        commission = Decimal(0)
    if "CA" in side.replace("(", " ").replace(".", " ").split():
        review = "Interactive Brokers anuló o corrigió esta operación. Comprueba los lotes."
    trade = FlexEntry(
        external_id=transaction,
        kind="fx" if is_fx else ("buy" if quantity > 0 else "sell"),
        trade_date=day,
        currency=inst.currency,
        quantity=Decimal(0) if is_fx else quantity,
        price=_dec(el, "tradePrice"),
        amount=_dec(el, "proceeds") + commission + taxes,
        fees=-(commission + taxes),
        instrument=None if is_fx else inst,
        note=f"{inst.symbol} {quantity}" if is_fx else "",
        review=review,
    )
    return [trade, *extra]


def _cash(el: Element) -> FlexEntry:
    raw_kind = _need(el, "type")
    amount = _dec(el, "amount")
    review = None
    if raw_kind in CASH_KINDS:
        kind = CASH_KINDS[raw_kind]
    elif raw_kind.startswith("Deposits"):
        kind = "deposit" if amount >= 0 else "withdrawal"
    else:
        kind, review = "fee", f"Tipo de movimiento no reconocido: {raw_kind}"
    when = el.get("dateTime") or el.get("settleDate") or _need(el, "reportDate")
    return FlexEntry(
        external_id="C" + _need(el, "transactionID"),
        kind=kind,
        trade_date=_date(when),
        currency=_need(el, "currency"),
        amount=amount,
        instrument=_instrument(el) if el.get("conid") else None,
        note=el.get("description", ""),
        review=review,
    )


def _corporate(el: Element) -> FlexEntry:
    raw_kind = _need(el, "type")
    is_split = raw_kind in ("FS", "RS")
    return FlexEntry(
        external_id="A" + _need(el, "transactionID"),
        kind="split" if is_split else "corporate",
        trade_date=_date(el.get("dateTime") or _need(el, "reportDate")),
        currency=_need(el, "currency"),
        quantity=_dec(el, "quantity"),
        amount=_dec(el, "proceeds", "0"),
        instrument=_instrument(el),
        note=el.get("description", ""),
        review=None
        if raw_kind == "FS"
        else "Operación societaria: revisa el coste y si ha cambiado el ISIN.",
    )


def _transfer(el: Element) -> FlexEntry:
    quantity = _dec(el, "quantity", "0")
    if el.get("direction", "").upper() == "OUT":
        quantity = -abs(quantity)
    has_shares = bool(el.get("conid")) and quantity != 0
    return FlexEntry(
        external_id="X" + _need(el, "transactionID"),
        kind="transfer",
        trade_date=_date(el.get("date") or _need(el, "reportDate")),
        currency=_need(el, "currency"),
        quantity=quantity if has_shares else Decimal(0),
        amount=_dec(el, "cashTransfer", "0"),
        instrument=_instrument(el) if has_shares else None,
        note=el.get("description", ""),
        review="Traspaso: falta el coste de compra original." if has_shares else None,
    )


def _rows(statement: Element, section: str, tag: str, levels: tuple[str, ...]) -> list[Element]:
    """Filas de detalle; descarta los subtotales, que duplicarían importes."""
    rows = statement.findall(f"{section}/{tag}")
    return [r for r in rows if r.get("levelOfDetail", "") in ("", *levels)]


def parse(xml: bytes) -> list[FlexStatement]:
    try:
        root = fromstring(xml)
    except (ParseError, DefusedXmlException, ValueError) as exc:
        raise FlexError("El archivo no es un XML válido.") from exc
    if root.tag != "FlexQueryResponse":
        raise FlexError("El archivo no es un informe Flex de Interactive Brokers.")
    out = []
    for st in root.findall("FlexStatements/FlexStatement"):
        for section in ("Trades", "CashTransactions", "OpenPositions"):
            if st.find(section) is None:
                raise FlexError(f"La consulta Flex no incluye la sección {section}.")
        result = FlexStatement(
            _need(st, "accountId"), _date(_need(st, "fromDate")), _date(_need(st, "toDate")),
            missing=[s for s in ("CorporateActions", "Transfers") if st.find(s) is None],
        )
        for el in _rows(st, "Trades", "Trade", ("EXECUTION",)):
            result.entries += _trade(el)
        result.entries += [
            _cash(e) for e in _rows(st, "CashTransactions", "CashTransaction", ("DETAIL",))
        ]
        result.entries += [
            _corporate(e) for e in _rows(st, "CorporateActions", "CorporateAction", ("DETAIL",))
        ]
        result.entries += [
            _transfer(e) for e in _rows(st, "Transfers", "Transfer", ("TRANSFER", "DETAIL"))
        ]
        for el in _rows(st, "OpenPositions", "OpenPosition", ("SUMMARY",)):
            cost = _dec(el, "costBasisMoney") if el.get("costBasisMoney") else None
            result.positions.append(
                FlexPosition(_instrument(el), _dec(el, "position"), _dec(el, "markPrice"), cost)
            )
        report = st.find("CashReport")
        if report is not None:
            result.cash = {
                _need(el, "currency"): _dec(el, "endingCash")
                for el in report.findall("CashReportCurrency")
                if el.get("currency") != "BASE_SUMMARY"
            }
        ids = [e.external_id for e in result.entries]
        if len(ids) != len(set(ids)):
            raise FlexError("El informe contiene operaciones con el identificador repetido.")
        conids = [p.instrument.conid for p in result.positions]
        if len(conids) != len(set(conids)):
            raise FlexError("El informe repite posiciones. Pide las posiciones en modo resumen.")
        out.append(result)
    if not out:
        raise FlexNoAccounts("El informe no contiene ninguna cuenta.")
    return out


def _call(
    client: httpx.Client, path: str, token: str, query: str, period: dict[str, str]
) -> Element | bytes:
    try:
        response = client.get(
            f"{BASE_URL}/{path}",
            params={"t": token, "q": query, "v": "3", **period},
            headers={"User-Agent": "cartera/0.1"},
        )
        response.raise_for_status()
    except httpx.HTTPError as exc:
        # El mensaje original de httpx incluye la URL, y la URL lleva la clave.
        raise FlexError(f"No se pudo conectar con Interactive Brokers ({type(exc).__name__}).") \
            from None
    try:
        root = fromstring(response.content)
    except (ParseError, DefusedXmlException, ValueError):
        raise FlexError("Interactive Brokers devolvió una respuesta no válida.") from None
    return response.content if root.tag == "FlexQueryResponse" else root


def download(
    token: str,
    query_id: str,
    client: httpx.Client | None = None,
    sleep: Callable[[float], None] = time.sleep,
    attempts: int = 8,
    period: tuple[date, date] | None = None,
) -> bytes:
    """Pide el informe y espera a que esté listo, respetando el límite de peticiones.

    `period` sustituye las fechas de la consulta; Interactive Brokers admite hasta 365 días.
    """
    client = client or httpx.Client(timeout=60)
    path, query = "SendRequest", query_id
    dates = {"fd": f"{period[0]:%Y%m%d}", "td": f"{period[1]:%Y%m%d}"} if period else {}
    for attempt in range(attempts):
        if attempt:
            sleep(10)
        answer = _call(client, path, token, query, dates)
        if isinstance(answer, bytes):
            return answer
        code = answer.findtext("ErrorCode", "")
        if answer.findtext("Status") == "Success" and path == "SendRequest":
            path, query = "GetStatement", answer.findtext("ReferenceCode", "")
            dates = {}
        elif code not in RETRY_CODES:
            # El texto original es externo: no se muestra, por si citara la clave o la cuenta.
            reason = REJECTIONS.get(code, "Consulta ese código en la ayuda de Flex Web Service.")
            code = code if code.isdecimal() else "sin código"
            raise FlexRejected(
                code, f"Interactive Brokers rechazó la petición ({code}). {reason}"
            )
    raise FlexError("El informe no estuvo listo a tiempo. Se volverá a intentar en la próxima.")
