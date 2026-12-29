"""Tareas de línea de comandos: `python -m cartera.jobs <tarea>`."""

import argparse
import getpass
import logging
import os
import sys
import threading
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import auth, keys, prices, refresh, sec, symbols
from .db import engine
from .models import User

MADRID = ZoneInfo("Europe/Madrid")
HOUR = timedelta(hours=8)  # a esa hora ya está el informe del cierre de América
EVERY = 900  # segundos entre comprobaciones, y entre un intento fallido y el siguiente
TRIES = 3  # al día

log = logging.getLogger(__name__)


def create_user(email: str) -> int:
    password = os.environ.get("NEW_USER_PASSWORD") or getpass.getpass("Contraseña: ")
    with Session(engine()) as session:
        session.add(User(email=email.strip().lower(), password_hash=auth.hash_password(password)))
        try:
            session.commit()
        except IntegrityError:
            print("Ya existe un usuario con ese correo.", file=sys.stderr)
            return 1
    print("Usuario creado.")
    return 0


def daily() -> int:
    """Actualiza todo lo que se descarga. Si falla una parte, las demás siguen."""
    return max(_portfolio(), _news(), _symbols(), _prices())


def _turn(now: datetime) -> date:
    """El día al que toca la actualización: cambia a las 8:00, no a medianoche."""
    return (now.astimezone(MADRID) - HOUR).date()


def keep_daily() -> threading.Event:
    """Actualiza al arrancar y una vez al día. El evento devuelto lo para.

    Mira la hora cada poco en vez de esperar un día entero: así, si el ordenador estaba
    suspendido a las 8:00, lo hace al despertar.
    """
    stop = threading.Event()

    def work() -> None:
        turn, left = None, 0
        while True:
            now = _turn(datetime.now(UTC))
            if now != turn:
                turn, left = now, TRIES
            if left:
                left -= 1
                try:
                    if daily() == 0:
                        left = 0
                except Exception as exc:
                    # Solo el tipo: el mensaje puede citar datos.
                    log.error("Actualización diaria interrumpida (%s).", type(exc).__name__)
            if stop.wait(EVERY):
                return

    threading.Thread(target=work, daemon=True, name="diaria").start()
    return stop


def _symbols() -> int:
    lock = refresh.acquire(symbols.LOCK)
    if lock is None:
        print("Ya se está descargando la lista de símbolos.")
        return 0
    try:
        with Session(engine()) as session:
            error = symbols.run(session, date.today())
    finally:
        refresh.release(lock, symbols.LOCK)
    print(f"Símbolos: {error or 'actualizados.'}", file=sys.stderr if error else sys.stdout)
    return int(error is not None)


def _prices() -> int:
    if not prices.configured():
        print("Cotizaciones: sin FINNHUB_KEY, no se descargan.")
        return 0
    lock = refresh.acquire(prices.LOCK)
    if lock is None:
        print("Ya se están descargando las cotizaciones.")
        return 0
    try:
        with Session(engine()) as session:
            error = prices.run(session)
    finally:
        refresh.release(lock, prices.LOCK)
    print(f"Cotizaciones: {error or 'actualizadas.'}", file=sys.stderr if error else sys.stdout)
    return int(error is not None)


def _news() -> int:
    if sec.contact() is None:
        print("SEC: sin SEC_CONTACT, no se conecta.")
        return 0
    lock = refresh.acquire(sec.LOCK)
    if lock is None:
        print("Ya hay una descarga de la SEC en marcha.")
        return 0
    try:
        with Session(engine()) as session:
            error = sec.run(session)
    finally:
        refresh.release(lock, sec.LOCK)
    print(f"SEC: {error or 'actualizada.'}", file=sys.stderr if error else sys.stdout)
    return int(error is not None)


def _portfolio() -> int:
    lock = refresh.acquire()
    if lock is None:
        print("Ya hay una actualización en marcha.")
        return 0
    try:
        with Session(engine()) as session:
            failed = _daily(session)
            return _market(session) or failed
    finally:
        refresh.release(lock)


def _market(session: Session) -> int:
    errors = refresh.update_market(session)
    for name, error in errors.items():
        print(f"{name}: {error}", file=sys.stderr)
    if not errors:
        print("Datos de mercado: actualizados.")
    return int(bool(errors))


def _daily(session: Session) -> int:
    configured = bool(keys.get("FLEX_TOKEN"))
    email = keys.get("FLEX_USER_EMAIL").lower()
    user = session.scalar(select(User).where(User.email == email)) if configured else None
    user_id = user.id if user else None

    fx_error = refresh.update_fx(session, user_id)
    print(f"BCE: {fx_error or 'actualizado.'}", file=sys.stderr if fx_error else sys.stdout)
    if not configured:
        print("Interactive Brokers: sin clave configurada, no se descarga.")
        return int(fx_error is not None)
    if user_id is None or not keys.get("FLEX_QUERY_ID"):
        print(
            "Interactive Brokers: falta FLEX_QUERY_ID, o FLEX_USER_EMAIL no es el correo de "
            "ningún usuario de la aplicación.", file=sys.stderr,
        )
        return 1
    error = refresh.update_ibkr(session, user_id, refresh.DAILY)
    print(
        f"Interactive Brokers: {error or 'actualizado.'}",
        file=sys.stderr if error else sys.stdout,
    )
    return int(bool(fx_error or error))


def main() -> int:
    parser = argparse.ArgumentParser(prog="cartera.jobs")
    tasks = parser.add_subparsers(dest="task", required=True)
    tasks.add_parser("create-user").add_argument("email")
    tasks.add_parser("daily")
    args = parser.parse_args()
    if args.task == "create-user":
        return create_user(args.email)
    return daily()


if __name__ == "__main__":
    sys.exit(main())
