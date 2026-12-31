"""Abre Rock Vein en una ventana de Windows, sin Docker.

Arranca un PostgreSQL incluido, que solo escucha en este equipo, y la misma aplicación que corre en
Docker. Al cerrar la ventana lo para todo. Con `--restaurar ARCHIVO` vuelve a una copia, también a
una hecha con Docker: el formato es el mismo.
"""

import contextlib
import ctypes
import logging
import os
import re
import secrets
import socket
import subprocess
import sys
import threading
import time
import traceback
import urllib.request
from datetime import date, datetime
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent
BIN = ROOT / "pgsql" / "bin"
HOME = Path(os.environ.get("LOCALAPPDATA", "")) / "Rock Vein"
# Las primeras copias se llamaban «The Rock»: quien tenga ahí sus datos los sigue usando.
if not HOME.exists() and (HOME.parent / "The Rock" / "base").exists():
    HOME = HOME.parent / "The Rock"
DATA = HOME / "base"
COPIES = HOME / "copias"
TITLE = "Rock Vein Portfolio Manager"
# Las mismas reglas que `copias.sh`.
DAILY = re.compile(r"diaria-\d{4}-\d{2}-\d{2}\.dump")
BEFORE = re.compile(r"antes-de-(actualizar|restaurar)-[0-9-]+\.dump")
DAYS, MONTHS, OTHERS = 14, 12, 5

log = logging.getLogger("escritorio")


class Problem(Exception):
    """Mensaje apto para enseñar: nunca cita datos."""


def run(tool: str, *args: str, password: str = "") -> int:
    """Ejecuta un programa de PostgreSQL sin abrir una consola. Su salida puede citar datos."""
    env = {**os.environ, "PGPASSWORD": password, "PGCLIENTENCODING": "UTF8"}
    return subprocess.run(
        [str(BIN / f"{tool}.exe"), *args], env=env, stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    ).returncode


def need(tool: str, *args: str, password: str = "") -> None:
    if code := run(tool, *args, password=password):
        raise Problem(f"{tool} ha fallado (código {code})")


def secret(name: str) -> str:
    path = HOME / name
    if not path.exists():
        path.write_text(secrets.token_hex(32), "ascii")
    return path.read_text("ascii")


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def only_one() -> object:
    """Una sola ventana a la vez: dos usarían la misma base. Windows lo suelta si se cierra mal."""
    import msvcrt

    file = open(HOME / "abierta", "a+")  # noqa: SIM115
    file.seek(0)
    try:
        msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        raise Problem("Rock Vein ya está abierta.") from None
    return file


def start_database() -> str:
    password = secret("clave-base")
    if not (DATA / "PG_VERSION").exists():
        need(
            "initdb", "-D", str(DATA), "-U", "rock", f"--pwfile={HOME / 'clave-base'}",
            "--auth=scram-sha-256", "--encoding=UTF8", "--locale=C",
            "--locale-provider=icu", "--icu-locale=en-US",
        )
    stop_database()  # por si la vez anterior se cerró mal
    port = free_port()
    # Con «log» no se anotan los errores de las consultas, que citan importes y correos.
    need(
        "pg_ctl", "start", "-D", str(DATA), "-w", "-t", "120", "-l", str(HOME / "base.log"),
        "-o", f"-p {port} -c listen_addresses=127.0.0.1 -c log_min_messages=log",
    )
    return f"postgresql://rock:{password}@127.0.0.1:{port}/rock"


def stop_database() -> None:
    run("pg_ctl", "stop", "-D", str(DATA), "-m", "fast", "-w")


def server(url: str):
    """Conexión a la base de servicio, para crear y renombrar las demás."""
    import psycopg

    return psycopg.connect(url.rsplit("/", 1)[0] + "/postgres", autocommit=True)


def exists(conn, name: str) -> bool:
    return bool(conn.execute("select 1 from pg_database where datname = %s", (name,)).fetchone())


def access(url: str) -> tuple[tuple[str, ...], str]:
    at = urlsplit(url)
    return ("-h", "127.0.0.1", "-p", str(at.port), "-U", "rock"), at.password or ""


def copy(url: str, name: str) -> None:
    """Se escribe con otro nombre y se comprueba antes de darla por buena."""
    at, password = access(url)
    part = COPIES / f".a-medias-{name}"
    try:
        need("pg_dump", "--format=custom", "--no-owner",
             "--exclude-table-data=source_copies", "--exclude-table-data=video_images",
             f"--file={part}", *at, "rock",
             password=password)
        need("pg_restore", "--list", str(part))
        part.replace(COPIES / name)
    finally:
        part.unlink(missing_ok=True)
    for old in surplus([x.name for x in COPIES.iterdir()]):
        (COPIES / old).unlink(missing_ok=True)
    save_documents(url, COPIES / "documentos")


def save_documents(url: str, folder: Path) -> None:
    """Los documentos de los análisis van una sola vez, sueltos: ocupan mucho y no cambian.

    Los borrados de la aplicación duran un año, como las copias.
    """
    import psycopg

    with psycopg.connect(url) as conn:
        # Una base de una versión anterior no los tiene.
        if not conn.execute("select to_regclass('source_copies')").fetchone()[0]:
            return
        folder.mkdir(exist_ok=True)
        names = {f"{key}.{kind}": key for key, kind in conn.execute(
            "select id, kind from source_copies where id ~ '^[0-9a-f]{32}$' "
            "and kind in ('pdf', 'txt')")}
        for name, key in names.items():
            if not (folder / name).exists():
                part = folder / ".a-medias"
                part.write_bytes(conn.execute(
                    "select body from source_copies where id = %s", (key,)).fetchone()[0])
                part.replace(folder / name)
    for file in folder.iterdir():
        if file.name not in names and time.time() - file.stat().st_mtime > 366 * 86400:
            file.unlink()


def recover_documents(url: str, folder: Path) -> None:
    """Devuelve a una base recién montada los documentos que citan sus análisis."""
    import psycopg

    with psycopg.connect(url) as conn:
        for (key,) in conn.execute(
            "select copy_id from analysis_sources where copy_id ~ '^[0-9a-f]{32}$' "
            "except select id from source_copies"
        ).fetchall():
            for kind in ("pdf", "txt"):
                file = folder / f"{key}.{kind}"
                if file.is_file():
                    conn.execute("insert into source_copies (id, kind, body) values (%s, %s, %s)",
                                 (key, kind, file.read_bytes()))


def copy_today(url: str) -> None:
    name = f"diaria-{date.today()}.dump"
    if not (COPIES / name).exists():
        copy(url, name)
    else:
        save_documents(url, COPIES / "documentos")


def copy_before(url: str, reason: str) -> None:
    copy(url, f"antes-de-{reason}-{datetime.now():%Y-%m-%d-%H%M%S}.dump")


def surplus(names: list[str]) -> set[str]:
    """Las copias que sobran: quedan 14 diarias, la primera de 12 meses y 5 de cada motivo."""
    daily = sorted(x for x in names if DAILY.fullmatch(x))
    months: dict[str, str] = {}
    for name in daily:
        months.setdefault(name[:14], name)
    out = set(daily) - set(daily[-DAYS:]) - set(sorted(months.values())[-MONTHS:])
    for reason in ("actualizar", "restaurar"):
        same = sorted(x for x in names if (m := BEFORE.fullmatch(x)) and m[1] == reason)
        out |= set(same[:-OTHERS])
    return out


def keep_copies(url: str) -> None:
    """Una copia al día aunque la ventana se quede abierta. Si falla, lo vuelve a intentar."""
    def work() -> None:
        while True:
            time.sleep(900)
            try:
                copy_today(url)
            except (Problem, OSError) as exc:
                log.error("No se ha podido hacer la copia (%s).", type(exc).__name__)

    threading.Thread(target=work, daemon=True, name="copias").start()


def migrations():
    from alembic.config import Config

    config = Config()
    config.set_main_option("script_location", str(ROOT / "app" / "migrations").replace("%", "%%"))
    return config


def migrate() -> None:
    from alembic import command

    command.upgrade(migrations(), "head")


def outdated(url: str) -> bool:
    """Si esta versión va a cambiar la base."""
    import psycopg
    from alembic.script import ScriptDirectory

    with psycopg.connect(url) as conn:
        if not conn.execute("select to_regclass('alembic_version')").fetchone()[0]:
            return False
        now = conn.execute("select version_num from alembic_version").fetchone()
    return now is None or now[0] != ScriptDirectory.from_config(migrations()).get_current_head()


def prepare_database(url: str) -> None:
    with server(url) as conn:
        new = not exists(conn, "rock")
        if new:
            conn.execute("create database rock")
    if not new:
        if outdated(url):
            copy_before(url, "actualizar")
        copy_today(url)
    migrate()


def restore(url: str, file: Path) -> None:
    """Monta la copia en una base nueva. Solo si sale bien ocupa el sitio de la actual."""
    at, password = access(url)
    with server(url) as conn:
        if exists(conn, "rock"):
            copy_before(url, "restaurar")
        conn.execute("drop database if exists rock_nueva")
        conn.execute("create database rock_nueva")
        try:
            need("pg_restore", "--exit-on-error", "--no-owner", *at, "-d", "rock_nueva", str(file),
                 password=password)
            os.environ["DATABASE_URL"] = url + "_nueva"
            from cartera.db import engine

            try:
                migrate()  # falla si la copia es de una versión más nueva que esta
                recover_documents(url + "_nueva", file.parent / "documentos")
            finally:
                engine().dispose()
        except Exception as exc:
            conn.execute("drop database rock_nueva")
            raise Problem("La copia no se puede leer o es de una versión más nueva de Rock Vein. "
                          "Tus datos siguen como estaban.") from exc
        conn.execute("drop database if exists rock_vieja")
        with conn.transaction():
            if exists(conn, "rock"):
                conn.execute("alter database rock rename to rock_vieja")
            conn.execute("alter database rock_nueva rename to rock")
        conn.execute("drop database if exists rock_vieja")


def serve(port: int) -> tuple[object, threading.Thread]:
    import uvicorn

    web = uvicorn.Server(uvicorn.Config(
        "cartera.asgi:app", host="127.0.0.1", port=port, log_config=None, access_log=False,
    ))
    thread = threading.Thread(target=web.run, daemon=True)
    thread.start()
    for _ in range(240):
        with contextlib.suppress(OSError):
            urllib.request.urlopen(f"http://127.0.0.1:{port}/salud", timeout=5)
            return web, thread
        if not thread.is_alive():
            break
        time.sleep(0.25)
    raise Problem("la aplicación no ha arrancado")


def trust_own_window() -> None:
    """Quita la marca «viene de Internet» a las piezas de la ventana, y a nada más.

    Al extraer un zip descargado, Windows marca cada archivo, y .NET se niega a cargar los marcados.
    """
    packages = ROOT / "python" / "Lib" / "site-packages"
    for name in ("pythonnet", "clr_loader", "webview"):
        for library in (packages / name).rglob("*.dll"):
            with contextlib.suppress(FileNotFoundError):
                os.remove(f"{library}:Zone.Identifier")


def show(url: str) -> None:
    trust_own_window()
    import webview

    webview.settings["ALLOW_DOWNLOADS"] = True  # el Excel para el gestor
    webview.settings["ALLOW_FILE_URLS"] = False
    webview.create_window(
        TITLE, url, width=1360, height=880, min_size=(420, 600), text_select=True, zoomable=True,
        background_color="#83cbd4",
    )
    # Sin modo privado para no tener que entrar cada vez.
    webview.start(gui="edgechromium", private_mode=False, storage_path=str(HOME / "ventana"))


def open_app() -> int:
    began = time.monotonic()
    # Con pythonw no hay consola: sin esto, cualquier print fallaría. Se empieza de nuevo cada vez.
    record = HOME / "registro.txt"
    with contextlib.suppress(OSError):
        record.replace(HOME / "registro-anterior.txt")
    sys.stdout = sys.stderr = open(record, "a", encoding="utf-8", buffering=1)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    for noisy in ("httpx", "alembic"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    os.environ.update(
        INSECURE_HTTP="1", OWN_COMPUTER="1", SESSION_SECRET=secret("clave-sesion"),
        SETTINGS_FILE=str(HOME / "claves.json"), COPIES_DIR=str(COPIES),
    )
    os.environ["DATABASE_URL"] = url = start_database()
    prepare_database(url)
    keep_copies(url)
    port = free_port()
    web, thread = serve(port)
    try:
        log.info("Lista en %.1f s: http://127.0.0.1:%s", time.monotonic() - began, port)
        show(f"http://127.0.0.1:{port}")
    finally:
        web.should_exit = True
        thread.join(10)
    return 0


def ask_and_restore(name: str) -> int:
    """En una consola, desde «Restaurar copia.cmd»."""
    os.environ["INSECURE_HTTP"] = "1"
    file = Path(name)
    if not file.is_file():
        raise Problem("Arrastra un archivo .dump sobre «Restaurar copia.cmd».")
    print(f"Copia: {file.name}")
    print("Lo que hayas cambiado después de esa copia dejará de verse en la aplicación.")
    if input("Escribe SI para restaurarla: ").strip().upper() not in ("SI", "SÍ"):
        print("No se ha cambiado nada.")
        return 0
    restore(start_database(), file)
    print("Listo. Tus datos son los de esa copia. Las claves de las conexiones no van en ella.")
    return 0


def main() -> int:
    restoring = "--restaurar" in sys.argv
    lock = None
    COPIES.mkdir(parents=True, exist_ok=True)
    try:
        lock = only_one()
        return ask_and_restore(sys.argv[-1]) if restoring else open_app()
    except Exception as exc:
        # Solo el tipo si no es nuestro: el mensaje puede citar datos.
        reason = str(exc) if isinstance(exc, Problem) else type(exc).__name__
        if restoring:
            print(reason)
            return 1
        if lock:
            where = "".join(traceback.format_tb(exc.__traceback__))  # código, sin valores
            log.error("No se ha abierto: %s\n%s", reason, where)
        ctypes.windll.user32.MessageBoxW(None, f"No se ha podido abrir: {reason}", TITLE, 0x10)
        return 1
    finally:
        if lock:
            stop_database()
            log.info("Cerrada")


if __name__ == "__main__":
    sys.exit(main())
