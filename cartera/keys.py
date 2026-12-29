"""Claves y datos de las conexiones: lo guardado en Ajustes y, si no hay nada, el entorno (`.env`).

Lo guardado está en un archivo aparte de la base de datos (`SETTINGS_FILE`), para que una copia de
esta no lleve claves. Se lee en cada uso, así que un cambio vale al momento, sin reiniciar. Sin
`SETTINGS_FILE`, solo cuenta el entorno y Ajustes no deja escribir.
"""

import json
import logging
import os
import tempfile
import threading
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path

log = logging.getLogger(__name__)
_lock = threading.Lock()


class KeysError(Exception):
    """Mensaje apto para el usuario: nunca incluye un valor."""


def _path() -> Path | None:
    name = os.environ.get("SETTINGS_FILE", "").strip()
    return Path(name) if name else None


def writable() -> bool:
    path = _path()
    return path is not None and os.access(path.parent, os.W_OK)


def _load() -> dict[str, str]:
    path = _path()
    if path is None:
        return {}
    try:
        data = json.loads(path.read_text("utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        raise KeysError("No se puede leer el archivo de claves guardadas.") from exc
    if not isinstance(data, dict):
        raise KeysError("No se puede leer el archivo de claves guardadas.")
    return {str(k): str(v) for k, v in data.items()}


def saved() -> dict[str, str]:
    """Lo guardado en Ajustes. Si el archivo está dañado se avisa y no se usa nada de él."""
    try:
        return _load()
    except KeysError as exc:
        log.error("%s", exc)
        return {}


def broken() -> bool:
    try:
        _load()
    except KeysError:
        return True
    return False


def get(name: str) -> str:
    """El valor en uso, o vacío. Uno guardado vacío apaga el de `.env`."""
    found = saved()
    return found[name].strip() if name in found else from_env(name)


def names() -> set[str]:
    """Todos los nombres puestos, también los vacíos. Sin valores."""
    return {*saved(), *os.environ}


def from_env(name: str) -> str:
    return os.environ.get(name, "").strip()


def save(values: Mapping[str, str]) -> None:
    _write(lambda now: {**now, **values})


def forget(names: Iterable[str]) -> None:
    """Quita lo guardado: vuelve a valer lo que haya en `.env`."""
    gone = set(names)
    _write(lambda now: {k: v for k, v in now.items() if k not in gone})


def _write(change: Callable[[dict[str, str]], dict[str, str]]) -> None:
    path = _path()
    if path is None:
        raise KeysError("Esta instalación no permite guardar claves desde aquí.")
    with _lock:
        content = json.dumps(change(_load()))
        temporary = None
        try:
            # `mkstemp` crea el archivo legible solo por este usuario, y el cambio es de una vez.
            handle, temporary = tempfile.mkstemp(dir=path.parent)
            with os.fdopen(handle, "w", encoding="utf-8") as file:
                file.write(content)
                file.flush()
                os.fsync(file.fileno())
            os.replace(temporary, path)
        except OSError as exc:
            if temporary:
                Path(temporary).unlink(missing_ok=True)
            raise KeysError("No se han podido guardar las claves en el disco.") from exc
