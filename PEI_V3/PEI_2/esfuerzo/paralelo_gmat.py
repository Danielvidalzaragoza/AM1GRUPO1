"""Campaña de GMAT en paralelo + esfuerzo computacional medido DENTRO de GMAT.

Lanza varias copias de GmatConsole a la vez (procesos independientes; cada una con su
archivo de arranque, su informe y su fichero de estadísticas únicos) con variantes de
mision_informe.script, y mide:

  * evaluaciones de F, pasos aceptados/rechazados (las cuenta el plugin vía
    mcp_gmat/gbs_estadisticas.py), tiempo de cada caso
  * error final frente a la solución analítica de Kepler
  * speedup y eficiencia al subir el número de GmatConsole simultáneos
  * (--propagadores) GBSPropio frente a los integradores nativos de GMAT

COMPROBACIÓN CRUZADA: para cada caso GBS calcula también cuántas evaluaciones daría el
mismo GBS en Python puro (sin GMAT). Si el plugin es fiel, deben coincidir (o casi).

Uso (GMAT real):   py paralelo_gmat.py
                   py paralelo_gmat.py --workers-lista 1 2 4 --reps 2
                   py paralelo_gmat.py --propagadores
Sin GMAT (prueba): py paralelo_gmat.py --simulado
"""
import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import _ruta
from _ruta import AQUI, GMAT_ROOT, PEI2, RESULTADOS
import numpy as np
import numerics.gbs as gbs
from modelos import DosCuerpos, ORBITAS, kepler_analitico

PLANTILLA = PEI2 / "mcp_gmat" / "mision_informe.script"
MODULO_STATS = "mcp_gmat.gbs_estadisticas"
T_FIN = 86400.0
NATIVOS = ["RungeKutta89", "PrinceDormand78", "BulirschStoer"]


# ---------------------------------------------------------------- casos
def definir_casos(args):
    casos = []
    if args.propagadores:
        casos.append(dict(nombre="GBSPropio 1e-12", tipo="GBSPropio", acc=1e-12))
        for n in NATIVOS:
            casos.append(dict(nombre=f"{n} 1e-12", tipo=n, acc=1e-12))
    else:
        for acc in (1e-6, 1e-8, 1e-10, 1e-12):
            casos.append(dict(nombre=f"GBSPropio {acc:g}", tipo="GBSPropio", acc=acc))
    return [dict(c, id=f"c{i:02d}_{k}") for k in range(args.reps) for i, c in enumerate(casos)]


def sustituir(txt, campo, valor):
    pat = re.compile(r"^(\s*(?:GMAT\s+)?" + re.escape(campo) + r"\s*=\s*)[^;]*;", re.M)
    if not pat.search(txt):
        raise ValueError(f"la plantilla no tiene la línea '{campo}'")
    return pat.sub(lambda m: f"{m.group(1)}{valor};", txt, count=1)


def quitar(txt, campo):
    return re.sub(r"^\s*(?:GMAT\s+)?" + re.escape(campo) + r"\s*=[^;]*;\s*\n", "", txt, flags=re.M)


def preparar_script(plantilla: str, caso: dict, informe: Path) -> str:
    t = sustituir(plantilla, "Prop.Type", caso["tipo"])
    t = sustituir(t, "Prop.Accuracy", f"{caso['acc']:.6g}")
    t = sustituir(t, "R.Filename", "'" + str(informe).replace("\\", "/") + "'")
    if caso["tipo"] == "GBSPropio":
        t = sustituir(t, "Prop.PythonModule", f"'{MODULO_STATS}'")
    else:                                    # campos que solo entiende el plugin
        for c in ("Prop.AbsoluteTolerance", "Prop.MaxDepth", "Prop.PythonModule"):
            t = quitar(t, c)
    return t


# ---------------------------------------------------------------- ejecución
def startup_unico(destino: Path) -> Path:
    """Copia del startup file de GMAT con el plugin (igual que lanzar_gmat.py) pero con
    nombre único: varios GmatConsole a la vez no pueden compartir el mismo archivo."""
    plugin = GMAT_ROOT / "plugins" / "libGBSPropio"
    if not plugin.with_suffix(".dll").exists():
        raise SystemExit(f"No encuentro {plugin}.dll: compila el plugin primero")
    pyver = f"py{sys.version_info.major}{sys.version_info.minor}"
    lineas = []
    for l in (GMAT_ROOT / "bin" / "gmat_startup_file.txt").read_text(errors="ignore").splitlines():
        m = re.match(r"^\s*PLUGIN\s*=\s*\S*_(py\d+)\s*$", l)
        lineas.append("# " + l if m and m.group(1) != pyver else l)
    lineas += [f"PLUGIN                  = {plugin}", f"PYTHON_MODULE_PATH      = {PEI2}"]
    destino.write_text("\n".join(lineas) + "\n")
    return destino


def entorno_gmat():
    sys.path.insert(0, str(PEI2))
    os.environ["GMAT_ROOT"] = str(GMAT_ROOT)
    import lanzar_gmat as lg
    return lg.entorno()


_gate, _ultimo = threading.Lock(), [0.0]


def ejecutar(caso, plantilla, carpeta, simulado, gap, timeout):
    d = carpeta / caso["id"]
    d.mkdir(parents=True, exist_ok=True)
    informe, stats = d / "informe.txt", d / "estadisticas.json"
    script = d / "caso.script"
    script.write_text(preparar_script(plantilla, caso, informe), encoding="utf-8")
    env = dict(os.environ)
    if simulado:
        cmd = [sys.executable, str(AQUI / "gmat_simulado.py"), "--verbose", "off", "--run", str(script)]
        cwd = AQUI
        env["PEI2_PATH"] = str(PEI2)
        env["PYTHONPATH"] = os.pathsep.join([str(PEI2), env.get("PYTHONPATH", "")])
    else:
        exe = GMAT_ROOT / "bin" / ("GmatConsole.exe" if os.name == "nt" else "GmatConsole")
        if not exe.exists():
            return dict(caso, ok=False, error=f"no encuentro {exe}", elapsed=0.0)
        cmd = [str(exe), "-s", str(startup_unico(d / "startup.txt")), "--verbose", "off", "--run", str(script)]
        cwd = exe.parent
        env = dict(entorno_gmat())
    env["GBS_STATS_FILE"] = str(stats)
    with _gate:                                   # separa los arranques (GMAT usa ficheros temporales)
        espera = _ultimo[0] + gap - time.monotonic()
        if espera > 0:
            time.sleep(espera)
        _ultimo[0] = time.monotonic()
    t0 = time.perf_counter()
    try:
        p = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, errors="replace", timeout=timeout)
    except subprocess.TimeoutExpired:
        return dict(caso, ok=False, error=f"timeout {timeout}s", elapsed=time.perf_counter() - t0)
    el = time.perf_counter() - t0
    out = (p.stdout or "") + (p.stderr or "")
    r = dict(caso, ok=p.returncode == 0 and informe.exists(), elapsed=el, salida=out[-600:])
    if not r["ok"]:
        r["error"] = "; ".join(l.strip() for l in out.splitlines() if re.search(r"error|exception|failed", l, re.I))[:400] or f"código {p.returncode}"
        return r
    filas = [l.split() for l in informe.read_text().splitlines()[1:] if l.strip()]
    ult = np.array(filas[-1], float)
    r["filas"] = len(filas)
    r["t_final"] = ult[0]
    U0 = ORBITAS["mision"]
    ex = kepler_analitico(U0, ult[0])
    r["err_pos_km"] = float(np.linalg.norm(ult[1:4] - ex[:3]))
    r["err_vel_kms"] = float(np.linalg.norm(ult[4:7] - ex[3:]))
    if stats.exists() and caso["tipo"] == "GBSPropio":
        s = json.loads(stats.read_text())
        r.update(nfev=s["n_feval"], aceptados=s["aceptados"], rechazados=s["rechazados"])
    return r


def nfev_esperado(acc, kmax=8):
    """Evaluaciones que daría el mismo GBS en Python puro (sin GMAT)."""
    F = DosCuerpos()
    g = gbs.GBS(rtol=acc, atol=1e-15, k_max=kmax, H_inicial=60.0, H_max=2700.0)
    g.avanzar(ORBITAS["mision"], 0.0, T_FIN, F)
    return F.nfev, g.stats.pasos_aceptados


def campana(casos, w, plantilla, carpeta, simulado, gap, timeout):
    t0 = time.perf_counter()
    with ThreadPoolExecutor(max_workers=w) as ex:
        res = list(ex.map(lambda c: ejecutar(c, plantilla, carpeta / f"w{w}", simulado, gap, timeout), casos))
    return res, time.perf_counter() - t0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers-lista", type=int, nargs="*")
    ap.add_argument("--reps", type=int, default=2, help="repeticiones de cada variante (más trabajo para repartir)")
    ap.add_argument("--propagadores", action="store_true", help="comparar GBSPropio con los integradores nativos")
    ap.add_argument("--simulado", action="store_true", help="sin GMAT: usa gmat_simulado.py (solo para probar la campaña)")
    ap.add_argument("--gap", type=float, default=0.7, help="segundos entre arranques de GMAT")
    ap.add_argument("--timeout", type=float, default=900.0)
    a = ap.parse_args()
    nc = os.cpu_count() or 1
    ws = a.workers_lista or sorted({1, min(2, nc), min(4, nc)})
    plantilla = PLANTILLA.read_text(encoding="utf-8")
    casos = definir_casos(a)
    carpeta = Path(tempfile.mkdtemp(prefix="pei2_par_")) if a.simulado else RESULTADOS / "gmat_trabajo"
    carpeta.mkdir(parents=True, exist_ok=True)
    modo = "SIMULADO (sin GMAT)" if a.simulado else f"GMAT real ({GMAT_ROOT})"
    print(f"{modo}: {len(casos)} casos, procesos simultáneos {ws}\n")

    if not a.simulado:                            # calentamiento: la primera ejecución de GMAT es más lenta
        print("  calentamiento (no se cuenta)...")
        ejecutar(dict(casos[0], id="calentamiento"), plantilla, carpeta, False, 0.0, a.timeout)

    resultados, tiempos = {}, {}
    for w in ws:
        res, t = campana(casos, w, plantilla, carpeta, a.simulado, a.gap, a.timeout)
        resultados[w], tiempos[w] = res, t
        print(f"  {w} simultáneos: {t:.1f} s  ({sum(r['ok'] for r in res)}/{len(res)} correctos)")

    base = resultados[ws[0]]
    esperados = {}
    md = [f"# Campaña de GMAT — {modo}", "",
          f"{len(casos)} casos; misión: dos cuerpos, 1 día, órbita de mision.script.", "",
          "## Esfuerzo por caso (ejecución con 1 proceso)", "",
          "| caso | ok | tiempo (s) | filas informe | evaluaciones F | aceptados | rechazados | F esperadas (Python puro) | error pos (km) |",
          "|---|---|---|---|---|---|---|---|---|"]
    vistos = set()
    for r in base:
        if r["nombre"] in vistos:
            continue
        vistos.add(r["nombre"])
        if not r["ok"]:
            md.append(f"| {r['nombre']} | NO | {r['elapsed']:.1f} | | | | | | {r.get('error','')} |")
            continue
        esp = ""
        if r["tipo"] == "GBSPropio":
            esperados[r["acc"]] = esperados.get(r["acc"]) or nfev_esperado(r["acc"])
            esp = f"{esperados[r['acc']][0]} ({esperados[r['acc']][1]} pasos)"
        md.append(f"| {r['nombre']} | sí | {r['elapsed']:.1f} | {r['filas']} | {r.get('nfev','—')} | {r.get('aceptados','—')} | "
                  f"{r.get('rechazados','—')} | {esp} | {r['err_pos_km']:.3g} |")
    md += ["", "## Escalado con el número de GmatConsole simultáneos", "",
           "| simultáneos | tiempo total (s) | speedup | eficiencia | casos correctos |", "|---|---|---|---|---|"]
    t1 = tiempos[ws[0]]
    for w in ws:
        S = t1 / tiempos[w] * (ws[0] / 1)
        md.append(f"| {w} | {tiempos[w]:.1f} | {S:.2f} | {S / w * 100:.0f} % | {sum(r['ok'] for r in resultados[w])}/{len(casos)} |")
    md += ["", "Nota: el arranque de cada GmatConsole se separa " + f"{a.gap:g} s (GMAT usa ficheros temporales), así que ninguna campaña "
           f"de {len(casos)} casos puede durar menos de {(len(casos)-1)*a.gap:.1f} s: eso limita el speedup con casos cortos "
           "(usa --reps mayor o --gap menor para medir el escalado con más margen).",
           "Si el plugin es fiel, 'evaluaciones F' y 'F esperadas' coinciden (puede variar algún paso por el redondeo de la mitad final)."]
    texto = "\n".join(md)
    destino = RESULTADOS / ("gmat_campana_simulada.md" if a.simulado else "gmat_campana.md")
    destino.write_text(texto, encoding="utf-8")
    print("\n" + texto)
    if any(not r["ok"] for res in resultados.values() for r in res):
        raise SystemExit("Hubo casos con error (ver tabla).")


if __name__ == "__main__":
    main()
