"""Garantías de privacidad que no deben romperse sin que alguien lo decida."""

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from cartera import companies, config, flex, importing, jobs, portfolio, refresh, web
from cartera.models import Entry, ImportRun

from .conftest import FLEX, TODAY
from .test_web import ORIGIN, _login, client  # noqa: F401

# Cada servicio nuevo que reciba peticiones debe estar aprobado en docs/seguridad.md.
APPROVED_HOSTS = {
    "www.ecb.europa.eu", "ndcdyn.interactivebrokers.com", "www.sec.gov", "finnhub.io",
    "ws.finnhub.io",  # su canal continuo, aprobado por el responsable el 31/12/2026
    "data.sec.gov",  # las cuentas publicadas en la SEC, aprobadas por el responsable el 27/12/2026
    # Datos públicos de mercado, aprobados por el responsable el 27/12/2026.
    "api.nbp.pl", "home.treasury.gov", "www.federalreserve.gov", "www.worldbank.org",
    "thedocs.worldbank.org", "sdmx.oecd.org",
    # Lista de valores y último cierre, aprobados por el responsable el 27/12/2026.
    "api.openfigi.com", "eodhd.com",
    # Canales RSS de noticias, aprobados por el responsable el 30/12/2026.
    "feeds.newsfilecorp.com", "www.miningweekly.com",
    # Vídeos, solo al pulsar «Buscar vídeos». Aprobado por el responsable el 31/12/2026.
    "youtube.googleapis.com",
    "i.ytimg.com",  # sus miniaturas, pedidas ese mismo día y solo al buscar
    # Bolsas de metales: boletín del cobre y posiciones, aprobados por el responsable el 31/12/2026.
    "www.cochilco.cl", "publicreporting.cftc.gov",
    "api.gold-api.com",  # metales en directo, aprobado por el responsable el 28/12/2026
}
# Solo se enlazan para que los abra el usuario. Están en un módulo que no puede conectarse.
LINKED_HOSTS = {
    "www.sedarplus.ca", "www.sedi.ca", "www.asx.com.au", "www.londonstockexchange.com",
    "finance.yahoo.com", "ceo.ca",  # pedidos por el responsable el 27/12/2026, solo como enlaces
    "x.com", "juniorminingstocks.org",  # lo mismo, el 28/12/2026
    # Los vídeos y las condiciones que YouTube obliga a enlazar, desde el 31/12/2026.
    "www.youtube.com", "policies.google.com",
    "www.google.com",  # buscar un proyecto en Google Maps, el 31/12/2026
}
# Nombres de formato XML, no direcciones: la aplicación no se conecta a ellas.
XML_NAMESPACES = {"www.ecb.int", "schemas.openxmlformats.org"}
# Un identificador más largo que su columna provoca un error de PostgreSQL.
BROKEN = FLEX.replace(b'transactionID="603"', b'transactionID="' + b"9" * 90 + b'"')


def test_only_approved_external_services():
    source = Path(web.__file__).parent
    text = "".join(
        p.read_text() for p in source.rglob("*")
        if p.suffix in {".py", ".html", ".css", ".js"} and p.name != "links.py"
    )
    hosts = set(re.findall(r"(?:http|ws)s?://([\w.-]+)", text)) - XML_NAMESPACES
    assert hosts == APPROVED_HOSTS
    linked = set(re.findall(r"https?://([\w.-]+)", (source / "links.py").read_text()))
    assert linked == LINKED_HOSTS


def test_company_lookup_stays_local(monkeypatch, session, user):
    """Buscar las compañías de la cartera no abre ninguna conexión que no sea la base de datos."""
    importing.import_statements(session, user.id, flex.parse(FLEX), "archivo")

    def refuse(*args, **kwargs):
        raise AssertionError("conexión externa")

    monkeypatch.setattr("socket.create_connection", refuse)
    monkeypatch.setattr("socket.getaddrinfo", refuse)
    monkeypatch.setattr("httpx.Client.send", refuse)
    companies.catalog.cache_clear()
    assert portfolio.build(session, user, TODAY).rows


def test_database_errors_do_not_reveal_data(client, session, caplog):  # noqa: F811
    _login(client)
    response = client.post("/importar/flex", files={"archivo": ("i.xml", BROKEN)})
    assert response.status_code == 500
    assert "22001" in response.text and "22001" in caplog.text
    for private in ("5000", "TRANSFERENCIA", "ana@example.com", "9" * 90):
        assert private not in response.text + caplog.text
    assert session.scalars(select(Entry)).all() == []


def test_daily_job_does_not_reveal_data(user, session, monkeypatch, capsys):
    monkeypatch.setenv("FLEX_TOKEN", "clave-secreta")
    monkeypatch.setenv("FLEX_QUERY_ID", "1")
    monkeypatch.setenv("FLEX_USER_EMAIL", user.email)
    monkeypatch.setattr(refresh.fx, "update", lambda s: 0)
    monkeypatch.setattr(refresh.flex, "download", lambda *a: BROKEN)
    assert jobs.daily() == 1
    out = "".join(capsys.readouterr()) + str(
        [run.summary for run in session.scalars(select(ImportRun))]
    )
    assert "22001" in out
    assert "5000" not in out and "clave-secreta" not in out


def test_duplicate_user_does_not_reveal_email(user, monkeypatch, capsys):
    monkeypatch.setenv("NEW_USER_PASSWORD", "otra-clave-de-prueba")
    assert jobs.create_user(user.email) == 1
    assert user.email not in "".join(capsys.readouterr())


def test_unknown_host_is_refused(user):
    with TestClient(web.create_app(), base_url="http://malo.example", headers=ORIGIN) as c:
        assert c.get("/entrar").status_code == 400


def test_hosted_app_requires_domain(monkeypatch):
    monkeypatch.delenv("INSECURE_HTTP")
    for value in ("", "*"):
        monkeypatch.setenv("ALLOWED_HOSTS", value)
        with pytest.raises(RuntimeError):
            config.allowed_hosts()


def test_keys_are_read_in_one_place():
    """Leídas de otro modo, las claves guardadas en Ajustes no valdrían."""
    source = Path(web.__file__).parent
    env = re.compile(r"os\.(environ|getenv)")
    reads = {p.name for p in source.glob("*.py") if env.search(p.read_text())}
    assert reads == {"config.py", "keys.py", "jobs.py"}  # jobs: solo NEW_USER_PASSWORD
