"""esfuerzo.py -- esfuerzo computacional y ejecución en paralelo para la interfaz.

1) resumen(): convierte los contadores que deja interfaz/gbs_perfil.py en las cifras
   de esfuerzo de UNA ejecución (evaluaciones de F, tiempo dentro de F, columnas de la
   tabla de extrapolación, cota de aceleración por filas...).

2) Campaña en paralelo: ejecuta el script que hay en el editor en varias variantes a la
   vez (otras tolerancias, otros integradores de GMAT, repeticiones, referencia PD78) con
   varios GmatConsole simultáneos, y compara coste y error. Cada variante tiene su
   carpeta, su archivo de arranque y su fichero de estadísticas, así que no se pisan.
   Corre en un hilo; la interfaz consulta el avance con /api/paralelo?id=...
"""
from __future__ import annotations

import json
import math
import os
import re
import subprocess
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import motor

NATIVOS_OK = ("PrinceDormand78", "RungeKutta89", "RungeKutta68", "PrinceDormand45")
SOLO_GBS = ("AbsoluteTolerance", "MaxDepth", "PythonModule")
REF_TOL = 1e-13
TRABAJO = motor.GMAT_ROOT / "interfaz_work" / "paralelo"


# --------------------------------------------------------------------------
# 1) Esfuerzo de una ejecución
# --------------------------------------------------------------------------
def _num(x):
    return x if isinstance(x, (int, float)) and math.isfinite(x) else None


def resumen(gbs: dict, segundos: float | None) -> dict:
    """Cifras de esfuerzo a partir de res['gbs'] (lo que escribió gbs_perfil.py)."""
    ac, rech = int(gbs.get("aceptados", 0)), int(gbs.get("rechazados", 0))
    n = int(gbs.get("n_feval", 0))
    intentos = ac + rech
    r = {"evaluaciones": n, "pasos": ac, "rechazados": rech, "intentos": intentos,
         "F_por_intento": round(n / intentos, 1) if intentos else None,
         "tasa_rechazo": round(rech / intentos, 4) if intentos else None,
         "tiempo_gmat_s": segundos, "detallado": "t_F_s" in gbs}
    if "t_F_s" not in gbs:                       # contadores de mcp_gmat/gbs_estadisticas.py
        return r
    t_paso, t_F = float(gbs["t_paso_s"]), float(gbs["t_F_s"])
    cols = {int(k): int(v) for k, v in (gbs.get("columnas") or {}).items()}
    tot = sum(cols.values())
    r.update({
        "tiempo_paso_s": round(t_paso, 4),
        "tiempo_F_s": round(t_F, 4),
        "tiempo_gbs_s": round(max(t_paso - t_F, 0.0), 4),
        "tiempo_otros_s": round(max(segundos - t_paso, 0.0), 3) if segundos is not None else None,
        "us_por_F": round(1e6 * t_F / n, 2) if n else None,
        "pct_F": round(100 * t_F / t_paso, 1) if t_paso else None,
        "columnas": dict(sorted(cols.items())),
        "k_medio": round(sum(k * c for k, c in cols.items()) / tot, 2) if tot else None,
        "speedup_filas_inf": round(gbs["trabajo"] / gbs["camino"], 2) if gbs.get("camino") else None,
        "speedup_filas_4": round(gbs["trabajo"] / gbs["trabajo_4"], 2) if gbs.get("trabajo_4") else None,
    })
    return r


# --------------------------------------------------------------------------
# 2) Preparar variantes del script
# --------------------------------------------------------------------------
def _sin_coment(t: str) -> str:
    return re.sub(r"%[^\r\n]*", "", t)


def propagadores(t: str) -> list[str]:
    nombres: list[str] = []
    for m in re.finditer(r"^\s*Create\s+Propagator\s+([^;]+);", _sin_coment(t), re.M):
        nombres += [n for n in re.split(r"[\s,]+", m.group(1).strip()) if n]
    return nombres


def tipo_de(t: str, p: str) -> str | None:
    m = re.search(r"^\s*(?:GMAT\s+)?" + re.escape(p) + r"\.Type\s*=\s*([A-Za-z0-9_]+)\s*;", _sin_coment(t), re.M)
    return m.group(1) if m else None


def _fijar(t: str, p: str, campo: str, valor: str) -> str:
    pat = re.compile(r"^(\s*(?:GMAT\s+)?" + re.escape(p) + r"\." + campo + r"\s*=\s*)[^;]*;", re.M)
    if pat.search(t):
        return pat.sub(lambda m: f"{m.group(1)}{valor};", t, count=1)
    tp = re.compile(r"^(\s*(?:GMAT\s+)?" + re.escape(p) + r"\.Type\s*=\s*[^;]*;[ \t]*)$", re.M)
    return tp.sub(lambda m: f"{m.group(1)}\nGMAT {p}.{campo} = {valor};", t, count=1)


def _quitar(t: str, p: str, campo: str) -> str:
    return re.sub(r"^\s*(?:GMAT\s+)?" + re.escape(p) + r"\." + campo + r"\s*=[^;]*;[ \t]*\r?\n", "", t, flags=re.M)


def _con_informes(t: str, naves: list[str], carpeta: Path) -> str:
    m = motor.BEGIN.search(t)
    if not m:
        raise ValueError("El script no tiene BeginMissionSequence.")
    b = ["", "%  --- anadido por la interfaz (campana en paralelo): estado final por nave ---"]
    for s in naves:
        ruta = (carpeta / f"estado_{s}.txt").as_posix()
        b += [f"Create ReportFile EF_{s};", f"GMAT EF_{s}.Filename = '{ruta}';", f"GMAT EF_{s}.Precision = 16;",
              f"GMAT EF_{s}.Add = {{{s}.ElapsedSecs, {s}.EarthMJ2000Eq.X, {s}.EarthMJ2000Eq.Y, {s}.EarthMJ2000Eq.Z, "
              f"{s}.EarthMJ2000Eq.VX, {s}.EarthMJ2000Eq.VY, {s}.EarthMJ2000Eq.VZ}};"]
    b.append("")
    return t[:m.start()] + "\n".join(b) + "\n" + t[m.start():]


def preparar(texto: str, v: dict, carpeta: Path) -> str:
    """Aplica la variante {tipo, acc} a TODOS los propagadores del script."""
    t, _ = motor.a_ascii(texto.replace("\r\n", "\n"))
    t, _ = motor.desactivar_groundtrack(t)
    for p in propagadores(t):
        orig = tipo_de(t, p)
        if v.get("tipo"):
            t = _fijar(t, p, "Type", v["tipo"])
        tipo = v.get("tipo") or orig
        if v.get("acc"):
            t = _fijar(t, p, "Accuracy", f"{v['acc']:.6g}")
        if tipo == "GBSPropio":
            t = _fijar(t, p, "PythonModule", f"'{motor.MODULO_STATS}'")
        elif orig == "GBSPropio":
            for c in SOLO_GBS:
                t = _quitar(t, p, c)
    return _con_informes(t, motor.naves_del_script(t), carpeta)


def _startup_unico(destino: Path) -> Path:
    """Como lanzar_gmat.startup_con_plugin pero con nombre único (varios GmatConsole a la vez)."""
    lg = motor.lg
    plugin = lg.GMAT_ROOT / "plugins" / "libGBSPropio"
    if not plugin.with_suffix(".dll").exists():
        raise RuntimeError(f"No encuentro {plugin}.dll: compila el plugin primero")
    pyver = f"py{lg.sys.version_info.major}{lg.sys.version_info.minor}"
    lineas = []
    for l in (lg.GMAT_ROOT / "bin" / "gmat_startup_file.txt").read_text(errors="ignore").splitlines():
        m = re.match(r"^\s*PLUGIN\s*=\s*\S*_(py\d+)\s*$", l)
        lineas.append("# " + l if m and m.group(1) != pyver else l)
    lineas += [f"PLUGIN                  = {plugin}", f"PYTHON_MODULE_PATH      = {motor.PEI2}"]
    destino.write_text("\n".join(lineas) + "\n")
    return destino


# --------------------------------------------------------------------------
# 3) Ejecutar una variante
# --------------------------------------------------------------------------
_gate, _ultimo = threading.Lock(), [0.0]


def _estado_final(carpeta: Path, nave: str):
    f = carpeta / f"estado_{nave}.txt"
    if not f.exists():
        return None
    filas = [l.split() for l in f.read_text().splitlines()[1:] if l.strip()]
    try:
        return [float(x) for x in filas[-1]] if filas else None
    except ValueError:
        return None


def _ejecutar_variante(texto: str, v: dict, base: Path, naves: list[str], gap: float, timeout: float) -> dict:
    d = base / v["id"]
    d.mkdir(parents=True, exist_ok=True)
    try:
        script = d / "caso.script"
        script.write_text(motor.a_ascii(preparar(texto, v, d))[0], encoding="ascii")
        cmd = [str(motor.consola()), "-s", str(_startup_unico(d / "startup.txt")), "--verbose", "off", "--run", str(script)]
    except Exception as e:                          # noqa: BLE001
        return dict(v, ok=False, error=str(e), segundos=0.0)
    env = motor.lg.entorno()
    stats = d / "estadisticas.json"
    env["GBS_STATS_FILE"] = str(stats)
    with _gate:                                     # GMAT usa ficheros temporales: separar los arranques
        espera = _ultimo[0] + gap - time.monotonic()
        if espera > 0:
            time.sleep(espera)
        _ultimo[0] = time.monotonic()
    t0 = time.perf_counter()
    try:
        p = subprocess.run(cmd, cwd=motor.BIN, env=env, capture_output=True, text=True, errors="replace",
                           timeout=timeout, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        return dict(v, ok=False, error=f"superó {int(timeout)} s", segundos=time.perf_counter() - t0)
    seg = time.perf_counter() - t0
    salida = (p.stdout or "") + (p.stderr or "")
    errores = [l.strip() for l in salida.splitlines() if motor.ERROR_PAT.search(l) and not motor.BENIGNO.search(l)]
    if p.returncode != 0 or any("**** ERROR" in e for e in errores):
        return dict(v, ok=False, error="; ".join(errores)[:300] or f"código {p.returncode}", segundos=seg)
    r = dict(v, ok=True, segundos=seg, estado={s: _estado_final(d, s) for s in naves})
    if stats.exists():
        try:
            g = json.loads(stats.read_text())
            r["gbs"] = resumen(g, seg)
        except ValueError:
            pass
    return r


# --------------------------------------------------------------------------
# 4) Campaña
# --------------------------------------------------------------------------
JOBS: dict[str, dict] = {}
_lock = threading.Lock()


def _limpiar_opciones(op: dict) -> dict:
    tols = []
    for t in op.get("tolerancias") or []:
        try:
            t = float(t)
        except (TypeError, ValueError):
            continue
        if 1e-15 <= t <= 1e-3 and t not in tols:
            tols.append(t)
    nat = [n for n in (op.get("nativos") or []) if n in NATIVOS_OK]
    nproc = os.cpu_count() or 1
    sim = max(1, min(int(op.get("simultaneos") or 2), nproc, 16))
    return {"tolerancias": tols, "nativos": nat, "base": bool(op.get("base", True)),
            "referencia": bool(op.get("referencia", True)),
            "repeticiones": max(1, min(int(op.get("repeticiones") or 1), 10)),
            "simultaneos": sim, "escalado": bool(op.get("escalado", False))}


def _variantes(op: dict) -> list[dict]:
    base = []
    if op["referencia"]:
        base.append(dict(id="ref", nombre=f"Referencia PD78 {REF_TOL:g}", tipo="PrinceDormand78", acc=REF_TOL, ref=True))
    if op["base"]:
        base.append(dict(id="base", nombre="Script tal cual", tipo=None, acc=None))
    for t in op["tolerancias"]:
        base.append(dict(id="gbs_" + f"{t:.0e}".replace("e-0", "e-"), nombre="GBSPropio " + f"{t:.0e}".replace("e-0", "e-"), tipo="GBSPropio", acc=t))
    for n in op["nativos"]:
        base.append(dict(id=n, nombre=n, tipo=n, acc=None))
    out = []
    for b in base:
        for r in range(1 if b.get("ref") else op["repeticiones"]):
            out.append(dict(b, grupo=b["id"], rep=r, id=f"{b['id']}_{r}"))
    return out


def _tabla(resultados: list[dict], nave0: str | None) -> list[dict]:
    ref = next((r for r in resultados if r.get("ref") and r["ok"]), None)
    grupos: dict[str, list[dict]] = {}
    for r in resultados:
        grupos.setdefault(r["grupo"], []).append(r)
    filas = []
    for g, rs in grupos.items():
        ok = [r for r in rs if r["ok"]]
        f = {"grupo": g, "nombre": rs[0]["nombre"], "tipo": rs[0].get("tipo"), "ref": bool(rs[0].get("ref")),
             "ok": bool(ok), "corridas": len(ok), "de": len(rs)}
        if not ok:
            f["error"] = rs[0].get("error", "")
            filas.append(f)
            continue
        seg = [r["segundos"] for r in ok]
        f["segundos"] = round(sum(seg) / len(seg), 2)
        f["segundos_min"], f["segundos_max"] = round(min(seg), 2), round(max(seg), 2)
        g0 = ok[0].get("gbs")
        if g0:
            f["gbs"] = g0
        if ref and nave0 and not f["ref"] and ok[0]["estado"].get(nave0) and ref["estado"].get(nave0):
            a, b = ok[0]["estado"][nave0][1:7], ref["estado"][nave0][1:7]
            d = [x - y for x, y in zip(a, b)]
            f["dpos_km"] = _num(math.sqrt(sum(x * x for x in d[:3])))
            f["dvel_kms"] = _num(math.sqrt(sum(x * x for x in d[3:])))
        filas.append(f)
    return filas


def _etapas(op: dict) -> list[int]:
    s = op["simultaneos"]
    if not op["escalado"]:
        return [s]
    w = [1]
    while w[-1] * 2 < s:
        w.append(w[-1] * 2)
    return sorted(set(w + [s]))


def _correr(job: dict, texto: str, op: dict):
    try:
        variantes = _variantes(op)
        naves = motor.naves_del_script(texto)
        nave0 = naves[0] if naves else None
        etapas = _etapas(op)
        job.update(total=len(variantes) * len(etapas), hechos=0, etapas=[], fase="")
        base = TRABAJO / job["id"]
        base.mkdir(parents=True, exist_ok=True)
        ultimo = []
        for w in etapas:
            job["fase"] = f"{w} GmatConsole simultáneo{'s' if w > 1 else ''}"
            carpeta = base / f"w{w}"

            def una(v):
                if job["cancelar"]:
                    return dict(v, ok=False, error="cancelado", segundos=0.0)
                r = _ejecutar_variante(texto, v, carpeta, naves, 0.7, 1800.0)
                with _lock:
                    job["hechos"] += 1
                return r
            t0 = time.perf_counter()
            with ThreadPoolExecutor(max_workers=w) as ex:
                res = list(ex.map(una, variantes))
            seg = time.perf_counter() - t0
            ultimo = res
            with _lock:
                job["etapas"].append({"simultaneos": w, "segundos": round(seg, 2),
                                      "correctas": sum(r["ok"] for r in res), "de": len(res)})
            if job["cancelar"]:
                break
        t1 = job["etapas"][0]["segundos"] if job["etapas"] else None
        for e in job["etapas"]:
            e["speedup"] = round(t1 / e["segundos"], 2) if t1 and e["segundos"] else None
            e["eficiencia"] = round(100 * e["speedup"] / e["simultaneos"]) if e["speedup"] else None
        with _lock:
            job["filas"] = _tabla(ultimo, nave0)
            job["nave"] = nave0
            job["estado"] = "cancelado" if job["cancelar"] else "terminado"
    except Exception as e:                           # noqa: BLE001
        with _lock:
            job["estado"] = "error"
            job["error"] = f"{type(e).__name__}: {e}"


def iniciar(texto: str, opciones: dict) -> dict:
    if not motor.consola().exists():
        raise RuntimeError(f"No encuentro GmatConsole en {motor.BIN}. Revisa GMAT_ROOT.")
    texto, _ = motor.a_ascii(texto.replace("\r\n", "\n"))
    if not motor.BEGIN.search(texto):
        raise ValueError("El script no tiene BeginMissionSequence.")
    with _lock:
        if any(j["estado"] == "corriendo" for j in JOBS.values()):
            raise RuntimeError("Ya hay una campaña en marcha: espera a que termine o cancélala.")
    op = _limpiar_opciones(opciones or {})
    if not (op["base"] or op["tolerancias"] or op["nativos"]):
        raise ValueError("Elige al menos una variante.")
    job = {"id": uuid.uuid4().hex[:10], "estado": "corriendo", "cancelar": False, "opciones": op,
           "total": 0, "hechos": 0, "etapas": [], "fase": "preparando", "t0": time.time()}
    with _lock:
        JOBS[job["id"]] = job
    threading.Thread(target=_correr, args=(job, texto, op), daemon=True).start()
    return {"id": job["id"], "opciones": op, "variantes": len(_variantes(op))}


def estado(id_: str) -> dict:
    with _lock:
        j = JOBS.get(id_)
        if not j:
            raise KeyError("campaña desconocida")
        d = {k: v for k, v in j.items() if k != "cancelar"}
        d["transcurrido_s"] = round(time.time() - j["t0"], 1)
        return json.loads(json.dumps(d, default=str))


def cancelar(id_: str) -> dict:
    with _lock:
        j = JOBS.get(id_)
        if j:
            j["cancelar"] = True
    return {"ok": bool(j)}
