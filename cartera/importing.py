"""Guarda en la base de datos lo leído de un informe Flex.

Importar dos veces el mismo informe no cambia nada. Si un apunte ya guardado llega con otros
importes, no se sobrescribe: se marca para revisión.
"""

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from .flex import FlexEntry, FlexInstrument, FlexStatement
from .models import (
    Account,
    BrokerCash,
    BrokerPosition,
    BrokerReport,
    Entry,
    ImportRun,
    Instrument,
    Price,
)

# Aviso de versiones anteriores. Al reimportar, la comisión llega en su propio apunte.
OLD_COMMISSION_REVIEW = "La comisión está en otra divisa y no se ha sumado al importe."


def _account(session: Session, user_id: int, ref: str) -> Account:
    account = session.scalar(
        select(Account).where(Account.user_id == user_id, Account.external_ref == ref)
    )
    if account is None:
        account = Account(
            user_id=user_id, name=f"Interactive Brokers ···{ref[-4:]}", kind="ibkr",
            external_ref=ref,
        )
        session.add(account)
        session.flush()
    return account


def _instrument(
    session: Session, user_id: int, data: FlexInstrument, latest: bool
) -> Instrument:
    found = session.scalar(
        select(Instrument).where(Instrument.user_id == user_id, Instrument.conid == data.conid)
    )
    if found is None:
        found = Instrument(user_id=user_id, conid=data.conid)
        session.add(found)
    elif not latest:
        return found  # un informe antiguo no debe devolver el símbolo que tenía entonces
    # El símbolo o el nombre pueden cambiar; la clasificación del usuario no se toca.
    found.symbol = data.symbol
    found.name = data.name or found.name or ""
    found.exchange = data.exchange or found.exchange or ""
    found.currency = data.currency
    found.isin = data.isin or found.isin
    found.asset_class = data.asset_class
    found.multiplier = data.multiplier
    session.flush()
    return found


def _differs(old: Entry, new: FlexEntry) -> bool:
    return (old.kind, old.trade_date, old.quantity, old.amount, old.currency) != (
        new.kind, new.trade_date, new.quantity, new.amount, new.currency,
    )


def import_statements(
    session: Session, user_id: int, statements: list[FlexStatement], source: str
) -> dict:
    summary: dict = {"new": 0, "known": 0, "changed": 0, "review": 0, "positions": 0}
    summary["missing"] = sorted({name for st in statements for name in st.missing})
    for st in statements:
        account = _account(session, user_id, st.account_ref)
        newest = session.scalar(
            select(func.max(BrokerReport.report_date)).where(BrokerReport.account_id == account.id)
        )
        latest = newest is None or st.to_date >= newest
        for data in st.entries:
            inst = (
                _instrument(session, user_id, data.instrument, latest)
                if data.instrument else None
            )
            old = session.scalar(
                select(Entry).where(
                    Entry.account_id == account.id, Entry.external_id == data.external_id
                )
            )
            if old is not None:
                summary["known"] += 1
                if old.review == OLD_COMMISSION_REVIEW and data.review is None:
                    old.review = None
                if _differs(old, data):
                    summary["changed"] += 1
                    old.review = "Interactive Brokers envía ahora otros datos para este apunte."
                continue
            session.add(
                Entry(
                    account_id=account.id,
                    instrument_id=inst.id if inst else None,
                    kind=data.kind,
                    trade_date=data.trade_date,
                    quantity=data.quantity,
                    price=data.price,
                    amount=data.amount,
                    fees=data.fees,
                    currency=data.currency,
                    source="flex",
                    external_id=data.external_id,
                    note=data.note,
                    review=data.review,
                )
            )
            summary["new"] += 1
            summary["review"] += data.review is not None

        # La foto del bróker sí se sustituye: es su última palabra para esa fecha.
        same_day = {"account_id": account.id, "report_date": st.to_date}
        previous = session.get(BrokerReport, (account.id, st.to_date))
        starts = [st.from_date, previous.from_date if previous else None]
        session.execute(delete(BrokerPosition).filter_by(**same_day))
        session.execute(delete(BrokerCash).filter_by(**same_day))
        session.execute(delete(BrokerReport).filter_by(**same_day))
        session.add(
            BrokerReport(
                **same_day, has_cash=st.cash is not None, from_date=min(d for d in starts if d)
            )
        )
        for pos in st.positions:
            inst = _instrument(session, user_id, pos.instrument, latest)
            session.add(
                BrokerPosition(
                    **same_day, instrument_id=inst.id, quantity=pos.quantity, cost=pos.cost
                )
            )
            price = insert(Price).values(
                instrument_id=inst.id, price_date=st.to_date, close=pos.mark_price, source="ibkr"
            )
            session.execute(
                price.on_conflict_do_update(
                    index_elements=["instrument_id", "price_date"],
                    set_={"close": price.excluded.close, "source": "ibkr"},
                )
            )
            summary["positions"] += 1
        for currency, amount in (st.cash or {}).items():
            session.add(BrokerCash(**same_day, currency=currency, amount=amount))
    session.add(ImportRun(user_id=user_id, source=source, ok=True, summary=summary))
    session.flush()
    return summary
