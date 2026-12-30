"""Las copias de seguridad y la actualización diaria."""

import os
import re
import subprocess
import threading
from datetime import UTC, date, datetime
from pathlib import Path

import psycopg
import pytest

from cartera import copies, jobs
from cartera.db import engine

from .test_web import _login, client  # noqa: F401

SCRIPT = Path(__file__).parent.parent / "copias.sh"
BASE = "rock_copias_test"
IMAGE = re.search(r"image: (postgres:\S+)", SCRIPT.with_name("compose.yaml").read_text())


def _command(folder):
    """El guion, con las herramientas de la versión del servidor, como en el servicio «copias».

    Las de otra versión pueden escribir órdenes que el servidor no conoce. Si las del equipo no
    coinciden, se usa la imagen de compose.yaml.
    """
    with _connect("postgres") as c:
        server = c.info.server_version // 10000
    try:
        found = subprocess.run(["pg_dump", "--version"], capture_output=True, text=True).stdout
    except FileNotFoundError:
        found = ""
    if re.search(rf"\) {server}\.", found):
        return ["sh", str(SCRIPT)]
    assert IMAGE
    names = ("PGHOST", "PGPORT", "PGUSER", "PGPASSWORD", "PGDATABASE")
    return [
        "docker", "run", "--rm", "--network", "host", "--user", f"{os.getuid()}:{os.getgid()}",
        *(x for name in names for x in ("-e", name)),
        "-v", f"{SCRIPT}:/copias.sh:ro", "-v", f"{folder}:/copias",
        "--entrypoint", "sh", IMAGE[1], "/copias.sh",
    ]


def _connect(name):
    url = engine().url
    return psycopg.connect(
        host=url.host, port=url.port or 5432, user=url.username, password=url.password,
        dbname=name, autocommit=True,
    )


@pytest.fixture
def base(tmp_path):
    """Una base aparte con un dato, y la orden que hace y restaura copias de ella."""
    url = engine().url
    names = [BASE, f"{BASE}_nueva", f"{BASE}_vieja"]

    def clean():
        with _connect("postgres") as c:
            for name in names:
                c.execute(f"drop database if exists {name}")

    clean()
    with _connect("postgres") as c:
        c.execute(f"create database {BASE}")
    with _connect(BASE) as c:
        c.execute("create table t (v int)")
        c.execute("insert into t values (1)")
    env = os.environ | {
        "PGHOST": url.host or "localhost", "PGPORT": str(url.port or 5432),
        "PGUSER": url.username or "", "PGPASSWORD": str(url.password), "PGDATABASE": BASE,
        "COPIES_DIR": str(tmp_path),
    }

    command = _command(tmp_path)

    def run(*args):
        return subprocess.run(
            [*command, *args], env=env, capture_output=True, text=True, timeout=60
        )

    yield run
    clean()


def _value():
    with _connect(BASE) as c:
        return c.execute("select v from t").fetchall()


def test_a_copy_brings_back_the_data(base, tmp_path):
    assert base("ahora", "actualizar").returncode == 0
    (copy,) = tmp_path.iterdir()
    assert copy.stat().st_mode & 0o077 == 0
    with _connect(BASE) as c:
        c.execute("update t set v = 2")
        c.execute("create table de_otra_version (v int)")
    done = base("restaurar", copy.name)
    assert done.returncode == 0, done.stderr
    assert f"Restaurada: {copy.name}" in done.stdout
    assert _value() == [(1,)]
    with _connect(BASE) as c:  # no queda nada de lo que no estaba en la copia
        assert c.execute("select to_regclass('de_otra_version')").fetchone() == (None,)
    # Lo que había antes de restaurar también se guardó.
    before = next(x for x in tmp_path.iterdir() if x.name.startswith("antes-de-restaurar"))
    assert base("restaurar", before.name).returncode == 0 and _value() == [(2,)]


def test_a_bad_copy_changes_nothing(base, tmp_path):
    (tmp_path / "diaria-2026-12-01.dump").write_bytes(b"rota")
    for name in ("", "no-existe.dump", "../fuera.dump"):
        assert base("restaurar", name).returncode != 0
    assert _value() == [(1,)]
    assert not [x for x in tmp_path.iterdir() if x.name.startswith(".")]


def test_old_copies_are_removed(base, tmp_path):
    for month in range(1, 13):
        for day in range(1, 29):
            (tmp_path / f"diaria-2025-{month:02}-{day:02}.dump").touch()
    for n in range(8):
        (tmp_path / f"antes-de-actualizar-2025-01-0{n + 1}-090000.dump").touch()
    (tmp_path / "mia.dump").touch()
    assert base("ahora", "actualizar").returncode == 0
    names = sorted(x.name for x in tmp_path.iterdir())
    daily = [x for x in names if x.startswith("diaria")]
    assert [x for x in daily if x.startswith("diaria-2025-12")] == [
        "diaria-2025-12-01.dump", *(f"diaria-2025-12-{d}.dump" for d in range(15, 29))
    ]
    assert len(daily) == 11 + 15 and "diaria-2025-03-01.dump" in daily
    assert len([x for x in names if x.startswith("antes")]) == 5 and "mia.dump" in names


def test_settings_say_how_old_the_last_copy_is(client, user, tmp_path, monkeypatch):  # noqa: F811
    _login(client)
    assert "Copias de seguridad" not in client.get("/ajustes").text
    monkeypatch.setenv("COPIES_DIR", str(tmp_path))
    page = client.get("/ajustes").text
    assert "Todavía no hay ninguna copia" in page and "están fallando" in page
    (tmp_path / f"diaria-{date.today()}.dump").touch()
    (tmp_path / "otra-cosa.dump").touch()
    page = client.get("/ajustes").text
    assert "Copias diarias guardadas: 1" in page and "están fallando" not in page
    state = copies.status(date(2100, 1, 1))
    assert state and state.late


def test_the_day_changes_at_eight_in_madrid():
    assert jobs._turn(datetime(2026, 12, 29, 6, 59, tzinfo=UTC)) == date(2026, 12, 28)
    assert jobs._turn(datetime(2026, 12, 29, 7, 0, tzinfo=UTC)) == date(2026, 12, 29)


def test_it_updates_once_a_day_and_retries(monkeypatch, caplog):
    """Tras un fallo lo intenta otra vez; si sale bien, no repite hasta el día siguiente."""
    day, calls, again = [date(2026, 12, 28)], [], threading.Event()

    def daily():
        calls.append(day[0])
        if len(calls) == 1:
            raise RuntimeError("importe 1234")
        if day[0].day == 29:
            again.set()
        return 0

    monkeypatch.setattr(jobs, "EVERY", 0.01)
    monkeypatch.setattr(jobs, "daily", daily)
    monkeypatch.setattr(jobs, "_turn", lambda now: day[0])
    stop = jobs.keep_daily()
    for _ in range(500):
        if len(calls) == 2:
            break
        threading.Event().wait(0.01)
    threading.Event().wait(0.1)
    assert len(calls) == 2
    day[0] = date(2026, 12, 29)
    assert again.wait(5)
    threading.Event().wait(0.05)
    stop.set()
    assert len(calls) == 3 and "1234" not in caplog.text and "RuntimeError" in caplog.text


ONE, TWO = "a" * 32, "b" * 32
PDF = b"%PDF-1.7\n" + bytes(range(256)) * 4000


def _documents(c):
    c.execute("create table source_copies (id text primary key, kind text, body bytea)")
    c.execute("create table analysis_sources (copy_id text)")
    c.execute("insert into source_copies values (%s, 'pdf', %s), (%s, 'txt', %s)",
              (ONE, PDF, TWO, "Señal".encode()))
    c.execute("insert into analysis_sources values (%s)", (ONE,))


def test_documents_are_copied_once_and_come_back(base, tmp_path):
    with _connect(BASE) as c:
        _documents(c)
    for _ in range(2):
        done = base("ahora", "actualizar")
        assert done.returncode == 0 and not done.stderr
    folder = tmp_path / "documentos"
    assert {x.name for x in folder.iterdir()} == {f"{ONE}.pdf", f"{TWO}.txt"}
    assert (folder / f"{ONE}.pdf").read_bytes() == PDF
    dumps = sorted(tmp_path.glob("*.dump"))
    assert len(dumps) == 2 and all(x.stat().st_size < 10_000 for x in dumps)
    with _connect(BASE) as c:
        c.execute("delete from source_copies")
    done = base("restaurar", dumps[0].name)
    assert done.returncode == 0 and not done.stderr
    with _connect(BASE) as c:  # solo vuelven los que cita algún análisis
        assert c.execute("select id, kind, body from source_copies").fetchall() == [
            (ONE, "pdf", PDF)]


def test_the_windows_application_copies_the_same_documents(base, tmp_path):
    from escritorio import abrir

    url = engine().url.set(drivername="postgresql", database=BASE)
    text = url.render_as_string(hide_password=False)
    folder = tmp_path / "documentos"
    abrir.save_documents(text, folder)  # una base antigua no tiene documentos
    assert not folder.exists()
    with _connect(BASE) as c:
        _documents(c)
    abrir.save_documents(text, folder)
    old = folder / f"{'c' * 32}.pdf"
    old.touch()
    os.utime(old, (0, 0))
    abrir.save_documents(text, folder)
    assert {x.name for x in folder.iterdir()} == {f"{ONE}.pdf", f"{TWO}.txt"}
    with _connect(BASE) as c:
        c.execute("delete from source_copies")
    abrir.recover_documents(text, folder)
    with _connect(BASE) as c:
        assert c.execute("select id, body from source_copies").fetchall() == [(ONE, PDF)]
