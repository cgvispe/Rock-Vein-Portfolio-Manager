"""En el propio ordenador, la cuenta se crea en la primera pantalla y hay un modo invitado.

Solo existe con `OWN_COMPUTER=1`, que ponen `compose.yaml` y el lanzador de Windows. En un servidor
nadie puede crear cuentas ni entrar sin contraseña. El invitado mira una cartera inventada y no
puede cambiar nada: las claves de «Ajustes» son de toda la instalación, así que un invitado que
escribiera podría gastarlas.
"""

import secrets
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import auth, config, flex, importing
from .config import GUEST
from .models import Account, User

EXAMPLE = Path(__file__).parent / "data" / "ejemplo.xml"
# Lo único que un invitado puede enviar: preferencias de su navegador.
ALLOWED = {"/importes", "/tema"}


class GuestOnly(Exception):
    """El invitado ha intentado cambiar algo o abrir los ajustes."""


class AccountError(Exception):
    """Mensaje apto para el usuario: nunca incluye el correo ni la contraseña."""


def is_guest(user: User) -> bool:
    return config.own_computer() and user.email == GUEST


def check(user: User, method: str, path: str) -> None:
    reading = method in ("GET", "HEAD") and path.split("/")[1] != "ajustes"
    if is_guest(user) and not reading and path not in ALLOWED:
        raise GuestOnly


def has_owner(session: Session) -> bool:
    return session.scalar(select(User.id).where(User.email != GUEST).limit(1)) is not None


def create_owner(session: Session, email: str, password: str, again: str, language: str) -> User:
    """La cuenta de quien usa este equipo. Solo la primera: después hay que entrar con ella."""
    email = email.strip().lower()
    if has_owner(session):
        raise AccountError("Ya hay una cuenta en este equipo. Entra con ella.")
    if "@" not in email or email == GUEST:
        raise AccountError("Escribe un correo válido.")
    if password != again:
        raise AccountError("Las dos contraseñas no coinciden.")
    if len(password) < 12:
        raise AccountError("La contraseña debe tener al menos 12 caracteres.")
    user = User(email=email, password_hash=auth.hash_password(password), interface=language)
    session.add(user)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise AccountError("Ya hay una cuenta en este equipo. Entra con ella.") from None
    return user


def guest(session: Session, language: str) -> User:
    """El invitado, con su cartera inventada. Su contraseña es al azar y nadie la conoce."""
    user = session.scalar(select(User).where(User.email == GUEST))
    if user is None:
        user = User(email=GUEST, password_hash="")
        session.add(user)
    user.password_hash = auth.hash_password(secrets.token_urlsafe(32))
    user.interface = language
    session.flush()
    if session.scalar(select(Account.id).where(Account.user_id == user.id).limit(1)) is None:
        importing.import_statements(session, user.id, flex.parse(EXAMPLE.read_bytes()), "archivo")
    session.commit()
    return user
