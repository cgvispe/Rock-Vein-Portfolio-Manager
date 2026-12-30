"""Noticias e insiders de la SEC con un servidor simulado: ninguna prueba sale a Internet."""

import json
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import httpx
import pytest
from sqlalchemy import select

from cartera import jobs, notes, sec
from cartera.models import InsiderTrade, NoteReview, SecAccounts, SecDay, SecFiling, SecRun, Watch

from .test_agents import Provider, connected  # noqa: F401
from .test_companies import HUDBAY
from .test_web import _login, client  # noqa: F401

CIK, HUDBAY_CIK = 1009001, 1322422
NOTE = f"edgar/data/{CIK}/0001009001-26-000010.txt"
FORM4 = f"edgar/data/{CIK}/0001009001-26-000011.txt"
TICKERS = {
    "0": {"cik_str": CIK, "ticker": "CCJ", "title": "CAMECO CORP"},
    "1": {"cik_str": HUDBAY_CIK, "ticker": "HBM", "title": "HUDBAY MINERALS INC."},
    "2": {"cik_str": 5, "ticker": "AAPL", "title": "Apple Inc."},
}
NEWS = """<SEC-HEADER>
CONFORMED SUBMISSION TYPE:\t6-K
</SEC-HEADER>
<DOCUMENT>
<TYPE>6-K
<TEXT>
<html><body><p>FORM 6-K REPORT OF FOREIGN PRIVATE ISSUER</p></body></html>
</TEXT>
</DOCUMENT>
<DOCUMENT>
<TYPE>EX-99.1
<TEXT>
<html><head><title>x</title><style>p{}</style></head><body><p>Exhibit 99.1</p>
<p>TSX: CCO</p><p>Ficticia Announces 12 Metres of
Uranium &amp; Gold</p>
<p>Saskatoon, December 1, 2026 -- The hole returned <b>12 metres</b> at 3.1% U3O8.</p>
<p>&lt;script&gt;alert(1)&lt;/script&gt;</p></body></html>
</TEXT>
</DOCUMENT>
<DOCUMENT>
<TYPE>GRAPHIC
<TEXT>
begin 644 logo.jpg
</TEXT>
</DOCUMENT>
"""


def _trade(code, side, shares, price, tag="nonDerivative"):
    return f"""<{tag}Transaction><securityTitle><value>Common</value></securityTitle>
<transactionDate><value>2026-12-0{len(code)}</value></transactionDate>
<transactionCoding><transactionCode>{code}</transactionCode></transactionCoding>
<transactionAmounts><transactionShares><value>{shares}</value></transactionShares>
<transactionPricePerShare>{price}</transactionPricePerShare>
<transactionAcquiredDisposedCode><value>{side}</value></transactionAcquiredDisposedCode>
</transactionAmounts><postTransactionAmounts><sharesOwnedFollowingTransaction><value>1500</value>
</sharesOwnedFollowingTransaction></postTransactionAmounts></{tag}Transaction>"""


def _form4(issuer=CIK):
    return f"""<DOCUMENT><TYPE>4<TEXT><XML>
<?xml version="1.0"?><ownershipDocument><issuer><issuerCik>{issuer:010}</issuerCik></issuer>
<reportingOwner><reportingOwnerId><rptOwnerName>Persona Ficticia</rptOwnerName></reportingOwnerId>
<reportingOwnerRelationship><isDirector>1</isDirector><isOfficer>true</isOfficer>
<officerTitle>CEO</officerTitle></reportingOwnerRelationship></reportingOwner>
<aff10b5One>1</aff10b5One><nonDerivativeTable>
{_trade("P", "A", 500, "<value>42.5</value>")}
{_trade("F", "D", 20, '<footnoteId id="F1"/>')}</nonDerivativeTable>
<derivativeTable>{_trade("M", "D", 10, "<value>0</value>", "derivative")}</derivativeTable>
</ownershipDocument></XML></TEXT></DOCUMENT>"""


class Server:
    """Contesta como la SEC y apunta lo que se le pide."""

    def __init__(self):
        self.day = datetime.now(UTC).date() - timedelta(days=1)
        self.asked, self.agents, self.fail, self.facts = [], set(), {}, {}
        self.files = {f"/Archives/{NOTE}": NEWS, f"/Archives/{FORM4}": _form4()}

    def __call__(self, request):
        path = request.url.path
        self.asked.append(path)
        self.agents.add(request.headers["user-agent"])
        accounts = path.startswith("/api/xbrl/companyfacts/")
        assert request.url.host == ("data.sec.gov" if accounts else "www.sec.gov")
        if path in self.facts:
            return httpx.Response(200, json=self.facts[path])
        if path in self.fail:
            return httpx.Response(self.fail[path])
        if path == "/files/company_tickers.json":
            return httpx.Response(200, json=TICKERS)
        quarter = f"/{self.day.year}/QTR{(self.day.month + 2) // 3}/"
        if path.endswith("index.json"):
            today = datetime.now(UTC).date()
            names = [f"master.{d:%Y%m%d}.idx" for d in (self.day, today, date(2020, 1, 2))]
            items = [{"name": n} for n in [*names, "form.x.idx"]] if quarter in path else []
            return httpx.Response(200, json={"directory": {"item": items}})
        if path.endswith(f"master.{self.day:%Y%m%d}.idx"):
            stamp = f"{self.day:%Y%m%d}"
            return httpx.Response(200, text="\n".join([
                "Description: Daily Index", "CIK|Company Name|Form Type|Date Filed|File Name",
                "-----", f"{CIK}|CAMECO CORP|6-K|{stamp}|{NOTE}",
                f"{CIK}|CAMECO CORP|4|{stamp}|{FORM4}", f"99|PERSONA|4|{stamp}|{FORM4}",
                f"{CIK}|CAMECO CORP|SC 13G|{stamp}|edgar/data/1/0000000001-26-000001.txt",
                f"5|Apple Inc.|8-K|{stamp}|edgar/data/5/0000000005-26-000001.txt",
                f"{CIK}|CAMECO CORP|6-K|{stamp}|../../otro",
            ]))
        return httpx.Response(200, text=self.files[path]) if path in self.files \
            else httpx.Response(404)


@pytest.fixture
def server(monkeypatch):
    found, real = Server(), httpx.Client
    monkeypatch.setenv("SEC_CONTACT", "contacto@example.com")
    monkeypatch.setattr(sec, "_pause", lambda s: None)
    monkeypatch.setattr(
        sec.httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(found), **kw)
    )
    return found


def test_downloads_news_and_trades_once(session, server):
    assert sec.run(session) is None
    note = session.get(SecFiling, "0001009001-26-000010")
    assert note.title == "Ficticia Announces 12 Metres of Uranium & Gold"
    assert "12 metres at 3.1% U3O8" in note.body and "p{}" not in note.body
    buy, tax, option = session.scalars(select(InsiderTrade).order_by(InsiderTrade.id)).all()
    assert (buy.person, buy.role) == ("Persona Ficticia", "Consejero, CEO")
    assert (buy.code, buy.acquired, buy.shares, buy.price) == ("P", True, 500, Decimal("42.5"))
    assert buy.planned and buy.owned_after == 1500
    assert (tax.code, tax.acquired, tax.price) == ("F", False, None) and option.derivative
    assert server.agents == {"RockVeinPortfolioManager contacto@example.com"}
    before = len(server.asked)
    assert sec.run(session) is None
    assert all("edgar/data" not in p and ".idx" not in p for p in server.asked[before:])


def test_portfolio_does_not_change_what_is_asked(client, session, server):  # noqa: F811
    """La SEC recibe lo mismo de quien no tiene nada y de quien tiene o sigue algo."""
    sec.run(session)
    alone = server.asked[:]
    for table in (InsiderTrade, SecFiling, SecDay, SecAccounts):
        session.execute(table.__table__.delete())
    session.commit()
    _login(client)
    client.post("/importar/flex", files={"archivo": ("i.xml", HUDBAY)})
    client.post("/seguimiento", data={"clave": "cameco"})
    server.asked.clear()
    sec.run(session)
    assert server.asked == alone


def test_failure_keeps_the_day_pending(session, server):
    server.fail[f"/Archives/{FORM4}"] = 403
    assert "rechazado" in sec.run(session)
    assert session.scalars(select(SecDay)).all() == []
    assert session.get(SecFiling, "0001009001-26-000010")  # lo hecho no se pierde
    server.fail[f"/Archives/{FORM4}"] = 404  # retirado: no bloquea el resto
    assert sec.run(session) is None
    assert session.scalars(select(SecDay.day)).all() == [server.day]


def test_accounts_of_the_whole_catalog(session, server):
    path = f"/api/xbrl/companyfacts/CIK{CIK:010}.json"
    server.facts[path] = {"facts": {"dei": {"EntityCommonStockSharesOutstanding": {"units": {
        "shares": [{"end": "2026-10-30", "val": 7, "accn": "0001-26-1", "filed": "2026-11-01"}],
    }}}}}
    assert sec.run(session) is None
    # También se guarda la que no presenta cuentas, para no pedirla cada día.
    assert {a.cik: a.shares for a in session.scalars(select(SecAccounts))} == {
        CIK: 7, HUDBAY_CIK: None}
    server.asked.clear()
    sec.run(session)
    assert not any("companyfacts" in p for p in server.asked)
    for a in session.scalars(select(SecAccounts)):
        a.checked_on -= timedelta(days=7)
    session.commit()
    server.facts[path] = {"facts": []}  # ha cambiado el formato: vacío, sin parar a las demás
    assert sec.run(session) is None
    session.expire_all()
    assert session.get(SecAccounts, CIK).shares is None
    assert len([p for p in server.asked if "companyfacts" in p]) == 2


def test_filing_about_another_company(session, server):
    """Una minera del catálogo que declara acciones de otra que no lo es."""
    server.files[f"/Archives/{FORM4}"] = _form4(issuer=77)
    assert sec.run(session) is None
    assert session.scalars(select(InsiderTrade)).all() == []
    server.files[f"/Archives/{FORM4}"] = "<XML><!DOCTYPE a [<!ENTITY b 'c'>]><a>&b;</a></XML>"
    session.execute(SecDay.__table__.delete())
    session.commit()
    assert sec.run(session) is None


def test_off_without_contact(client, session, monkeypatch, server, capsys):  # noqa: F811
    _login(client)
    monkeypatch.setenv("NEWS_FEEDS", "no")
    for value in ("", "no-es-un-correo", "a@b.es\nX: y"):
        monkeypatch.setenv("SEC_CONTACT", value)
        assert sec.contact() is None
    assert "apagada" in client.post("/noticias/actualizar").text
    monkeypatch.setattr(jobs, "_portfolio", lambda: 0)
    assert jobs.daily() == 0 and "no se conecta" in capsys.readouterr().out
    assert server.asked == []


def test_screens(client, session, server, monkeypatch):  # noqa: F811
    _login(client)
    client.post("/seguimiento", data={"clave": "cameco"})
    assert "Todavía no se ha descargado" in client.get("/seguimiento").text
    threads, start = [], sec.start
    monkeypatch.setattr(sec, "start", lambda: threads.append(start()) or threads[-1])
    client.post("/noticias/actualizar")
    threads[0].join(20)
    assert session.scalars(select(SecRun)).one().error is None
    page = client.get("/seguimiento").text
    assert "Uranium &amp; Gold" in page and "Persona Ficticia" in page
    assert "Entrega para impuestos" not in page  # en el resumen, solo compras y ventas
    own = client.get(f"/seguimiento/{session.scalars(select(Watch.id)).one()}").text
    assert "Entrega para impuestos" in own and "Plan fijado de antemano" in own
    note = client.get("/noticias/0001009001-26-000010").text
    assert "&lt;script&gt;" in note and "<script>alert" not in note
    assert "/ajustes?abrir=ia#ia" in note
    assert client.get("/noticias/0001009001-26-000011").status_code == 404


def test_ai_reads_a_note(client, session, server, connected, monkeypatch):  # noqa: F811
    sec.run(session)
    _login(client)
    url = "/noticias/0001009001-26-000010"
    page = client.get(url).text
    assert "USD como mucho" in page and "es una pista" in page
    answer = {
        "titular": "Un sondeo bueno.", "resumen": "Corto.", "importancia": "media", "motivo": "x",
        "datos": [{"dato": "12 m", "cita": "returned 12 metres at 3.1%"},
                  {"dato": "99 m", "cita": "returned 99 metres"}],
        "cautelas": ["No dice el ancho real."], "faltan": [],
    }
    provider = Provider([json.dumps(answer), "esto no es JSON"])
    monkeypatch.setattr("cartera.ai.httpx.post", provider)
    page = client.post(f"{url}/analizar").text
    assert "Un sondeo bueno." in page and page.count("no te fíes") == 1
    sent = json.dumps(provider.sent[0]["body"])
    assert "Cameco" in sent and "ana@example.com" not in sent
    assert "respuesta válida" in client.post(f"{url}/analizar").text
    review = session.scalars(select(NoteReview)).one()
    monkeypatch.setenv("AI_MAX_USD", "0.0001")
    note = session.get(SecFiling, "0001009001-26-000010")
    assert notes.estimate(notes.ai.settings_for(_user(session)), "Cameco", note) > 0
    assert "gasto máximo" in client.post(f"{url}/analizar").text
    assert "Lectura borrada" in client.post(f"/noticias/lecturas/{review.id}/borrar").text


def _user(session):
    return session.scalars(select(notes.User)).one()


LONG = "The Company announces that it has completed the previously announced drilling " \
    "programme at its fictitious project and that all of the results were received on time today."


@pytest.mark.parametrize("lines, expected", [
    # Titular partido en dos líneas.
    (["News Release", "FICTICIA ANNOUNCES THE CLOSING OF THE", "INVENTED RESOURCES ACQUISITION",
      "DENVER - Ficticia Inc. announced"],
     "FICTICIA ANNOUNCES THE CLOSING OF THE INVENTED RESOURCES ACQUISITION"),
    # Membrete con dirección y teléfono.
    (["Ficticia Gold Mining Corporation", "Blue Square, 1 Invented Street, Suite 100",
      "Toronto, Ontario, Canada A1A 1A1", "Telephone: 555 0100 or 555 0101",
      "Ficticia Announces Renewal of Its Share Buyback"],
     "Ficticia Announces Renewal of Its Share Buyback"),
    (["Stock Symbol: FIC", "For further information: Investor Relations",
      "FICTICIA ANNOUNCES INVESTMENT IN", "INVENTED MINERALS CORP."],
     "FICTICIA ANNOUNCES INVESTMENT IN INVENTED MINERALS CORP."),
    # Lo que acaba en «Corp.» también puede ser la noticia.
    (["Ficticia Acquires Invented Corp."], "Ficticia Acquires Invented Corp."),
    # Sin titular: la portada de un formulario, un certificado y un párrafo.
    (["SECURITIES AND EXCHANGE COMMISSION", "FICTICIA MINING COMPANY OF NEVADA",
      "(Exact name of registrant as specified in its charter)"], ""),
    (["CERTIFICATE OF QUALIFIED PERSON", "This certificate applies to the technical report"], ""),
    (["Director Shareholding Notification", LONG, "A copy of the notification is below"], ""),
])
def test_headline(lines, expected):
    assert sec.headline("\n\n".join(lines)) == expected


def test_old_headlines_are_corrected(session):
    def add(number, title, body):
        session.add(SecFiling(
            accession=f"0000000000-26-00000{number}", company_key="ficticia", cik=1, form="6-K",
            filed_on=date(2026, 12, 1), title=title, body=body, cut=False, topics=[],
        ))

    add(1, "Blue Square, 1 Invented Street",
        "Blue Square, 1 Invented Street\nFicticia Sells Its Mine")
    add(2, "Certificate of qualified person", "Certificate of qualified person\nI am an engineer")
    add(3, "Ficticia Finds More Gold Again", "Texto sin titular")  # venía de otro anexo
    session.commit()
    sec._retitle(session)
    titles = session.scalars(select(SecFiling.title).order_by(SecFiling.accession)).all()
    assert titles == ["Ficticia Sells Its Mine", "", "Ficticia Finds More Gold Again"]
