"""Configuración leída del entorno. Ninguna clave se guarda en el repositorio."""

import os
import secrets
from pathlib import Path


def database_url() -> str:
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise RuntimeError("Falta la variable DATABASE_URL")
    # Los proveedores suelen entregar «postgres://»; SQLAlchemy necesita el controlador.
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix) :]
    return url


def session_secret() -> str:
    secret = os.environ.get("SESSION_SECRET", "")
    if not secret and not https_only():
        # En local no hace falta configurarla: al reiniciar solo hay que volver a entrar.
        return secrets.token_hex(32)
    if len(secret) < 32:
        raise RuntimeError("SESSION_SECRET debe tener al menos 32 caracteres")
    return secret


def allowed_hosts() -> list[str]:
    hosts = [h.strip() for h in os.environ.get("ALLOWED_HOSTS", "").split(",") if h.strip()]
    if not hosts and not https_only():
        return ["localhost", "127.0.0.1"]
    if not hosts or "*" in hosts:
        raise RuntimeError("ALLOWED_HOSTS debe indicar el dominio de la aplicación")
    return hosts


def copies_dir() -> Path | None:
    """La carpeta de las copias de seguridad, que hace otro servicio. Aquí solo se mira."""
    name = os.environ.get("COPIES_DIR", "").strip()
    return Path(name) if name else None


# El invitado de una instalación en el propio ordenador. Nunca es el dueño de la instalación.
GUEST = "prueba@example.com"


def own_computer() -> bool:
    """Instalada en el ordenador de quien la usa, con Docker o en Windows. Nunca en un servidor."""
    return os.environ.get("OWN_COMPUTER") == "1" and not https_only()


def https_only() -> bool:
    return os.environ.get("INSECURE_HTTP") != "1"
