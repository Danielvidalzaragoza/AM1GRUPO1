"""motor.py -- ejecuta un script de GMAT y devuelve los datos para dibujarlo.

Antes de ejecutar, añade al script un ReportFile por nave (una fila por paso del
integrador) con posición y velocidad en EarthMJ2000Eq, latitud, longitud,
altitud, elementos orbitales y la posición del Sol y de la Luna. Así cualquier
script, lo escriba Claude, el formulario o tú, se puede dibujar sin tocarlo.

Prepara GMAT igual que lanzar_gmat.py y el servidor MCP:
  * startup_con_plugin(): arranque temporal con libGBSPropio y PEI_2 en el path.
  * entorno(): el Python embebido en GMAT es este mismo Python.
y, si el script usa GBSPropio, cambia PythonModule por mcp_gmat.gbs_estadisticas
(la misma matemática) para devolver los pasos y las evaluaciones de F.
"""
from __future__ import annotations

import csv
import json
import os
import re
import shutil
import subprocess
import sys
import threading
from contextlib import nullcontext
import time
import unicodedata
from pathlib import Path

PEI2 = Path(__file__).resolve().parent.parent
if str(PEI2) not in sys.path:
    sys.path.insert(0, str(PEI2))

# GMAT_ROOT: variable de entorno; si no está, se prueban las carpetas habituales.
if not os.environ.get("GMAT_ROOT"):
    for cand in (Path.home() / "Desktop" / "GMAT", Path(r"C:\GMAT\R2026a")):
        if (cand / "bin").exists():
            os.environ["GMAT_ROOT"] = str(cand)
            break

import lanzar_gmat as lg  # noqa: E402  (lee GMAT_ROOT al importarse)

GMAT_ROOT = Path(lg.GMAT_ROOT).expanduser().resolve()
BIN = GMAT_ROOT / "bin"
OUTPUT = GMAT_ROOT / "output"
TEXTURAS = GMAT_ROOT / "data" / "graphics" / "texture"
WORK = GMAT_ROOT / "interfaz_work"          # scripts ejecutados por la interfaz
VIZ = WORK / "viz"                          # un CSV por nave en cada ejecución
STATS = WORK / "estadisticas_gbs.json"
GUARDADOS = PEI2 / "interfaz" / "scripts"   # scripts que guardas desde la interfaz
MODULO_STATS = "mcp_gmat.gbs_estadisticas"

# Columnas que se piden a GMAT por nave: (clave corta, parámetro de GMAT).
# {s} es el nombre de la nave. Sun/Luna dan la iluminación y la Luna en 3D.
COLUMNAS = [
    ("t", "{s}.UTCModJulian"),
    ("x", "{s}.EarthMJ2000Eq.X"), ("y", "{s}.EarthMJ2000Eq.Y"), ("z", "{s}.EarthMJ2000Eq.Z"),
    ("vx", "{s}.EarthMJ2000Eq.VX"), ("vy", "{s}.EarthMJ2000Eq.VY"), ("vz", "{s}.EarthMJ2000Eq.VZ"),
    ("lat", "{s}.Earth.Latitude"), ("lon", "{s}.Earth.Longitude"), ("alt", "{s}.Earth.Altitude"),
    ("sma", "{s}.Earth.SMA"), ("ecc", "{s}.Earth.ECC"), ("inc", "{s}.EarthMJ2000Eq.INC"),
    ("raan", "{s}.EarthMJ2000Eq.RAAN"), ("aop", "{s}.EarthMJ2000Eq.AOP"), ("ta", "{s}.Earth.TA"),
    ("energia", "{s}.Earth.Energy"), ("masa", "{s}.TotalMass"),
    ("sol_x", "Sun.EarthMJ2000Eq.X"), ("sol_y", "Sun.EarthMJ2000Eq.Y"), ("sol_z", "Sun.EarthMJ2000Eq.Z"),
    ("luna_x", "Luna.EarthMJ2000Eq.X"), ("luna_y", "Luna.EarthMJ2000Eq.Y"), ("luna_z", "Luna.EarthMJ2000Eq.Z"),
]
MAX_FILAS = 120_000                         # por nave; si hay más se diezma

ERROR_PAT = re.compile(r"(\*\*\*\* ERROR|error|exception|could not|failed|invalid|not found)", re.I)
BENIGNO = re.compile(r'Library ".*" did not open|Console Application Execution Failed|'
                     r"Usage: One of the following|^\s*ERROR!!!!!!", re.I)
WARN_PAT = re.compile(r"warning", re.I)
CREATE_NAVE = re.compile(r"^\s*Create\s+Spacecraft\s+([^;\r\n]+)", re.M)
BEGIN = re.compile(r"^[ \t]*BeginMissionSequence\b", re.M)
TYPE_GBS = re.compile(r"^\s*(?:GMAT\s+)?(\w+)\.Type\s*=\s*GBSPropio\s*;?\s*$", re.M)

_cerrojo = threading.Lock()                 # una ejecución de GMAT cada vez


# --------------------------------------------------------------------------
# Utilidades
# --------------------------------------------------------------------------
def consola() -> Path:
    for nombre in ("GmatConsole.exe", "GmatConsole"):
        if (BIN / nombre).exists():
            return BIN / nombre
    return BIN / "GmatConsole.exe"


def estado() -> dict:
    dll = GMAT_ROOT / "plugins" / "libGBSPropio.dll"
    return {
        "gmat_root": str(GMAT_ROOT),
        "consola": consola().exists(),
        "plugin": dll.exists(),
        "gui": (BIN / "GMAT.exe").exists(),
        "python": f"{sys.version_info.major}.{sys.version_info.minor}",
        "textura": (TEXTURAS / "ModifiedBlueMarble.jpg").exists(),
    }


def a_ascii(texto: str) -> tuple[str, bool]:
    """GMAT solo lee ASCII: quita tildes y eñes (también en comentarios)."""
    limpio = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode("ascii")
    return limpio, limpio != texto


def sin_comentarios(texto: str) -> str:
    return re.sub(r"%[^\r\n]*", "", texto)


def naves_del_script(texto: str) -> list[str]:
    nombres: list[str] = []
    for m in CREATE_NAVE.finditer(sin_comentarios(texto)):
        for n in re.split(r"[\s,]+", m.group(1).strip()):
            if re.fullmatch(r"[A-Za-z]\w*", n) and n not in nombres:
                nombres.append(n)
    return nombres


def nombre_seguro(nombre: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]", "_", nombre.strip())[:60] or "mision"


# --------------------------------------------------------------------------
# Preparar el script
# --------------------------------------------------------------------------
def inyectar_informes(texto: str, naves: list[str], viz: Path = VIZ) -> tuple[str, int, int]:
    """Añade un ReportFile por nave justo antes de BeginMissionSequence.
    Devuelve el texto, la línea donde empieza el bloque y cuántas líneas tiene."""
    m = BEGIN.search(texto)
    if not m:
        raise ValueError("El script no tiene BeginMissionSequence.")
    lineas = ["", "%  --- Añadido por la interfaz de PEI_2 para dibujar la mision (no se guarda) ---"]
    for s in naves:
        r = f"VizGUI_{s}"
        ruta = (viz / f"{s}.csv").as_posix()
        params = ", ".join(p.format(s=s) for _, p in COLUMNAS)
        lineas += [
            f"Create ReportFile {r};",
            f"GMAT {r}.Filename = '{ruta}';",
            f"GMAT {r}.FixedWidth = false;",
            f"GMAT {r}.Delimiter = ',';",
            f"GMAT {r}.Precision = 16;",
            f"GMAT {r}.WriteHeaders = true;",
            f"GMAT {r}.SolverIterations = All;",      # leer_viz se queda con la última pasada
            f"GMAT {r}.Add = {{{params}}};",
        ]
    lineas += ["%  --- Fin del bloque de la interfaz ---", ""]
    bloque = a_ascii("\n".join(lineas))[0]
    linea_ini = texto.count("\n", 0, m.start()) + 1
    return texto[:m.start()] + bloque + "\n" + texto[m.start():], linea_ini, bloque.count("\n") + 1


def desactivar_groundtrack(texto: str) -> tuple[str, list[str]]:
    """En GmatConsole un GroundTrackPlot impide que los ReportFile creados después
    escriban (y además no se ve). En la copia que se ejecuta se comentan sus líneas
    (sin borrarlas, para no mover los números de línea) y se quita de Toggle/PenUp..."""
    nombres: list[str] = []
    for m in re.finditer(r"^\s*Create\s+GroundTrackPlot\s+([^;\r\n]+)", sin_comentarios(texto), re.M):
        nombres += [n for n in re.split(r"[\s,]+", m.group(1).strip()) if n]
    if not nombres:
        return texto, []
    alguno = r"\b(?:" + "|".join(map(re.escape, nombres)) + r")\b"
    salida = []
    for linea in texto.split("\n"):
        codigo = linea.split("%")[0]
        if re.match(r"^\s*Create\s+GroundTrackPlot\b", codigo) or \
           re.match(r"^\s*(?:GMAT\s+)?" + alguno + r"\.", codigo):
            salida.append("% [interfaz] " + linea)
            continue
        m = re.match(r"^(\s*(?:Toggle|PenUp|PenDown|ClearPlot|MarkPoint)\b)(.*)$", codigo)
        if m and re.search(alguno, m.group(2)):
            resto = re.sub(alguno, "", m.group(2))
            if re.search(r"[A-Za-z_]\w*", re.sub(r"\b(On|Off)\b", "", resto)):
                salida.append(m.group(1) + " " + " ".join(resto.split()))
            else:
                salida.append("% [interfaz] " + linea)
            continue
        salida.append(linea)
    return "\n".join(salida), nombres


def con_estadisticas(texto: str) -> tuple[str, bool]:
    """Si el script usa GBSPropio, apunta PythonModule al envoltorio que guarda
    los contadores del GBS (misma matemática que numerics.gmat_puente)."""
    props = TYPE_GBS.findall(texto)
    for prop in props:
        linea = re.compile(r"^(\s*(?:GMAT\s+)?" + prop + r"\.PythonModule\s*=\s*)'[^']*'", re.M)
        if linea.search(texto):
            texto = linea.sub(r"\1'" + MODULO_STATS + "'", texto)
        else:
            tipo = re.compile(r"^(\s*(?:GMAT\s+)?" + prop + r"\.Type\s*=\s*GBSPropio\s*;?[ \t]*)$", re.M)
            texto = tipo.sub(r"\1\nGMAT " + prop + ".PythonModule = '" + MODULO_STATS + "';", texto, count=1)
    return texto, bool(props)


# --------------------------------------------------------------------------
# Leer resultados
# --------------------------------------------------------------------------
def _num(v: str) -> float | None:
    try:
        x = float(v)
    except ValueError:
        return None
    return x if x == x and abs(x) != float("inf") else None


def leer_viz(ruta: Path) -> dict | None:
    """CSV de una nave -> {clave: [valores]}, con la trayectoria final.

    El ReportFile se escribe también durante las iteraciones de Target/Optimize
    (SolverIterations = All). Cada iteración vuelve a empezar en el instante en que
    empieza el Target, así que cuando el tiempo retrocede se descarta lo escrito
    desde ese instante: al final queda la última pasada, la que ha convergido."""
    if not ruta.exists():
        return None
    with ruta.open(newline="", errors="replace") as f:
        filas = list(csv.reader(f))
    if len(filas) < 2:
        return None
    claves = [k for k, _ in COLUMNAS]
    tol = 1e-11                                     # días (~1 microsegundo)
    validas: list[list] = []
    descartadas = 0
    for fila in filas[1:]:
        if len(fila) < len(claves):
            continue
        vals = [_num(v) for v in fila[:len(claves)]]
        if vals[0] is None or vals[1] is None:
            continue
        t = vals[0]
        if validas and t < validas[-1][0] - tol:    # empieza otra iteración del solver
            while validas and validas[-1][0] > t + tol:
                validas.pop()
                descartadas += 1
            # En ese mismo instante solo vale la fila que cerraba una propagación
            # anterior (el estado antes de la maniobra); las demás eran iteraciones.
            k = len(validas)
            while k > 0 and abs(validas[k - 1][0] - t) < tol:
                k -= 1
            corte = k + 1 if (k > 0 and k < len(validas)) else k
            descartadas += len(validas) - corte
            del validas[corte:]
        if validas and vals[:7] == validas[-1][:7]:  # la nave no se movió en ese paso
            continue
        if len(validas) >= 2 and abs(validas[-1][0] - t) < tol and abs(validas[-2][0] - t) < tol:
            validas[-1] = vals                      # mismo instante: antes y después de la maniobra
            descartadas += 1
            continue
        validas.append(vals)
    datos: dict[str, list] = {k: [fila[j] for fila in validas] for j, k in enumerate(claves)}
    if descartadas:
        datos["iteraciones_descartadas"] = descartadas
    n = len(datos["t"])
    if n == 0:
        return None
    if n > MAX_FILAS:                               # diezmar conservando el último punto
        paso = -(-n // MAX_FILAS)
        idx = list(range(0, n, paso))
        if idx[-1] != n - 1:
            idx.append(n - 1)
        datos = {k: [v[i] for i in idx] for k, v in datos.items()}
        datos["diezmado"] = paso
    return datos


def leer_informe(ruta: Path, max_filas: int = 20_000) -> dict | None:
    """ReportFile del usuario (con comas o de ancho fijo) -> columnas numéricas."""
    try:
        texto = ruta.read_text(errors="replace")
    except OSError:
        return None
    lineas = [l.rstrip("\r\n") for l in texto.splitlines() if l.strip()]
    if len(lineas) < 2:
        return None
    cab = lineas[0]
    if "," in cab:
        filas = list(csv.reader(lineas))
        nombres = [h.strip() for h in filas[0]]
        cuerpo = [[c.strip() for c in r] for r in filas[1:]]
    else:                                           # ancho fijo: los nombres marcan los cortes
        inicios = [m.start() for m in re.finditer(r"\S+", cab)]
        nombres = cab.split()
        cuerpo = [[l[a:b].strip() for a, b in zip(inicios, inicios[1:] + [len(l) + 1])]
                  for l in lineas[1:]]
    if len(cuerpo) > max_filas:
        paso = -(-len(cuerpo) // max_filas)
        cuerpo = cuerpo[::paso]
    columnas = {}
    for j, n in enumerate(nombres):
        vals = [_num(r[j]) if j < len(r) else None for r in cuerpo]
        if sum(v is not None for v in vals) >= 0.8 * len(cuerpo):
            columnas[n] = vals
    if not columnas:
        return None
    return {"nombre": ruta.name, "filas": len(cuerpo), "columnas": columnas}


def _foto(carpeta: Path) -> dict[str, float]:
    if not carpeta.exists():
        return {}
    return {str(f): f.stat().st_mtime for f in carpeta.glob("*") if f.is_file()}


# --------------------------------------------------------------------------
# Ejecutar
# --------------------------------------------------------------------------
def ejecutar(texto: str, nombre: str = "mision", timeout_s: int = 900,
             *, carpeta: Path | None = None) -> dict:
    """Ejecuta el script en GmatConsole y devuelve resultado + datos por nave."""
    nombre = nombre_seguro(nombre)
    texto, cambiado = a_ascii(texto.replace("\r\n", "\n"))
    avisos = ["Se han quitado tildes/eñes: GMAT solo admite ASCII."] if cambiado else []
    naves = naves_del_script(texto)
    if not BEGIN.search(texto):
        return {"ok": False, "errores": ["El script no tiene BeginMissionSequence."], "avisos": avisos}
    if not consola().exists():
        return {"ok": False, "errores": [f"No encuentro GmatConsole en {BIN}. Revisa GMAT_ROOT."]}

    work = WORK if carpeta is None else carpeta
    viz = work / VIZ.name
    stats = work / STATS.name
    output = OUTPUT if carpeta is None else work / "output"
    with (_cerrojo if carpeta is None else nullcontext()):
        work.mkdir(parents=True, exist_ok=True)
        if carpeta is None:
            shutil.rmtree(viz, ignore_errors=True)
        else:
            output.mkdir()
            (work / "tmp").mkdir()
        viz.mkdir(parents=True, exist_ok=True)
        original = work / f"{nombre}.script"
        original.write_text(texto, encoding="ascii")
        preparado, trazas = desactivar_groundtrack(texto)
        if trazas:
            avisos.append(f"GroundTrackPlot {', '.join(trazas)} desactivado al ejecutar en consola "
                          "(la traza sobre el suelo la dibuja la interfaz).")
        preparado, linea_bloque, n_bloque = (inyectar_informes(preparado, naves, viz) if naves
                                             else (preparado, 0, 0))
        preparado, usa_gbs = con_estadisticas(preparado)
        ejecutado = work / f"{nombre}__interfaz.script"
        ejecutado.write_text(preparado, encoding="ascii")

        try:
            arranque = lg.startup_con_plugin(carpeta)
        except SystemExit as e:                 # falta la DLL del plugin
            return {"ok": False, "errores": [str(e.code)]}
        env = lg.entorno()
        env["GBS_STATS_FILE"] = str(stats)
        if carpeta is not None:
            env.update(TEMP=str(work / "tmp"), TMP=str(work / "tmp"))
        stats.unlink(missing_ok=True)
        cmd = [str(consola()), "-s", str(arranque), "--verbose", "off", "--run", str(ejecutado)]
        antes = _foto(output)
        t0 = time.time()
        try:
            proc = subprocess.run(cmd, cwd=BIN, env=env, capture_output=True, text=True,
                                  errors="replace", timeout=timeout_s,
                                  creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            salida = (proc.stdout or "") + ("\n" + proc.stderr if proc.stderr else "")
            codigo = proc.returncode
        except subprocess.TimeoutExpired as e:
            salida = e.stdout if isinstance(e.stdout, str) else ""
            return {"ok": False, "errores": [f"GMAT superó el tiempo límite ({timeout_s} s). "
                                             "Acorta la misión o usa menos fuerzas."],
                    "salida": (salida or "")[-6000:], "avisos": avisos}
        segundos = round(time.time() - t0, 2)

        lineas = salida.splitlines()
        errores = [l.strip() for l in lineas if ERROR_PAT.search(l) and not BENIGNO.search(l)]
        # GMAT cita la línea con error en la línea siguiente ("   12: GMAT ...")
        for i, l in enumerate(lineas):
            if "**** ERROR" in l and i + 1 < len(lineas) and lineas[i + 1].strip().startswith('"'):
                cita = lineas[i + 1].strip()
                if cita not in errores:
                    errores.append(cita)
        if linea_bloque and errores:
            avisos.append(f"Los números de línea de GMAT se refieren al script preparado: a partir de la "
                          f"línea {linea_bloque} hay {n_bloque} líneas añadidas por la interfaz.")

        datos_naves = {}
        for s in naves:
            d = leer_viz(viz / f"{s}.csv")
            if d:
                datos_naves[s] = d

        despues = _foto(output)
        informes = []
        for f in sorted(despues):
            p = Path(f)
            if antes.get(f) == despues[f] or p.name == "GmatLog.txt":
                continue
            if p.suffix.lower() in (".txt", ".csv", ".report", ".dat"):
                inf = leer_informe(p)
                if inf:
                    informes.append(inf)

        res = {
            "ok": codigo == 0 and not any("**** ERROR" in e for e in errores),
            "codigo": codigo,
            "segundos": segundos,
            "script": str(original),
            "script_ejecutado": str(ejecutado),
            "naves": naves,
            "datos": datos_naves,
            "informes": informes,
            "errores": errores[:40],
            "avisos": (avisos + [l.strip() for l in lineas if WARN_PAT.search(l)])[:30],
            "salida": salida[-8000:],
        }
        if usa_gbs and stats.exists():
            try:
                st = json.loads(stats.read_text())
                pasos = st.get("aceptados", 0) + st.get("rechazados", 0)
                st["feval_por_intento"] = round(st["n_feval"] / pasos, 1) if pasos else None
                res["gbs"] = st
            except (ValueError, KeyError):
                pass
        return res


def abrir_en_gmat(texto: str, nombre: str = "mision") -> dict:
    """Abre la interfaz gráfica de GMAT con el script (OrbitView, GroundTrackPlot...)."""
    texto, _ = a_ascii(texto.replace("\r\n", "\n"))
    WORK.mkdir(parents=True, exist_ok=True)
    ruta = WORK / f"{nombre_seguro(nombre)}.script"
    ruta.write_text(texto, encoding="ascii")
    try:
        pid = lg.lanzar(ruta)
    except SystemExit as e:
        return {"ok": False, "error": str(e.code)}
    return {"ok": True, "pid": pid, "script": str(ruta)}


# --------------------------------------------------------------------------
# Scripts disponibles
# --------------------------------------------------------------------------
def lista_scripts() -> list[dict]:
    grupos = [("PEI_2", PEI2, "*.script"), ("PEI_2 / mcp_gmat", PEI2 / "mcp_gmat", "*.script"),
              ("Guardados", GUARDADOS, "*.script")]
    res = []
    for grupo, carpeta, patron in grupos:
        if carpeta.exists():
            for f in sorted(carpeta.glob(patron), key=lambda p: p.stat().st_mtime, reverse=True):
                res.append({"grupo": grupo, "nombre": f.stem,
                            "ruta": f.relative_to(PEI2).as_posix()})
    return res


def leer_script(ruta_rel: str) -> str:
    p = (PEI2 / ruta_rel).resolve()
    if PEI2 not in p.parents or p.suffix != ".script":
        raise ValueError("Solo se pueden abrir .script de PEI_2")
    return p.read_text(encoding="utf-8", errors="replace")


def guardar_script(texto: str, nombre: str) -> str:
    GUARDADOS.mkdir(parents=True, exist_ok=True)
    ruta = GUARDADOS / f"{nombre_seguro(nombre)}.script"
    ruta.write_text(a_ascii(texto.replace("\r\n", "\n"))[0], encoding="ascii")
    return ruta.relative_to(PEI2).as_posix()
