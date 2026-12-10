"""Paralelización del GBS: muchas propagaciones independientes en varios procesos.

El GBS de un solo paso es secuencial (cada fila de la tabla es corta y GMAT no es
thread-safe), pero una campaña -Monte Carlo de condiciones iniciales, barrido de
tolerancias, etc.- son casos independientes: se reparten entre procesos.

Mide para 1, 2, 4... procesos: tiempo, speedup, eficiencia y fracción serie
(Amdahl), y COMPRUEBA que el resultado paralelo es idéntico al serie.

Uso:  py paralelo_python.py                 (24 casos, procesos 1,2,4.. hasta tus núcleos)
      py paralelo_python.py --casos 64 --workers 1 2 4 8
"""
import os
os.environ.setdefault("OMP_NUM_THREADS", "1")       # que numpy no use hilos propios:
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")  # los procesos ya ocupan los núcleos
os.environ.setdefault("MKL_NUM_THREADS", "1")

import argparse
import time
from concurrent.futures import ProcessPoolExecutor

import _ruta
from _ruta import RESULTADOS
import numpy as np
import numerics.gbs as gbs
from modelos import DosCuerpos, ORBITAS


def generar_casos(n, semilla=1234):
    """n estados iniciales: la órbita de la misión con la velocidad perturbada ±1 %."""
    rng = np.random.default_rng(semilla)
    base = ORBITAS["mision"]
    return [base * np.concatenate((np.ones(3), 1 + 0.01 * rng.uniform(-1, 1, 3))) for _ in range(n)]


def propagar_caso(args):
    """Un caso: 1 día con GBS. Devuelve (estado final, evaluaciones de F, pasos)."""
    U0, rtol, dias = args
    F = DosCuerpos()
    g = gbs.GBS(rtol=rtol, atol=1e-15, k_max=8, H_inicial=60.0, H_max=2700.0)
    U1 = g.avanzar(U0, 0.0, 86400.0 * dias, F)
    return U1, F.nfev, g.stats.pasos_aceptados


def _nada(_):
    return 0


def correr(casos, w, rtol, dias):
    tareas = [(U, rtol, dias) for U in casos]
    if w == 1:
        t0 = time.perf_counter()
        res = [propagar_caso(t) for t in tareas]
        return res, time.perf_counter() - t0
    with ProcessPoolExecutor(max_workers=w) as pool:
        list(pool.map(_nada, range(w * 2)))                 # arranca los procesos (no se cuenta)
        t0 = time.perf_counter()
        res = list(pool.map(propagar_caso, tareas, chunksize=1))
        return res, time.perf_counter() - t0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--casos", type=int, default=24)
    ap.add_argument("--rtol", type=float, default=1e-12)
    ap.add_argument("--dias", type=float, default=3.0, help="duración de cada caso (más días = más trabajo por caso)")
    ap.add_argument("--workers", type=int, nargs="*")
    a = ap.parse_args()
    nc = os.cpu_count() or 1
    ws = a.workers or sorted({1, 2, 4, nc} & set(range(1, nc + 1)) | {1})
    casos = generar_casos(a.casos)
    print(f"{a.casos} casos independientes, {a.dias:g} días cada uno, rtol={a.rtol:g}; núcleos lógicos: {nc}\n")

    ref, t1 = correr(casos, 1, a.rtol, a.dias)
    nfev = sum(r[1] for r in ref)
    filas = [(1, t1, 1.0, 1.0, "—", True)]
    for w in ws:
        if w == 1:
            continue
        res, t = correr(casos, w, a.rtol, a.dias)
        igual = all(np.array_equal(r[0], q[0]) and r[1] == q[1] for r, q in zip(res, ref))
        S = t1 / t
        f_serie = ((1 / S) - (1 / w)) / (1 - 1 / w)
        filas.append((w, t, S, S / w, f"{max(f_serie, 0):.3f}", igual))

    md = [f"# Paralelización por casos (GBS en Python)", "",
          f"{a.casos} propagaciones de {a.dias:g} días, rtol={a.rtol:g}; {nfev} evaluaciones de F en total.", "",
          "| procesos | tiempo (s) | speedup | eficiencia | fracción serie (Amdahl) | resultado idéntico al serie |", "|---|---|---|---|---|---|"]
    for w, t, S, E, fs, ok in filas:
        md.append(f"| {w} | {t:.2f} | {S:.2f} | {E*100:.0f} % | {fs} | {'sí' if ok else 'NO'} |")
    texto = "\n".join(md)
    (RESULTADOS / "paralelo_python.md").write_text(texto, encoding="utf-8")
    print(texto)
    if not all(f[5] for f in filas):
        raise SystemExit("ERROR: el resultado paralelo difiere del serie")


if __name__ == "__main__":
    main()
