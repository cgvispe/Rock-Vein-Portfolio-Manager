"""Abre la carpeta montada en un Windows de verdad y la maneja como una persona."""

import os
import re
import subprocess
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

OUT = Path("salida/Rock Vein").resolve()
SHOTS = Path("capturas").resolve()
HOME = Path(os.environ["LOCALAPPDATA"]) / "Rock Vein"
LOG = HOME / "registro.txt"
BIN = OUT / "pgsql" / "bin"


def shell(command: str) -> str:
    done = subprocess.run(["powershell", "-NoProfile", "-Command", command],
                          capture_output=True, text=True)
    return (done.stdout + done.stderr).strip()


def screenshot(name: str) -> None:
    print(shell(
        "Add-Type -AssemblyName System.Windows.Forms,System.Drawing;"
        "$b=[Windows.Forms.SystemInformation]::VirtualScreen;"
        "$i=New-Object Drawing.Bitmap $b.Width,$b.Height;"
        "[Drawing.Graphics]::FromImage($i).CopyFromScreen($b.Location,[Drawing.Point]::Empty,$b.Size);"
        f"$i.Save('{SHOTS / name}.png')"))


def running(name: str) -> int:
    return int(shell(f"@(Get-Process {name} -ErrorAction SilentlyContinue | "
                     f"Where-Object Path -like '*Rock Vein*').Count") or 0)


# El puerto de control solo se abre aquí: el programa que se entrega no lo tiene.
WATCHED = ("import sys; sys.path.insert(0, sys.argv[1]); import webview, abrir;"
           " webview.settings['REMOTE_DEBUGGING_PORT'] = 9222; sys.exit(abrir.main())")


def launch(watched: bool = True) -> tuple[str, float]:
    if LOG.exists():
        LOG.unlink()
    began = time.monotonic()
    if watched:
        subprocess.Popen([OUT / "python" / "pythonw.exe", "-c", WATCHED, OUT / "escritorio"])
    else:
        subprocess.Popen(["cmd", "/c", str(OUT / "Rock Vein.cmd")])
    while time.monotonic() - began < 180:
        text = LOG.read_text("utf-8") if LOG.exists() else ""
        if ready := re.search(r"Lista en .*?(http://\S+)", text):
            return ready[1], time.monotonic() - began
        if "No se ha abierto" in text:
            break
        time.sleep(0.5)
    screenshot("fallo")
    print(LOG.read_text("utf-8") if LOG.exists() else "sin registro")
    sys.exit("No ha arrancado")


def restore(file: str) -> str:
    done = subprocess.run([str(OUT / "Restaurar copia.cmd"), str(Path(file).resolve())],
                          input="SI\n\n", capture_output=True, text=True, encoding="utf-8")
    print(done.stdout + done.stderr)
    return done.stdout


def close() -> None:
    shell("Get-Process pythonw | ForEach-Object { $_.CloseMainWindow() }")
    for _ in range(60):
        if not running("pythonw") and not running("postgres"):
            return
        time.sleep(0.5)
    screenshot("fallo")
    sys.exit(f"Quedan procesos: {running('pythonw')} pythonw, {running('postgres')} postgres")


def attach(p):
    for _ in range(60):
        try:
            page = p.chromium.connect_over_cdp("http://127.0.0.1:9222").contexts[0].pages[0]
            # Nace vacía y luego abre la aplicación: si se le pide otra página antes, chocan.
            page.wait_for_url(re.compile(r"http://127\.0\.0\.1:"))
            return page
        except Exception:
            time.sleep(1)
    screenshot("fallo")
    print(LOG.read_text("utf-8"))
    print(shell("Get-Process pythonw,msedgewebview2 | Format-Table Id,ProcessName,MainWindowTitle"))
    sys.exit("No se ve la ventana")


SHOTS.mkdir(exist_ok=True)
with sync_playwright() as p:
    url, seconds = launch(watched=False)
    print(f"Primera vez: {seconds:.1f} s")
    time.sleep(8)
    screenshot("0-al-abrir")
    close()
    url, seconds = launch()
    page = attach(p)
    page.goto(url + "/entrar")
    screenshot("1-crear-cuenta")
    page.click("form[action='/invitado'] button")
    page.wait_for_load_state()
    assert "/entrar" not in page.url, page.url
    time.sleep(3)
    screenshot("2-invitado")
    page.click(".guest button")
    page.fill("[name=email]", "duena@example.com")
    page.fill("[name=password]", "una-clave-de-prueba")
    page.fill("[name=again]", "una-clave-de-prueba")
    page.click("form[action='/cuenta'] button")
    page.wait_for_load_state()
    assert "/entrar" not in page.url, page.url
    page.goto(url + "/ajustes")
    time.sleep(2)
    screenshot("3-ajustes")
    print("Memoria (MB):", shell(
        "[int]((Get-Process pythonw,postgres,msedgewebview2 -ErrorAction SilentlyContinue |"
        " Measure-Object WorkingSet64 -Sum).Sum/1MB)"))
    print("Puertos:", shell(
        "Get-NetTCPConnection -State Listen | Where-Object { (Get-Process -Id $_.OwningProcess)"
        ".Path -like '*Rock Vein*' } | ForEach-Object { \"$($_.LocalAddress):$($_.LocalPort)\" }"))
    # Una segunda ventana no debe tocar la primera.
    subprocess.Popen(["cmd", "/c", str(OUT / "Rock Vein.cmd")])
    time.sleep(6)
    screenshot("4-segunda-vez-abierta")
    shell("Get-Process pythonw | Where-Object MainWindowTitle -eq 'Rock Vein Portfolio Manager' |"
          " Sort-Object StartTime | Select-Object -Last 1 | Stop-Process -Force")
    assert page.goto(url + "/salud").ok
    close()
    print("Cierre: no queda ningún proceso")

    url, seconds = launch()
    print(f"Segunda vez: {seconds:.1f} s")
    page = attach(p)
    page.goto(url + "/")
    print("Sigue dentro sin volver a entrar:", "/bienvenida" not in page.url)
    copies = list((HOME / "copias").glob("diaria-*.dump"))
    assert copies and copies[0].stat().st_size
    print("Copia del día:", copies[0].name)

    shell("Get-Process pythonw | Stop-Process -Force")  # como un apagón de la aplicación
    time.sleep(2)
    print("Tras matarla quedan postgres:", running("postgres"))
    url, seconds = launch()
    page = attach(p)
    page.goto(url + "/")
    assert "/bienvenida" not in page.url
    print(f"Tras un cierre brusco: {seconds:.1f} s, con los datos")

    close()

    # Una copia que no se puede leer no cambia nada; la hecha en Linux, como la de Docker, sí.
    Path("rota.dump").write_bytes(b"nada")
    assert "siguen como estaban" in restore("rota.dump")
    assert "Listo" in restore("copia-linux/diaria.dump")
    url, seconds = launch()
    page = attach(p)
    page.goto(url + "/entrar")
    page.fill("[name=email]", "dueno-docker@example.com")
    page.fill("[name=password]", "roca-de-prueba")
    page.click("form[action='/entrar'] button")
    page.wait_for_load_state()
    assert "ORO FICTICIO" in page.content(), page.url
    print("Copias:", sorted(x.name for x in (HOME / "copias").iterdir()))
    for record in (LOG, HOME / "base.log"):
        text = record.read_text("utf-8", "replace")
        assert "example.com" not in text and "roca-de-prueba" not in text, record.name
    close()
print("Todo bien")
