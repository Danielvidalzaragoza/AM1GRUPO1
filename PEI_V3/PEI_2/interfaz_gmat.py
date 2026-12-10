"""Interfaz gráfica de PEI_2: pides una misión (a Claude o con el formulario), se
ejecuta en GMAT con nuestro GBS (GBSPropio) y ves la órbita en 3D, la traza sobre
el suelo y las gráficas con los datos que ha calculado GMAT.

    py interfaz_gmat.py                  # abre la ventana
    py interfaz_gmat.py mision.script    # y además abre y ejecuta ese script de PEI_2
    py interfaz_gmat.py --no-abrir       # solo el servidor (abre tú la URL)

Usa el mismo Python con el que se compiló el plugin, igual que lanzar_gmat.py
(ver INSTALACION.md). Para pedir
scripts a Claude hace falta Claude Code (la extensión de VS Code ya lo trae).
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import time
import webbrowser
from pathlib import Path

PEI2 = Path(__file__).resolve().parent
sys.path.insert(0, str(PEI2))

from interfaz import claude_gmat, motor, servidor  # noqa: E402


def python_del_plugin() -> str | None:
    cache = PEI2 / "gmat_plugin" / "build" / "CMakeCache.txt"
    if not cache.exists():
        return None
    m = re.search(r"FIND_PACKAGE_MESSAGE_DETAILS_Python3:INTERNAL=.*\]\[v(\d+\.\d+)",
                  cache.read_text(errors="replace"))
    return m.group(1) if m else None


def abrir_ventana(url: str) -> None:
    """Ventana de aplicación (Edge o Chrome con --app); si no, el navegador."""
    candidatos = [
        shutil.which("msedge"),
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        shutil.which("chrome"),
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
    ]
    for exe in candidatos:
        if exe and Path(exe).exists():
            subprocess.Popen([exe, f"--app={url}", "--window-size=1680,1000"],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return
    webbrowser.open(url)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("script", nargs="?", help="script de PEI_2 que se abre y se ejecuta al empezar")
    ap.add_argument("--puerto", type=int, default=0, help="puerto (por defecto el primero libre desde 8765)")
    ap.add_argument("--no-abrir", action="store_true", help="no abrir la ventana")
    args = ap.parse_args()
    script_rel = None
    if args.script:
        p = Path(args.script).resolve()
        try:
            script_rel = p.relative_to(PEI2).as_posix()
        except ValueError:
            sys.exit(f"{p} no está dentro de PEI_2")
        if not p.exists():
            sys.exit(f"No existe {p}")

    est = motor.estado()
    py = f"{sys.version_info.major}.{sys.version_info.minor}"
    print(f"GMAT:          {est['gmat_root']}  (consola: {'sí' if est['consola'] else 'NO'}, "
          f"plugin GBSPropio: {'sí' if est['plugin'] else 'NO'})")
    plug = python_del_plugin()
    if plug and plug != py:
        print(f"AVISO: este Python es {py} y el plugin se compiló con {plug}. "
              f"Arranca la interfaz con  py -{plug} interfaz_gmat.py")
    cli = claude_gmat.encontrar_cli()
    print(f"Claude Code:   {cli or 'no encontrado (el formulario funciona igual)'}")

    _, url = servidor.arrancar(args.puerto)
    print(f"Interfaz en    {url}")
    if script_rel:
        from urllib.parse import quote
        url += f"?script={quote(script_rel)}"
    print("Cierra esta consola (o Ctrl+C) para terminar.")
    if not args.no_abrir:
        abrir_ventana(url)
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        print("\nAdiós.")


if __name__ == "__main__":
    main()
