"""Abre GMAT con mision.script, que usa NUESTRO GBS como integrador (Prop.Type = GBSPropio).

Ejecutar desde cualquier sitio (o con "Run" de VS Code):
    python lanzar_gmat.py              # abre mision.script
    python lanzar_gmat.py otra.script  # abre otra mision

GMAT carga el plugin libGBSPropio.dll (C:\\GMAT\\R2026a\\plugins), que en cada paso
llama a numerics/gmat_puente.py -> numerics/gbs.py. La orbita inicial y el resto
de la mision se cambian en mision.script (a mano o en GMAT y File > Save).

Requisitos: GMAT R2026a con el plugin compilado (gmat_plugin/compilar_windows.bat)
y la variable GMAT_ROOT (por defecto C:\\GMAT\\R2026a).
"""
import os
import re
import site
import subprocess
import sys
import tempfile
from pathlib import Path

PEI2 = Path(__file__).resolve().parent
GMAT_ROOT = Path(os.environ.get("GMAT_ROOT", r"C:\GMAT\R2026a"))
MISION = PEI2 / "mision.script"


def startup_con_plugin(carpeta: Path = None) -> Path:
    """Copia del startup file de GMAT con el plugin GBSPropio (no toca GMAT)."""
    plugin = GMAT_ROOT / "plugins" / "libGBSPropio"
    if not plugin.with_suffix(".dll").exists():
        sys.exit(f"No encuentro {plugin}.dll: compila el plugin con gmat_plugin/compilar_windows.bat")
    pyver = f"py{sys.version_info.major}{sys.version_info.minor}"
    lineas = []
    for l in (GMAT_ROOT / "bin" / "gmat_startup_file.txt").read_text(errors="ignore").splitlines():
        m = re.match(r"^\s*PLUGIN\s*=\s*\S*_(py\d+)\s*$", l)
        if m and m.group(1) != pyver:      # dos versiones de Python en GMAT dan problemas
            l = "# " + l
        if carpeta is not None and re.match(r"^\s*OUTPUT_PATH\s*=", l):
            l = f"OUTPUT_PATH             = {(carpeta / 'output').as_posix()}/"
        lineas.append(l)
    lineas += [f"PLUGIN                  = {plugin}",
               f"PYTHON_MODULE_PATH      = {PEI2}"]
    destino = (carpeta / "startup.txt" if carpeta is not None
               else Path(tempfile.gettempdir()) / "PEI2_gmat_startup.txt")
    destino.write_text("\n".join(lineas) + "\n")
    return destino


def entorno() -> dict:
    """Entorno para que el Python embebido en GMAT sea este mismo Python."""
    env = dict(os.environ)
    env["GBS_PEI2_PATH"] = str(PEI2)
    env.setdefault("OS", "Windows_NT")            # GMAT lo usa para reconocer rutas C:/...
    rutas = [str(PEI2)] + [p for p in site.getsitepackages() if os.path.isdir(p)]
    rutas.append(site.getusersitepackages())
    env["PYTHONPATH"] = os.pathsep.join(rutas + [env.get("PYTHONPATH", "")]).strip(os.pathsep)
    env["PATH"] = os.pathsep.join([sys.base_prefix, str(Path(sys.base_prefix) / "DLLs"),
                                   env.get("PATH", "")])     # python3XX.dll
    return env


def lanzar(mision: Path = MISION) -> int:
    """Abre GMAT.exe, ejecuta la mision y deja la ventana abierta (sin --exit)."""
    gui = GMAT_ROOT / "bin" / "GMAT.exe"
    if not gui.exists():
        sys.exit(f"No encuentro {gui}: define GMAT_ROOT con la carpeta de GMAT")
    cmd = [str(gui), "-s", str(startup_con_plugin()), "--run", str(Path(mision).resolve())]
    flags = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS
    try:                                          # que GMAT siga abierto al terminar este script
        p = subprocess.Popen(cmd, cwd=gui.parent, env=entorno(),
                             creationflags=flags | subprocess.CREATE_BREAKAWAY_FROM_JOB)
    except OSError:
        p = subprocess.Popen(cmd, cwd=gui.parent, env=entorno(), creationflags=flags)
    print(f"GMAT abierto con {Path(mision).name} (pid {p.pid})")
    return p.pid


if __name__ == "__main__":
    lanzar(Path(sys.argv[1]) if len(sys.argv) > 1 else MISION)
