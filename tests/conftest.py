import os
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

os.environ["DATABASE_URL"] = os.environ.get(
    "TEST_DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/rock_test"
)
os.environ["SESSION_SECRET"] = "solo-para-pruebas-solo-para-pruebas"
os.environ["INSECURE_HTTP"] = "1"
os.environ["ALLOWED_HOSTS"] = "testserver"

from sqlalchemy.orm import Session  # noqa: E402

from cartera import auth, metals, refresh, stream, symbols, wires  # noqa: E402
from cartera.db import engine  # noqa: E402
from cartera.models import Base, FxRate, User  # noqa: E402

TODAY = date(2026, 12, 24)
PASSWORD = "una-clave-de-prueba"
FLEX = (Path(__file__).parent / "fixtures" / "flex.xml").read_bytes()


@pytest.fixture(scope="session", autouse=True)
def schema():
    if not (engine().url.database or "").endswith("_test"):
        pytest.exit("Las pruebas borran datos: la base debe terminar en _test")
    Base.metadata.drop_all(engine())
    Base.metadata.create_all(engine())


@pytest.fixture(autouse=True)
def no_market_downloads(monkeypatch):
    """Ninguna prueba sale a Internet; las de mercado llaman a `market_sources` con respuestas."""
    monkeypatch.setattr(refresh, "update_market", lambda session: {})
    monkeypatch.setattr(metals, "start", lambda: None)
    monkeypatch.setattr(metals, "_failed", None)
    monkeypatch.setattr(stream, "start", lambda: None)
    monkeypatch.setattr(stream, "_state", stream._State())
    monkeypatch.setattr(wires, "start", lambda asked=False: None)
    monkeypatch.setattr(symbols, "update", lambda session, today: 0)


@pytest.fixture
def session():
    with engine().begin() as conn:
        for table in reversed(Base.metadata.sorted_tables):
            conn.execute(table.delete())
    with Session(engine()) as s:
        yield s


@pytest.fixture
def user(session):
    u = User(
        email="ana@example.com", password_hash=auth.hash_password(PASSWORD), tax_region="comun",
    )
    session.add(u)
    for currency, per_eur in (("USD", "1.25"), ("CAD", "1.6"), ("GBP", "0.8")):
        session.add(FxRate(currency=currency, rate_date=TODAY, per_eur=Decimal(per_eur)))
    session.commit()
    return u
