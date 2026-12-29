"""Notas de prensa y movimientos de insiders publicados por la SEC de EE. UU.

Se baja el índice diario de toda la SEC y, de él, los documentos de todas las compañías del
catálogo. Este módulo no consulta la cartera ni la lista de seguimiento: las peticiones son las
mismas para cualquiera, así que no revelan qué valores interesan. El cruce se hace en las pantallas.
"""

import logging
import re
import threading
import time
from collections.abc import Callable, Collection
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from html.parser import HTMLParser
from xml.etree.ElementTree import Element, ParseError

import httpx
from defusedxml import DefusedXmlException
from defusedxml.ElementTree import fromstring
from sqlalchemy import func, select
from sqlalchemy import update as sql_update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from . import accounts, companies, keys, refresh
from .db import describe, engine
from .models import InsiderTrade, SecAccounts, SecCompany, SecDay, SecFiling, SecRun

HOST = "https://www.sec.gov"
DATA = "https://data.sec.gov"  # las cuentas, también de la SEC
LOCK = 7_625_003
NEWS = {"8-K", "8-K/A", "6-K", "6-K/A"}
INSIDERS = {"4", "4/A", "5", "5/A"}
FIRST_DAYS = 30  # lo que se trae la primera vez
MAX_BYTES = 4_000_000  # detrás de los textos suelen ir imágenes, que no hacen falta
MAX_INDEX = 40_000_000
MAX_TEXT = 60_000
ACCOUNTS_DAYS = 7  # cada cuánto se vuelven a pedir las cuentas de una compañía
# La SEC admite 10 peticiones por segundo; con esta pausa se queda por debajo de 5.
PAUSE = 0.2

log = logging.getLogger(__name__)
_pause: Callable[[float], None] = time.sleep


class SecError(Exception):
    """Mensaje apto para el usuario."""


def contact() -> str | None:
    """Correo con el que la SEC pide identificarse. Sin él, no se conecta."""
    return valid_contact(keys.get("SEC_CONTACT"))


def valid_contact(value: str) -> str | None:
    return value if re.fullmatch(r"[\w.+-]+@[\w-]+(\.[\w-]+)+", value, re.ASCII) else None


# --- Descarga ----------------------------------------------------------------------------------


class Missing(Exception):
    pass


def _get(
    client: httpx.Client, path: str, limit: int, cut: bool = False, host: str = HOST
) -> bytes:
    """Descarga hasta `limit`. Si `cut`, lo que pase de ahí se deja; si no, es un error."""
    _pause(PAUSE)
    with client.stream("GET", host + path) as response:
        if response.status_code == 404:
            raise Missing
        if response.status_code in (403, 429):
            raise SecError("La SEC ha rechazado la conexión. Revisa SEC_CONTACT o espera un rato.")
        if response.status_code != 200:
            raise SecError(f"La SEC respondió con el error {response.status_code}.")
        content = bytearray()
        for chunk in response.iter_bytes():
            content += chunk
            if len(content) > limit:
                if cut:
                    break
                raise SecError("La SEC envió un archivo más grande de lo esperado.")
    return bytes(content[:limit])


def _json(content: bytes) -> dict:
    data = httpx.Response(200, content=content).json()
    if not isinstance(data, dict):
        raise ValueError
    return data


def match_companies(listed: dict) -> dict[int, str]:
    """Número de la SEC de cada compañía del catálogo, por símbolo y nombre o por nombre exacto."""
    out: dict[int, str] = {}
    catalog = companies.catalog().values()
    by_symbol = {s: c for c in catalog for market, s in c.listings if market == "US"}
    by_name = {frozenset(companies.words(c.name) - companies.LEGAL): c for c in catalog}
    for row in listed.values():
        name = str(row["title"])
        found = by_symbol.get(companies.ticker(str(row["ticker"])))
        if found is None or not companies.same_name(name, found.name):
            found = by_name.get(frozenset(companies.words(name) - companies.LEGAL))
        if found:
            out[int(row["cik_str"])] = found.key
    return out


@dataclass(frozen=True)
class Listed:
    cik: int
    form: str
    path: str

    @property
    def accession(self) -> str:
        return self.path.rsplit("/", 1)[1].removesuffix(".txt")


def read_index(content: bytes, ciks: Collection[int]) -> list[Listed]:
    """Documentos de esas compañías en el índice de un día. Cada uno, una sola vez."""
    found: dict[str, Listed] = {}
    for line in content.decode("latin-1").splitlines():
        parts = line.split("|")
        if len(parts) != 5 or not parts[0].isdecimal() or int(parts[0]) not in ciks:
            continue
        form, path = parts[2].strip(), parts[4].strip()
        if form in NEWS | INSIDERS and re.fullmatch(r"edgar/data/\d+/\d{10}-\d\d-\d{6}\.txt", path):
            found.setdefault(path, Listed(int(parts[0]), form, path))
    return list(found.values())


# --- Lectura de los documentos -----------------------------------------------------------------

BLOCKS = {"p", "div", "br", "tr", "li", "h1", "h2", "h3", "h4", "h5", "h6", "table", "ul", "hr"}
SKIPPED = {"script", "style", "title", "ix:header"}


class _Text(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.skipping = 0

    def handle_starttag(self, tag: str, attrs: list) -> None:
        self.skipping += tag in SKIPPED
        if tag in BLOCKS:
            self.parts.append("\n")
        elif tag in ("td", "th"):
            self.parts.append(" ")

    def handle_endtag(self, tag: str) -> None:
        if tag in SKIPPED and self.skipping:
            self.skipping -= 1
        if tag in BLOCKS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self.skipping:
            # Un salto de línea dentro de un párrafo de HTML es solo un espacio.
            self.parts.append(re.sub(r"\s+", " ", data))


def plain(body: str) -> str:
    if re.search(r"<(html|body|p|div|table)\b", body[:5000], re.I):
        parser = _Text()
        parser.feed(body)
        parser.close()
        body = "".join(parser.parts)
    lines = [re.sub(r"[^\S\n]+", " ", x).strip() for x in body.replace("\x00", "").splitlines()]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


# Líneas que van delante del titular.
_NOT_TITLE = re.compile(
    r"exhibit|^ex-|news release|press release|for immediate|tsx|nyse|nasdaq|asx:|aim:|otc"
    r"|not for distribution|united states newswire|^page \d|forward.looking|www\.|@"
    r"|^\(?all (amounts|dollar|figures)|^(tel|fax|telephone|for further information|contact)\b"
    r"|exchange commission|exchange act|^date of report|^form \d|stock symbol"
    r"|^item \d|\([“\"]"
    # Una dirección postal, con el número delante o detrás.
    r"|\d.*\b(suite|floor|street|st|avenue|ave|road|boulevard|blvd|drive)\b"
    r"|\b(suite|floor|street|avenue|road|boulevard|blvd)\b.*\d"
    r"|\b[A-Z]\d[A-Z] ?\d[A-Z]\d\b|\b[A-Z]{2} \d{5}\b",
    re.I,
)
# La portada de un formulario, un certificado o una carta: no hay titular que buscar.
_NOT_NEWS = re.compile(r"exact name of registrant|^(certificate|consent) of\b|^to:|^dear ", re.I)
# El nombre de la compañía solo, como membrete.
_LETTERHEAD = re.compile(r"\b(corp|corporation|inc|plc|ltd|limited|company)\.?$", re.I)
_VERB = re.compile(
    r"\b(announc|acquir|agree|buy|clos|complet|enter|fil|join|merg|report|sell|sign)", re.I
)
# Así no acaba un titular: sigue en la línea de abajo.
_UNFINISHED = re.compile(r"(,|:|\b(a|an|and|at|by|for|from|in|of|on|or|the|to|with))$", re.I)
_DATELINE = re.compile(
    r"\b(19|20)\d\d\b.{0,60}(--|–|—|/)|\((globe|newsfile|business|cnw|pr news)", re.I
)


def headline(text: str) -> str:
    """El titular, si se reconoce. Es una suposición: siempre se enlaza el original."""
    lines = [x for x in text.splitlines() if x][:40]
    if any(_NOT_NEWS.search(x) for x in lines):
        return ""
    for n, line in enumerate(lines):
        if _DATELINE.search(line):
            return ""  # ya empezó la noticia
        words = len(line.split())
        if words > 25 and line.endswith("."):
            return ""  # un párrafo del texto
        if not 4 <= words <= 45 or _NOT_TITLE.search(line):
            continue
        if words <= 5 and _LETTERHEAD.search(line) and not _VERB.search(line):
            continue
        for more in lines[n + 1:n + 3]:
            if not _UNFINISHED.search(line) or _DATELINE.search(more) or _NOT_TITLE.search(more):
                break
            line = f"{line} {more}"
        return line.rstrip(";,: ")[:300]
    return ""


def _documents(raw: str) -> list[tuple[str, str]]:
    """Tipo y contenido de cada documento que se presentó junto."""
    out = []
    for block in re.findall(r"<DOCUMENT>(.*?)(?:</DOCUMENT>|\Z)", raw, re.S):
        kind = re.search(r"<TYPE>([^\n<]+)", block)
        body = re.search(r"<TEXT>(.*?)(?:</TEXT>|\Z)", block, re.S)
        if kind and body and not re.match(r"\s*(<PDF>|begin \d{3} )", body[1]):
            out.append((kind[1].strip().upper(), body[1]))
    return out


def read_news(raw: str) -> dict:
    """Texto del comunicado: los anexos 99, o el documento principal si no hay."""
    documents = _documents(raw)
    texts = [plain(b) for kind, b in documents if re.match(r"EX-99(\.|$)", kind)]
    texts = [t for t in texts if t] or [plain(b) for kind, b in documents if kind in NEWS]
    text = "\n\n".join(texts)
    return {
        "title": next((h for h in map(headline, texts) if h), ""), "body": text[:MAX_TEXT],
        "cut": len(text) > MAX_TEXT,
        "topics": [t.strip()[:200] for t in re.findall(r"^ITEM INFORMATION:(.+)$", raw, re.M)][:12],
    }


def _value(node: Element, path: str) -> str:
    return (node.findtext(f"{path}/value") or node.findtext(path) or "").strip()


def _number(raw: str) -> Decimal | None:
    try:
        value = Decimal(raw)
    except InvalidOperation:
        return None
    return value if value.is_finite() and abs(value) < Decimal(10) ** 15 else None


def _yes(node: Element, path: str) -> bool:
    return _value(node, path).lower() in ("1", "true")


@dataclass
class Ownership:
    issuer: int
    trades: list[dict] = field(default_factory=list)


def read_ownership(raw: str) -> Ownership:
    """Operaciones de un formulario 4 o 5."""
    block = re.search(r"<XML>(.*?)</XML>", raw, re.S)
    if not block:
        raise ValueError("sin XML")
    root = fromstring(block[1].strip())
    out = Ownership(int(_value(root, "issuer/issuerCik")))
    names, roles = [], []
    for owner in root.iter("reportingOwner"):
        names.append(_value(owner, "reportingOwnerId/rptOwnerName"))
        relation = owner.find("reportingOwnerRelationship")
        if relation is None:
            continue
        title = _value(relation, "officerTitle")
        roles += [
            label for label, is_it in (
                ("Consejero", _yes(relation, "isDirector")),
                (title or "Directivo", _yes(relation, "isOfficer")),
                ("Más del 10 %", _yes(relation, "isTenPercentOwner")),
            ) if is_it
        ]
    planned = _yes(root, "aff10b5One")
    for path, derivative in (
        ("nonDerivativeTable/nonDerivativeTransaction", False),
        ("derivativeTable/derivativeTransaction", True),
    ):
        for t in root.findall(path):
            amounts = "transactionAmounts/"
            side = _value(t, amounts + "transactionAcquiredDisposedCode").upper()
            out.trades.append({
                "person": "; ".join(names)[:300], "role": ", ".join(dict.fromkeys(roles))[:300],
                "security": _value(t, "securityTitle")[:200],
                "trade_date": date.fromisoformat(_value(t, "transactionDate")[:10]),
                "code": _value(t, "transactionCoding/transactionCode")[:2].upper(),
                "acquired": side == "A" if side in ("A", "D") else None,
                "shares": _number(_value(t, amounts + "transactionShares")),
                "price": _number(_value(t, amounts + "transactionPricePerShare")),
                "owned_after": _number(
                    _value(t, "postTransactionAmounts/sharesOwnedFollowingTransaction")
                ),
                "derivative": derivative, "planned": planned,
            })
    return out


# --- Actualización -----------------------------------------------------------------------------


def _save(session: Session, client: httpx.Client, row: Listed, day: date, key: str,
          known: dict[int, str]) -> bool:
    raw = _get(client, f"/Archives/{row.path}", MAX_BYTES, cut=True).decode("utf-8", "replace")
    filing = SecFiling(
        accession=row.accession, company_key=key, cik=row.cik, form=row.form, filed_on=day,
        title="", body="", topics=[], cut=False,
    )
    trades: list[dict] = []
    if row.form in INSIDERS:
        try:
            found = read_ownership(raw)
        except (ParseError, DefusedXmlException, ValueError):
            log.warning("Formulario de la SEC sin entender: %s", row.accession)
            return False
        # Una minera también declara lo que compra de otra: el documento es de la otra.
        if found.issuer not in known:
            return False
        filing.company_key, filing.cik, trades = known[found.issuer], found.issuer, found.trades
    else:
        for name, value in read_news(raw).items():
            setattr(filing, name, value)
    session.add(filing)
    session.flush()
    session.add_all(InsiderTrade(accession=filing.accession, **t) for t in trades)
    return True


def _pending(session: Session, client: httpx.Client, today: date) -> list[tuple[date, str]]:
    """Días publicados y sin leer. El de hoy no está completo hasta la noche."""
    done = set(session.scalars(select(SecDay.day)))
    since = today - timedelta(days=FIRST_DAYS)
    quarters = {(d.year, (d.month + 2) // 3) for d in (since, today - timedelta(days=1))}
    out = []
    for year, quarter in sorted(quarters):
        folder = f"/Archives/edgar/daily-index/{year}/QTR{quarter}/"
        try:
            listing = _json(_get(client, folder + "index.json", MAX_INDEX))
        except Missing:
            continue  # el primer día de un trimestre aún no hay carpeta
        for item in listing["directory"]["item"]:
            name = re.fullmatch(r"master\.(\d{8})\.idx", item["name"])
            if not name:
                continue
            day = datetime.strptime(name[1], "%Y%m%d").date()
            if since <= day < today and day not in done:
                out.append((day, folder + item["name"]))
    return sorted(out, reverse=True)  # lo más reciente, primero


def _retitle(session: Session) -> None:
    """Corrige los titulares guardados con reglas anteriores, sin volver a pedir nada."""
    rows = session.execute(
        select(SecFiling.accession, SecFiling.title, func.left(SecFiling.body, 8000))
        .where(SecFiling.form.in_(NEWS), SecFiling.title != "")
    ).all()
    for accession, title, body in rows:
        better = headline(body)
        # Si no aparece uno mejor, solo se quita el que hoy no se aceptaría.
        if better != title and (better or not headline(title)):
            session.execute(
                sql_update(SecFiling).where(SecFiling.accession == accession).values(title=better)
            )
    session.commit()


def _accounts(session: Session, client: httpx.Client, known: dict[int, str], today: date) -> None:
    """Las cuentas de todo el catálogo. La que no se entiende queda vacía y no frena a las demás."""
    saved = {a.cik: a for a in session.scalars(select(SecAccounts))}
    for cik, old in saved.items():
        if cik not in known:
            session.delete(old)
    for cik, key in known.items():
        last = saved.get(cik)
        if last and last.company_key == key and (today - last.checked_on).days < ACCOUNTS_DAYS:
            continue
        found: dict = {}
        try:
            path = f"/api/xbrl/companyfacts/CIK{cik:010}.json"
            found = accounts.read(_json(_get(client, path, MAX_INDEX, host=DATA)))
        except Missing:
            pass  # no presenta cuentas con etiquetas
        except (ValueError, KeyError, TypeError, AttributeError, InvalidOperation):
            log.warning("Cuentas de la SEC sin entender: %s", cik)
        if last:
            session.delete(last)
            session.flush()
        session.add(SecAccounts(cik=cik, company_key=key, checked_on=today, **found))
        session.commit()


def update(session: Session, email: str, today: date) -> int:
    """Trae lo que falte. Cada día se guarda al acabarlo, así que un corte no pierde lo hecho."""
    new = 0
    with httpx.Client(
        timeout=60, headers={"User-Agent": f"RockVeinPortfolioManager {email}"}
    ) as client:
        known = match_companies(_json(_get(client, "/files/company_tickers.json", MAX_INDEX)))
        if not known:
            raise SecError("No se entiende la lista de compañías de la SEC.")
        session.execute(SecCompany.__table__.delete())  # type: ignore[attr-defined]
        session.execute(insert(SecCompany).on_conflict_do_nothing(), [
            {"cik": cik, "company_key": key} for cik, key in known.items()
        ])
        session.commit()
        for day, path in _pending(session, client, today):
            for row in read_index(_get(client, path, MAX_INDEX), known):
                if session.get(SecFiling, row.accession) is not None:
                    continue
                try:
                    new += _save(session, client, row, day, known[row.cik], known)
                except Missing:
                    continue  # retirado después de publicarse el índice
                session.commit()
            session.add(SecDay(day=day))
            session.commit()
        _retitle(session)
        _accounts(session, client, known, today)
    return new


def _message(exc: Exception) -> str:
    if isinstance(exc, SecError):
        return str(exc)
    if isinstance(exc, Missing):
        return "La SEC no encuentra un archivo que debería estar."
    if isinstance(exc, SQLAlchemyError):
        return f"Error de base de datos ({describe(exc)})."
    if isinstance(exc, httpx.HTTPError):
        return f"No se pudo conectar con la SEC ({type(exc).__name__})."
    return f"No se entiende la respuesta de la SEC ({type(exc).__name__})."


def run(session: Session) -> str | None:
    """Actualiza y deja constancia. Devuelve el error, si lo hay."""
    email = contact()
    if email is None:
        return "Falta SEC_CONTACT o no es un correo."
    new, error = 0, None
    try:
        new = update(session, email, datetime.now(UTC).date())
    except Exception as exc:
        session.rollback()
        error = _message(exc)
    session.add(SecRun(new=new, error=error))
    session.commit()
    return error


def start() -> threading.Thread | None:
    """Actualiza en segundo plano. La primera vez puede tardar varios minutos."""
    lock = refresh.acquire(LOCK)
    if lock is None:
        return None

    def work() -> None:
        try:
            with Session(engine()) as session:
                run(session)
        except Exception as exc:
            log.error("Actualización de la SEC interrumpida: %s", _message(exc))
        finally:
            refresh.release(lock, LOCK)

    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    return thread


# --- Lo que leen las pantallas -----------------------------------------------------------------

CODES = {
    "P": "Compra", "S": "Venta", "A": "Recibe de la compañía", "M": "Ejerce opciones",
    "F": "Entrega para impuestos", "G": "Donación", "D": "Devuelve a la compañía",
    "X": "Ejerce opciones", "C": "Conversión",
}
TOPICS = {
    "Results of Operations and Financial Condition": "Resultados",
    "Entry into a Material Definitive Agreement": "Acuerdo importante",
    "Termination of a Material Definitive Agreement": "Fin de un acuerdo importante",
    "Completion of Acquisition or Disposition of Assets": "Compra o venta cerrada",
    "Unregistered Sales of Equity Securities": "Emisión de acciones",
    "Regulation FD Disclosure": "Comunicación al mercado",
    "Other Events": "Otros hechos",
    "Submission of Matters to a Vote of Security Holders": "Junta de accionistas",
}


def status(session: Session) -> dict:
    return {
        "configured": contact() is not None, "running": refresh.running(session, LOCK),
        "last": session.scalar(select(SecRun).order_by(SecRun.id.desc()).limit(1)),
    }


def topics(filing: SecFiling) -> list[str]:
    return [TOPICS[t] for t in filing.topics if t in TOPICS]


def news(session: Session, keys: Collection[str], limit: int = 10) -> list[SecFiling]:
    return list(session.scalars(
        select(SecFiling).where(SecFiling.company_key.in_(keys), SecFiling.form.in_(NEWS))
        .order_by(SecFiling.filed_on.desc(), SecFiling.accession.desc()).limit(limit)
    ))


def trades(
    session: Session, keys: Collection[str], limit: int = 15, market_only: bool = False
) -> list[tuple[InsiderTrade, SecFiling]]:
    query = select(InsiderTrade, SecFiling).join(
        SecFiling, SecFiling.accession == InsiderTrade.accession
    ).where(SecFiling.company_key.in_(keys))
    if market_only:
        query = query.where(InsiderTrade.code.in_(("P", "S")), InsiderTrade.derivative.is_(False))
    return [(t, f) for t, f in session.execute(
        query.order_by(InsiderTrade.trade_date.desc(), InsiderTrade.id.desc()).limit(limit)
    )]


def covered(session: Session, key: str) -> bool:
    return session.scalar(
        select(SecCompany.cik).where(SecCompany.company_key == key).limit(1)
    ) is not None


def original(filing: SecFiling | SecAccounts) -> str:
    folder = filing.accession.replace("-", "")
    return f"{HOST}/Archives/edgar/data/{filing.cik}/{folder}/{filing.accession}-index.htm"
