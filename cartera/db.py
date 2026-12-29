from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import Engine, create_engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from .config import database_url


@lru_cache
def engine() -> Engine:
    # Sin hide_parameters, un error escribiría en el registro importes y correos.
    return create_engine(database_url(), pool_pre_ping=True, hide_parameters=True)


def describe(exc: SQLAlchemyError) -> str:
    """Tipo y código del error. El mensaje de PostgreSQL puede citar datos del usuario."""
    code = getattr(getattr(exc, "orig", None), "sqlstate", None)
    return f"{type(exc).__name__}, código {code or 'desconocido'}"


def get_session() -> Iterator[Session]:
    with Session(engine()) as session:
        yield session
