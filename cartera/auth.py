import base64
import hashlib
import hmac
import os

_PARAMS = {"n": 2**15, "r": 8, "p": 1, "maxmem": 64 * 1024 * 1024}


def hash_password(password: str) -> str:
    if len(password) < 12:
        raise ValueError("La contraseña debe tener al menos 12 caracteres")
    salt = os.urandom(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, **_PARAMS)
    return f"{base64.b64encode(salt).decode()}${base64.b64encode(digest).decode()}"


# Se compara contra este valor cuando el correo no existe, para tardar lo mismo.
DUMMY_HASH = hash_password("contraseña-inexistente")


def check_password(password: str, stored: str) -> bool:
    salt, digest = (base64.b64decode(part) for part in stored.split("$"))
    return hmac.compare_digest(hashlib.scrypt(password.encode(), salt=salt, **_PARAMS), digest)
