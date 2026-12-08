"""
gmat_mcp.py -- servidor MCP para que Claude ejecute GMAT con nuestro GBS (GBSPropio).

Claude (el "host") arranca este programa como proceso hijo y le habla por
stdin/stdout (transporte stdio). Cada función marcada con @mcp.tool() es una
herramienta que Claude puede llamar; el SDK genera el esquema de argumentos a
partir de las anotaciones de tipo y del docstring.

Diferencia con lanzar_gmat.py: aquel abre la interfaz de GMAT para que mires tú.
Este lanza GmatConsole (GMAT sin ventanas), espera a que termine y le devuelve a
Claude en texto lo que ha pasado. Para preparar GMAT reutiliza las dos funciones
de lanzar_gmat.py:
  * startup_con_plugin(): archivo de arranque temporal con PLUGIN = libGBSPropio,
    PYTHON_MODULE_PATH = PEI_2 y las otras versiones de Python desactivadas.
  * entorno(): PATH y PYTHONPATH para que el Python embebido en GMAT sea este.

Además, en los scripts que usan GBSPropio cambia PythonModule por
mcp_gmat.gbs_estadisticas, que llama al mismo numerics.gmat_puente y guarda los
contadores (pasos, evaluaciones de F) en un JSON que el servidor devuelve.

Configuración por variables de entorno:
  GMAT_ROOT         carpeta de GMAT (la que contiene bin/, output/, plugins/)
  GMAT_CONSOLE      (opcional) ruta explícita a GmatConsole
  GMAT_MCP_WORKDIR  (opcional) dónde guardar los scripts que escribe Claude
                    (por defecto: GMAT_ROOT/mcp_work)
  PEI2_DIR          (opcional) carpeta PEI_2 (por defecto: la carpeta padre de esta)

Arráncalo con el MISMO Python contra el que se compiló libGBSPropio.dll.
"""
from __future__ import annotations

import csv
import fnmatch
import importlib.util
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

try:                                    # SDK oficial de MCP, versión 2.x
    from mcp.server.mcpserver import MCPServer as _Server
    from mcp.server.mcpserver.exceptions import ToolError
except ImportError:                     # versión 1.x
    from mcp.server.fastmcp import FastMCP as _Server
    from mcp.server.fastmcp.exceptions import ToolError
from mcp.types import ToolAnnotations

# --------------------------------------------------------------------------
# Rutas
# --------------------------------------------------------------------------
AQUI = Path(__file__).resolve().parent                       # PEI_2/mcp_gmat
PEI2 = Path(os.environ.get("PEI2_DIR", AQUI.parent)).expanduser().resolve()
sys.path.insert(0, str(PEI2))
import lanzar_gmat as lg                # noqa: E402  (lee GMAT_ROOT al importarse)

GMAT_ROOT = Path(lg.GMAT_ROOT).expanduser().resolve()
BIN = GMAT_ROOT / "bin"
OUTPUT = GMAT_ROOT / "output"
SAMPLES = GMAT_ROOT / "samples"
PLUGINS = GMAT_ROOT / "plugins"
WORK = Path(os.environ.get("GMAT_MCP_WORKDIR", GMAT_ROOT / "mcp_work")).expanduser().resolve()
ALLOWED = [GMAT_ROOT, WORK, PEI2]       # el servidor no lee ni escribe fuera de aquí
FOLDERS = {"output": OUTPUT, "samples": SAMPLES, "work": WORK, "plugins": PLUGINS,
           "bin": BIN, "pei2": PEI2}
STATS = WORK / "ultimas_estadisticas_gbs.json"
MODULO_STATS = "mcp_gmat.gbs_estadisticas"


def _console() -> Path:
    """Localiza GmatConsole (GmatConsole.exe en Windows)."""
    if os.environ.get("GMAT_CONSOLE"):
        return Path(os.environ["GMAT_CONSOLE"]).expanduser().resolve()
    for name in ("GmatConsole.exe", "GmatConsole"):
        if (BIN / name).exists():
            return BIN / name
    return BIN / ("GmatConsole.exe" if os.name == "nt" else "GmatConsole")


def _inside_allowed(p: Path) -> bool:
    p = p.resolve()
    return any(p == a or a in p.parents for a in ALLOWED)


def _resolve(path: str) -> Path:
    """Acepta 'output/x.txt', 'pei2/mision.script', 'work/caso.script',
    'samples/Ex.script' o una ruta absoluta dentro de las carpetas permitidas."""
    first, _, rest = path.replace("\\", "/").partition("/")
    p = FOLDERS[first] / rest if first in FOLDERS and rest else Path(path)
    if not p.is_absolute():
        p = GMAT_ROOT / p
    p = p.resolve()
    if not _inside_allowed(p):
        raise ToolError(f"Ruta fuera de las carpetas permitidas ({', '.join(map(str, ALLOWED))}): {p}")
    return p


def _snapshot(folder: Path) -> dict[str, float]:
    if not folder.exists():
        return {}
    return {str(f): f.stat().st_mtime for f in folder.rglob("*") if f.is_file()}


ERROR_PAT = re.compile(r"(error|exception|could not|failed|invalid|not found|did not open)", re.I)
WARN_PAT = re.compile(r"warning", re.I)
TYPE_GBS = re.compile(r"^\s*(?:GMAT\s+)?(\w+)\.Type\s*=\s*GBSPropio\s*;?\s*$", re.M)


def _arranque_gbs() -> Path:
    """Archivo de arranque temporal con el plugin (el de lanzar_gmat.py)."""
    try:
        return lg.startup_con_plugin()
    except SystemExit as e:              # lanzar_gmat usa sys.exit si falta la DLL
        raise ToolError(str(e.code))


def _con_estadisticas(script: Path) -> Path:
    """Si el script usa GBSPropio, guarda en work/ una copia cuyo PythonModule es
    el envoltorio que registra estadísticas. Si no, devuelve el script tal cual."""
    text = script.read_text(encoding="utf-8", errors="replace")
    props = TYPE_GBS.findall(text)
    if not props:
        return script
    for prop in props:
        linea = re.compile(r"^(\s*(?:GMAT\s+)?" + prop + r"\.PythonModule\s*=\s*)'[^']*'", re.M)
        if linea.search(text):
            text = linea.sub(r"\1'" + MODULO_STATS + "'", text)
        else:                            # justo después de la línea Type
            tipo = re.compile(r"^(\s*(?:GMAT\s+)?" + prop + r"\.Type\s*=\s*GBSPropio\s*;?\s*)$", re.M)
            text = tipo.sub(r"\1\nGMAT " + prop + ".PythonModule = '" + MODULO_STATS + "';", text, count=1)
    WORK.mkdir(parents=True, exist_ok=True)
    copia = WORK / f"{script.stem}__mcp.script"
    copia.write_text(text, encoding="utf-8")
    return copia


def _run(script_path: Path, timeout_s: int, con_gbs: bool) -> dict:
    exe = _console()
    if not exe.exists():
        return {"ok": False, "error": f"No encuentro GmatConsole en {exe}. Revisa GMAT_ROOT."}
    cmd, env, to_run = [str(exe)], None, script_path
    if con_gbs:
        cmd += ["-s", str(_arranque_gbs())]
        env = lg.entorno()
        env["GBS_STATS_FILE"] = str(STATS)
        WORK.mkdir(parents=True, exist_ok=True)
        STATS.unlink(missing_ok=True)
        to_run = _con_estadisticas(script_path)
    # --run: ejecuta una vez y sale.  --verbose off: no imprime la secuencia.
    cmd += ["--verbose", "off", "--run", str(to_run)]
    before = _snapshot(OUTPUT)
    t0 = time.time()
    try:
        proc = subprocess.run(cmd, cwd=BIN, env=env, capture_output=True, text=True,
                              errors="replace", timeout=timeout_s)
    except subprocess.TimeoutExpired as e:
        out = e.stdout if isinstance(e.stdout, str) else ""
        return {"ok": False, "timeout_s": timeout_s,
                "error": "GMAT superó el tiempo límite; sube timeout_s o acorta la misión.",
                "stdout_tail": (out or "")[-3000:]}
    elapsed = round(time.time() - t0, 2)
    out = (proc.stdout or "") + ("\n" + proc.stderr if proc.stderr else "")
    lines = out.splitlines()
    after = _snapshot(OUTPUT)
    changed = sorted(os.path.relpath(f, OUTPUT) for f, m in after.items() if before.get(f) != m)
    res = {
        "ok": proc.returncode == 0,
        "returncode": proc.returncode,
        "elapsed_s": elapsed,
        "script": str(script_path),
        "con_gbs": con_gbs,
        "errors": [l.strip() for l in lines if ERROR_PAT.search(l)][:40],
        "warnings": [l.strip() for l in lines if WARN_PAT.search(l)][:20],
        "new_or_updated_outputs": changed,
        "stdout_tail": out[-4000:],
    }
    if to_run != script_path:
        res["script_ejecutado"] = str(to_run)
    if con_gbs and STATS.exists():
        try:
            st = json.loads(STATS.read_text())
            pasos = st.get("aceptados", 0) + st.get("rechazados", 0)
            st["feval_por_intento"] = round(st["n_feval"] / pasos, 1) if pasos else None
            res["gbs"] = st
        except (ValueError, KeyError):
            pass
    return res


def _python_del_plugin() -> str | None:
    """Versión de Python contra la que se compiló el plugin (CMakeCache del build)."""
    cache = PEI2 / "gmat_plugin" / "build" / "CMakeCache.txt"
    if not cache.exists():
        return None
    m = re.search(r"FIND_PACKAGE_MESSAGE_DETAILS_Python3:INTERNAL=.*\]\[v(\d+\.\d+)", cache.read_text(errors="replace"))
    return m.group(1) if m else None


# --------------------------------------------------------------------------
# Servidor y herramientas
# --------------------------------------------------------------------------
mcp = _Server(
    "gmat",
    instructions=(
        "Herramientas para ejecutar NASA GMAT en modo consola con el integrador GBSPropio "
        "(GBS del grupo, en Python). Flujo típico: gmat_status -> run_script o run_script_file "
        "-> list_files('output') -> report_stats/read_file. Los ReportFile con nombre relativo "
        "se escriben en output/. Las ventanas (OrbitView, GroundTrackPlot) no se ven en consola: "
        "para analizar algo, la misión debe escribir un ReportFile."
    ),
)
READ_ONLY = ToolAnnotations(readOnlyHint=True)


@mcp.tool(annotations=READ_ONLY)
def gmat_status(check_startup: bool = True) -> dict:
    """Comprueba que todo está listo para GBSPropio: rutas, GmatConsole, la DLL del
    plugin, la versión de Python del servidor frente a la del plugin y numpy. Con
    check_startup arranca GmatConsole --version con el plugin y recoge los errores."""
    dll = PLUGINS / "libGBSPropio.dll"
    py_srv = f"{sys.version_info.major}.{sys.version_info.minor}"
    py_plg = _python_del_plugin()
    info = {
        "gmat_root": str(GMAT_ROOT), "console": str(_console()), "console_exists": _console().exists(),
        "pei2": str(PEI2), "plugin_dll": str(dll), "plugin_exists": dll.exists(),
        "python_servidor": py_srv, "python_plugin": py_plg,
        "python_coincide": (py_plg == py_srv) if py_plg else None,
        "numpy": importlib.util.find_spec("numpy") is not None,
        "output_dir": str(OUTPUT), "work_dir": str(WORK),
    }
    if check_startup and _console().exists() and dll.exists():
        try:
            p = subprocess.run([str(_console()), "-s", str(_arranque_gbs()), "--version"], cwd=BIN,
                               env=lg.entorno(), capture_output=True, text=True,
                               errors="replace", timeout=120)
            out = (p.stdout or "") + (p.stderr or "")
            info["version_output"] = out[-2500:]
            info["startup_problems"] = [l.strip() for l in out.splitlines() if ERROR_PAT.search(l)][:30]
        except subprocess.TimeoutExpired:
            info["startup_problems"] = ["GmatConsole --version no terminó en 120 s"]
    return info


@mcp.tool()
def run_script(script_text: str, name: str = "caso", timeout_s: int = 600, con_gbs: bool = True) -> dict:
    """Guarda script_text como work/<name>.script y lo ejecuta con GmatConsole.
    Con con_gbs (por defecto) carga el plugin GBSPropio y, si el script lo usa,
    devuelve en 'gbs' los pasos aceptados y rechazados y las evaluaciones de F.
    Devuelve también si terminó bien, el tiempo, errores, avisos, los ficheros de
    output/ creados o modificados y el final de la salida."""
    safe = re.sub(r"[^A-Za-z0-9_.-]", "_", name) or "caso"
    WORK.mkdir(parents=True, exist_ok=True)
    path = WORK / f"{safe}.script"
    path.write_text(script_text, encoding="utf-8")
    return _run(path, timeout_s, con_gbs)


@mcp.tool()
def run_script_file(path: str, timeout_s: int = 600, con_gbs: bool = True) -> dict:
    """Ejecuta un .script que ya existe, por ejemplo 'pei2/mcp_gmat/mision_informe.script',
    'pei2/mcp_gmat/validacion_GBSPropio_vs_PD78.script' o 'samples/Ex_Integrators.script'."""
    p = _resolve(path)
    if not p.exists():
        return {"ok": False, "error": f"No existe {p}"}
    return _run(p, timeout_s, con_gbs)


@mcp.tool(annotations=READ_ONLY)
def list_files(where: str = "output", pattern: str = "*", limit: int = 200) -> list[dict]:
    """Lista ficheros de 'output', 'pei2', 'work', 'samples', 'plugins' o 'bin'
    (más recientes primero) con tamaño y fecha."""
    folder = FOLDERS.get(where)
    if folder is None:
        raise ToolError(f"where debe ser uno de {sorted(FOLDERS)}")
    if not folder.exists():
        return []
    files = [f for f in folder.rglob("*") if f.is_file() and fnmatch.fnmatch(f.name, pattern)
             and ".git" not in f.parts and "build" not in f.relative_to(folder).parts]
    files.sort(key=lambda f: f.stat().st_mtime, reverse=True)
    return [{"path": f"{where}/{f.relative_to(folder).as_posix()}", "bytes": f.stat().st_size,
             "modified": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(f.stat().st_mtime))}
            for f in files[:limit]]


@mcp.tool(annotations=READ_ONLY)
def read_file(path: str, max_chars: int = 20000, tail: bool = False) -> str:
    """Lee un fichero de texto (informe, script, log, código de PEI_2).
    Con tail=True devuelve el final en lugar del principio."""
    p = _resolve(path)
    if not p.is_file():
        raise ToolError(f"No existe el fichero {p}")
    text = p.read_text(encoding="utf-8", errors="replace")
    if len(text) <= max_chars:
        return text
    cut = text[-max_chars:] if tail else text[:max_chars]
    return f"[{len(text)} caracteres; se muestran {max_chars} del {'final' if tail else 'principio'}]\n" + cut


def _parse_report(text: str) -> tuple[list[str], list[list[str]]]:
    lines = [l.rstrip("\n") for l in text.splitlines() if l.strip()]
    if not lines:
        return [], []
    header = lines[0]
    if "," in header:                                   # Delimiter = ','
        rows = list(csv.reader(lines))
        return [h.strip() for h in rows[0]], [[c.strip() for c in r] for r in rows[1:]]
    # Columnas de ancho fijo (por defecto en GMAT): los inicios de cada nombre de
    # la cabecera marcan los cortes, así una fecha con espacios no se parte.
    starts = [m.start() for m in re.finditer(r"\S+", header)]
    names = header.split()
    rows = []
    for l in lines[1:]:
        cells = [l[s:e].strip() for s, e in zip(starts, starts[1:] + [len(l) + 1])]
        rows.append(cells)
    return names, rows


@mcp.tool(annotations=READ_ONLY)
def report_stats(path: str) -> dict:
    """Resumen de un ReportFile sin pasar el fichero entero: columnas, número de
    filas y, para cada columna numérica, primero, último, mínimo, máximo y media."""
    p = _resolve(path)
    if not p.is_file():
        raise ToolError(f"No existe el fichero {p}")
    names, rows = _parse_report(p.read_text(errors="replace"))
    stats = {}
    for j, n in enumerate(names):
        vals = []
        for r in rows:
            try:
                vals.append(float(r[j]))
            except (ValueError, IndexError):
                pass
        if vals and len(vals) >= 0.8 * len(rows):
            stats[n] = {"first": vals[0], "last": vals[-1], "min": min(vals),
                        "max": max(vals), "mean": sum(vals) / len(vals)}
        else:
            stats[n] = {"type": "text", "first": rows[0][j] if rows else None,
                        "last": rows[-1][j] if rows else None}
    return {"columns": names, "rows": len(rows), "stats": stats}


if __name__ == "__main__":
    if not (GMAT_ROOT / "bin").exists():
        print(f"Aviso: GMAT_ROOT no apunta a una instalación de GMAT ({GMAT_ROOT})", file=sys.stderr)
    mcp.run()          # transporte stdio (nunca imprimas en stdout: es el canal del protocolo)
