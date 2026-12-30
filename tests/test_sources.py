"""Las copias de los documentos que se leyeron en cada análisis."""

import base64

import pytest
from sqlalchemy import func, select

from cartera import agents, ai, sources, studies
from cartera.models import Analysis, AnalysisSource, SourceCopy

from .test_agents import connected, provider, wait  # noqa: F401
from .test_gather import (  # noqa: F401
    ORDER,
    QUOTE,
    TEAM,
    _found,
    _page,
    _reply,
    _text,
    claude,
)
from .test_studies import _latest
from .test_web import _login, client  # noqa: F401

PDF = b"%PDF-1.7\n\x00\xff cuentas"


def _pdf(data):
    return _reply([
        {"type": "web_fetch_tool_result", "tool_use_id": "1", "content": {
            "type": "web_fetch_result", "url": "https://x", "content": {
                "type": "document", "source": {
                    "type": "base64", "media_type": "application/pdf", "data": data}}}},
        _text("Caja.", [{
            "type": "page_location", "cited_text": "Cash of 90 million", "start_page_number": 7}]),
    ])


@pytest.fixture
def done(client, session, provider, claude, wait):  # noqa: F811
    _login(client)
    provider.answers = [
        _found(), _page(body=QUOTE + " <b>Resto</b> de la web."),
        _pdf(base64.b64encode(PDF).decode()), *TEAM,
    ]
    client.post("/analisis", data=ORDER)
    a = _latest(session)
    assert a.status == agents.DONE
    return a


def test_the_documents_can_be_read_from_the_analysis(client, session, provider, done):  # noqa: F811
    web, pdf = agents.sources_of(session, done)
    here = f"/analisis/{done.id}/documentos"
    listed = client.get(f"/analisis/{done.id}?parte=documentos").text
    assert f"{here}/{web.id}" in listed and "PDF completo" in listed and "Texto de la web" in listed

    page = client.get(f"{here}/{web.id}").text
    assert "&lt;b&gt;Resto&lt;/b&gt; de la web." in page and web.url in page
    assert client.get(f"{here}/{web.id}/archivo").status_code == 404

    page = client.get(f"{here}/{pdf.id}").text
    assert f"{here}/{pdf.id}/archivo#page=7" in page and "Cash of 90 million" in page
    file = client.get(f"{here}/{pdf.id}/archivo")
    assert file.content == PDF and file.headers["content-type"] == "application/pdf"
    assert file.headers["content-disposition"].startswith("inline")
    saved = client.get(f"{here}/{pdf.id}/archivo?descargar=1")
    assert saved.headers["content-disposition"].startswith("attachment")
    # Guardar la copia no pide nada más, y a los agentes solo les llegan las citas.
    assert not any("de la web." in str(c["body"]) for c in provider.sent)


def test_copies_are_shared_and_go_with_the_last_analysis(client, session, done):  # noqa: F811
    again = studies.redo(session, done, None)
    assert [s.copy_id for s in agents.sources_of(session, again)] == [
        s.copy_id for s in agents.sources_of(session, done)]

    def kept():
        return session.scalar(select(func.count()).select_from(SourceCopy))

    assert kept() == 2
    client.post(f"/analisis/{done.id}/borrar")
    assert kept() == 2
    client.post(f"/analisis/{again.id}/borrar")
    assert kept() == 0


def test_earlier_analyses_show_what_was_kept(client, session, user):  # noqa: F811
    _login(client)
    a, other = (Analysis(
        user_id=user.id, company="Antigua", share_price=1, currency="CAD", fx=1, status="failed",
        provider="", model="", steps={},
    ) for _ in range(2))
    session.add_all([a, other])
    session.flush()
    source = AnalysisSource(
        analysis_id=a.id, title="Cuentas", url="https://x.example/c.pdf", carried=False,
        body="[Página 2] Uno\n\n[Página 5] Dos\n\ncon hueco",
    )
    session.add(source)
    session.commit()
    assert "Solo el texto que leyeron los agentes" in client.get(f"/analisis/{a.id}").text
    page = client.get(f"/analisis/{a.id}/documentos/{source.id}").text
    assert "No hay copia del archivo original" in page and "Página 5" in page
    assert "/archivo" not in page
    assert client.get(f"/analisis/{a.id}/documentos/{source.id}/archivo").status_code == 404
    assert client.get(f"/analisis/{other.id}/documentos/{source.id}").status_code == 404
    assert [(p.page, p.text) for p in sources.pieces(source)] == [
        (2, "Uno"), (5, "Dos\n\ncon hueco")]


@pytest.mark.parametrize("source", [
    {"type": "base64", "data": "no es base64"},
    {"type": "base64", "data": base64.b64encode(b"<html>").decode()},
    {"type": "text", "data": " \x00"}, {},
])
def test_what_is_not_a_document_is_not_kept(source):
    block = {"type": "web_fetch_tool_result", "content": {"content": {"source": source}}}
    assert ai._copy([block]) is None


def test_a_huge_document_is_not_kept(monkeypatch):
    monkeypatch.setattr(ai, "COPY_BYTES", 10)
    source = {"type": "base64", "data": base64.b64encode(PDF).decode()}
    assert ai._copy([{"type": "web_fetch_tool_result",
                      "content": {"content": {"source": source}}}]) is None
