from datetime import date
from decimal import Decimal

import httpx
import pytest

from cartera import flex

from .conftest import FLEX


def test_reads_detail_rows_only():
    (st,) = flex.parse(FLEX)
    assert (st.account_ref, st.to_date) == ("U0000001", date(2026, 12, 23))
    assert [e.external_id for e in st.entries] == [
        "T501", "T502", "T503", "T504", "T504-comision", "C601", "C602", "C603", "A701",
    ]
    assert [e.kind for e in st.entries] == [
        "buy", "sell", "buy", "fx", "fee", "dividend", "withholding", "deposit", "split",
    ]
    assert len(st.positions) == 2
    assert st.cash == {"EUR": Decimal(3998), "USD": Decimal(-1984)}


def test_trade_amount_includes_commission():
    buy, sell = flex.parse(FLEX)[0].entries[:2]
    assert (buy.amount, buy.fees) == (Decimal(-1505), Decimal(5))
    assert (sell.amount, sell.quantity) == (Decimal(795), Decimal(-400))


def test_commission_in_other_currency_is_its_own_entry():
    trade, fee = flex.parse(FLEX)[0].entries[3:5]
    assert (trade.amount, trade.currency, trade.review) == (Decimal(1600), "CAD", None)
    assert (fee.kind, fee.amount, fee.currency) == ("fee", Decimal(-2), "EUR")
    assert fee.external_id != trade.external_id


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        (b'transactionID="501"', b"", "transactionID"),
        (b'transactionID="502"', b'transactionID="501"', "repetido"),
        (b'quantity="1000"', b'quantity="NaN"', "no es un"),
        (b"CashTransactions", b"Otra", "CashTransactions"),
        (b'toDate="20261223"', b'toDate="23/12/2026"', "Fecha no reconocida"),
    ],
)
def test_rejects_incomplete_reports(old, new, message):
    with pytest.raises(flex.FlexError, match=message):
        flex.parse(FLEX.replace(old, new))


@pytest.mark.parametrize(
    "xml",
    [
        b"no es xml",
        b"<html/>",
        b'<!DOCTYPE a [<!ENTITY x "y">]><FlexQueryResponse>&x;</FlexQueryResponse>',
    ],
)
def test_rejects_other_files(xml):
    with pytest.raises(flex.FlexError):
        flex.parse(xml)


def _client(answers):
    seen = []

    def handler(request):
        seen.append(request.url)
        return answers.pop(0)

    return httpx.Client(transport=httpx.MockTransport(handler)), seen


def _status(text):
    return httpx.Response(200, text=f"<FlexStatementResponse>{text}</FlexStatementResponse>")


def test_download_waits_until_ready():
    client, seen = _client(
        [
            _status("<Status>Success</Status><ReferenceCode>99</ReferenceCode>"),
            _status("<Status>Warn</Status><ErrorCode>1019</ErrorCode>"),
            httpx.Response(200, content=FLEX),
        ]
    )
    waits = []
    assert flex.download("clave", "7", client, waits.append) == FLEX
    assert [u.path.rsplit("/", 1)[1] for u in seen] == [
        "SendRequest", "GetStatement", "GetStatement",
    ]
    assert seen[1].params["q"] == "99"
    assert waits == [10, 10]


def test_download_stops_on_expired_token():
    client, _ = _client([_status("<Status>Fail</Status><ErrorCode>1012</ErrorCode>")])
    with pytest.raises(flex.FlexError, match="1012"):
        flex.download("clave", "7", client, lambda _: None)


def test_download_error_never_shows_the_token():
    client, _ = _client([httpx.Response(500)])
    with pytest.raises(flex.FlexError) as info:
        flex.download("clave-secreta", "7", client, lambda _: None)
    assert "clave-secreta" not in str(info.value)
    assert info.value.__suppress_context__
