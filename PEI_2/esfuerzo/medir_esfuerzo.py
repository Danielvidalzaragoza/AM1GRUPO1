"""Esfuerzo computacional del GBS propio (requisito R3), SIN necesitar GMAT.

Propaga 1 día con el mismo modelo que mision.script (dos cuerpos) y mide, para
varias tolerancias, secuencias de subpasos y profundidades:

  * evaluaciones de F, pasos aceptados/rechazados, columnas medias usadas
  * tiempo de reloj y tiempo por evaluación de F
  * error REAL de posición/velocidad frente a la solución analítica de Kepler
  * deriva de energía
  * "trabajo / camino crítico" de cada macro-paso: cuánto se podría acelerar
    un paso si cada fila de la tabla de extrapolación fuese a otro procesador
  * comparación con DOP853 (scipy, opcional) y con RK4 de paso fijo

Uso:   py medir_esfuerzo.py            (rápido, ~1 min)
       py medir_esfuerzo.py --completo (más tolerancias y órbitas)
Salida: resultados/esfuerzo.csv, resultados/esfuerzo_resumen.md y, si hay
matplotlib, resultados/esfuerzo_error_vs_coste.png
"""
import argparse
import csv
import time

import _ruta
from _ruta import RESULTADOS
import numpy as np
import numerics.gbs as gbs
from modelos import DosCuerpos, ORBITAS, kepler_analitico, energia

T_DIA = 86400.0


def instrumentar():
    """Envuelve macro_paso_GBS para registrar (n_feval, filas, subpasos) de CADA intento."""
    orig = gbs.macro_paso_GBS
    reg = []

    def envol(U0, t0, H, F, n, atol, rtol, *a, **kw):
        r = orig(U0, t0, H, F, n, atol, rtol, *a, **kw)
        filas = r[2] + 1
        reg.append((r[3], filas, 1 + int(max(n[:filas]))))   # (trabajo, filas, camino crítico)
        return r
    gbs.macro_paso_GBS = envol
    return reg, lambda: setattr(gbs, "macro_paso_GBS", orig)


def tiempo_por_F(n=20000):
    F = DosCuerpos()
    U = ORBITAS["mision"].copy()
    t0 = time.perf_counter()
    for _ in range(n):
        F(U, 0.0)
    return (time.perf_counter() - t0) / n


def errores(U0, U1):
    ex = kepler_analitico(U0, T_DIA)
    return (float(np.linalg.norm(U1[:3] - ex[:3])), float(np.linalg.norm(U1[3:] - ex[3:])),
            abs(energia(U1) - energia(U0)) / abs(energia(U0)))


def correr_gbs(nom, U0, rtol, kmax, seq, atol=1e-15):
    F = DosCuerpos()
    reg, restaurar = instrumentar()
    try:
        g = gbs.GBS(rtol=rtol, atol=atol, k_max=kmax, tipo_secuencia=seq,
                    H_inicial=60.0, H_max=2700.0)
        t0 = time.perf_counter()
        U1 = g.avanzar(U0, 0.0, T_DIA, F)
        wall = time.perf_counter() - t0
    finally:
        restaurar()
    assert F.nfev == g.stats.n_feval == sum(r[0] for r in reg), "los contadores no cuadran"
    W = np.array([r[0] for r in reg], float)
    S = np.array([r[2] for r in reg], float)
    ep, ev, de = errores(U0, U1)
    s = g.stats.como_dict()
    return {"metodo": f"GBS-{seq}", "orbita": nom, "rtol": rtol, "kmax": kmax,
            "nfev": F.nfev, "aceptados": s["pasos_aceptados"], "rechazados": s["pasos_rechazados"],
            "k_medio": round(s["k_medio"], 2), "feval_por_paso": round(F.nfev / (s["pasos_aceptados"] + s["pasos_rechazados"]), 1),
            "tiempo_s": round(wall, 3), "err_pos_km": ep, "err_vel_kms": ev, "deriva_energia": de,
            "speedup_filas_inf": round(float(W.sum() / S.sum()), 2),
            "speedup_filas_4": round(float(W.sum() / np.maximum(W / 4, S).sum()), 2)}


def correr_dop853(nom, U0, rtol, atol=1e-15):
    from scipy.integrate import solve_ivp
    F = DosCuerpos()
    t0 = time.perf_counter()
    s = solve_ivp(lambda t, u: F(u, t), (0, T_DIA), U0, method="DOP853", rtol=rtol, atol=atol, max_step=2700.0)
    wall = time.perf_counter() - t0
    ep, ev, de = errores(U0, s.y[:, -1])
    return {"metodo": "DOP853", "orbita": nom, "rtol": rtol, "kmax": "", "nfev": F.nfev,
            "aceptados": len(s.t) - 1, "rechazados": "", "k_medio": "", "feval_por_paso": round(F.nfev / (len(s.t) - 1), 1),
            "tiempo_s": round(wall, 3), "err_pos_km": ep, "err_vel_kms": ev, "deriva_energia": de,
            "speedup_filas_inf": "", "speedup_filas_4": ""}


def correr_rk4(nom, U0, h):
    F = DosCuerpos()
    n = int(round(T_DIA / h))
    h = T_DIA / n
    U = U0.copy()
    t0 = time.perf_counter()
    for i in range(n):
        t = i * h
        k1 = F(U, t); k2 = F(U + 0.5 * h * k1, t + 0.5 * h)
        k3 = F(U + 0.5 * h * k2, t + 0.5 * h); k4 = F(U + h * k3, t + h)
        U = U + h / 6 * (k1 + 2 * k2 + 2 * k3 + k4)
    wall = time.perf_counter() - t0
    ep, ev, de = errores(U0, U)
    return {"metodo": "RK4-fijo", "orbita": nom, "rtol": f"h={h:.3g}s", "kmax": "", "nfev": F.nfev,
            "aceptados": n, "rechazados": 0, "k_medio": "", "feval_por_paso": 4.0,
            "tiempo_s": round(wall, 3), "err_pos_km": ep, "err_vel_kms": ev, "deriva_energia": de,
            "speedup_filas_inf": "", "speedup_filas_4": ""}


def fmt(x):
    return f"{x:.3g}" if isinstance(x, float) else str(x)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--completo", action="store_true")
    a = ap.parse_args()
    rtols = [1e-6, 1e-8, 1e-10, 1e-12] if not a.completo else [1e-4, 1e-6, 1e-8, 1e-10, 1e-12, 1e-13]
    orbitas = ["mision"] if not a.completo else ["mision", "excentrica"]
    kmaxs = [8] if not a.completo else [6, 8, 10]
    secs = ["deuflhard", "romberg", "bulirsch"] if a.completo else ["deuflhard"]
    try:
        import scipy  # noqa: F401
        hay_scipy = True
    except ImportError:
        hay_scipy = False
        print("(scipy no instalado: se omite la comparación con DOP853; py -m pip install scipy)")

    tF = tiempo_por_F()
    print(f"Coste de una evaluación de F (Python/numpy): {tF*1e6:.1f} µs\n")
    filas = []
    for nom in orbitas:
        U0 = ORBITAS[nom]
        for rtol in rtols:
            for seq in secs:
                for kmax in kmaxs:
                    filas.append(correr_gbs(nom, U0, rtol, kmax, seq))
            if hay_scipy:
                filas.append(correr_dop853(nom, U0, rtol))
        for h in ([20.0, 5.0, 2.0, 1.0] if a.completo else [10.0, 2.0, 1.0]):
            filas.append(correr_rk4(nom, U0, h))

    cab = ["metodo", "orbita", "rtol", "kmax", "nfev", "aceptados", "rechazados", "k_medio", "feval_por_paso",
           "tiempo_s", "err_pos_km", "err_vel_kms", "deriva_energia", "speedup_filas_inf", "speedup_filas_4"]
    with open(RESULTADOS / "esfuerzo.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cab, delimiter=";")
        w.writeheader()
        w.writerows(filas)

    md = ["# Esfuerzo computacional (1 día, dos cuerpos)", "",
          f"Coste de una evaluación de F en Python: {tF*1e6:.1f} µs. Error medido contra la solución analítica de Kepler.", "",
          "| método | órbita | tol / paso | k_max | evaluaciones F | aceptados | rechazados | k medio | tiempo (s) | error pos (km) | deriva energía | speedup filas ∞ / 4 |",
          "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in filas:
        sp = f"{r['speedup_filas_inf']} / {r['speedup_filas_4']}" if r["speedup_filas_inf"] != "" else ""
        md.append("| " + " | ".join([r["metodo"], r["orbita"], fmt(r["rtol"]), str(r["kmax"]), str(r["nfev"]),
                  str(r["aceptados"]), str(r["rechazados"]), str(r["k_medio"]), str(r["tiempo_s"]),
                  fmt(r["err_pos_km"]), fmt(r["deriva_energia"]), sp]) + " |")
    md += ["", "**speedup filas**: cociente trabajo/camino crítico de cada macro-paso GBS (cota teórica "
           "si cada fila de la tabla fuese a un procesador distinto, ∞ o 4 procesadores, sin sobrecostes)."]
    (RESULTADOS / "esfuerzo_resumen.md").write_text("\n".join(md), encoding="utf-8")
    print("\n".join(md))

    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        fig, ax = plt.subplots(figsize=(7.5, 5))
        for met in dict.fromkeys(r["metodo"] for r in filas):
            for nom in orbitas:
                pts = sorted((r["nfev"], max(r["err_pos_km"], 1e-12)) for r in filas
                             if r["metodo"] == met and r["orbita"] == nom and (r["kmax"] in ("", 8) or met != "GBS-deuflhard" or True)
                             and (met != "GBS-deuflhard" or r["kmax"] == 8))
                if pts:
                    ax.loglog(*zip(*pts), "o-", label=f"{met} ({nom})")
        ax.set_xlabel("evaluaciones de F"); ax.set_ylabel("error de posición tras 1 día (km)")
        ax.grid(True, which="both", alpha=0.3); ax.legend(fontsize=8)
        ax.set_title("Eficiencia: error alcanzado frente a coste")
        fig.tight_layout(); fig.savefig(RESULTADOS / "esfuerzo_error_vs_coste.png", dpi=130)
        print("\nGráfica: resultados/esfuerzo_error_vs_coste.png")
    except ImportError:
        print("\n(matplotlib no instalado: sin gráfica)")
    print("CSV: resultados/esfuerzo.csv")


if __name__ == "__main__":
    main()
