"""Puente entre GMAT y nuestro GBS (lo llama el plugin C++ GBSPropio).

Cuando en un script de GMAT se escribe

    GMAT Prop.Type = GBSPropio;

el plugin C++ (gmat_plugin/) crea un integrador que, en cada paso, llama a
``paso_gmat`` de este módulo. TODA la matemática del método (punto medio de
Gragg, extrapolación, estimación del error y control del paso) es la de
numerics/gbs.py. El plugin solo:

  * pasa el estado actual y el paso H que toca intentar,
  * ofrece la función F(U, dt) = derivadas del modelo de fuerzas de GMAT
    (dt = tiempo desde el inicio del paso, igual que en los integradores nativos),
  * acepta o rechaza el paso y avanza el reloj de GMAT.

Este archivo debe poder importarse SIN matplotlib ni nada de la GUI.
"""
import numpy as np

from numerics.gbs import macro_paso_GBS, secuencia, GBS

_cache_secuencias = {}
contadores = {"llamadas": 0, "n_feval": 0, "aceptados": 0, "rechazados": 0}


def paso_gmat(U, H, F_gmat, rtol, atol, k_max):
    """Un intento de macro-paso H desde el estado U (lista de floats).

    Parámetros
    ----------
    U      : estado actual (dimensión cualquiera: 6 por nave, más si hay STM...)
    H      : paso a intentar [s] (puede ser negativo: propagación hacia atrás)
    F_gmat : callable(lista, dt) -> lista con las derivadas que calcula GMAT
    rtol, atol : tolerancias (rtol = Prop.Accuracy)
    k_max  : profundidad máxima de la tabla de extrapolación

    Devuelve
    --------
    (U_nuevo: list, aceptado: bool, factor_paso: float, n_feval: int, k: int)
      factor_paso multiplica a H para el siguiente intento/paso.
    """
    k_max = int(k_max)
    n = _cache_secuencias.get(k_max)
    if n is None:
        n = _cache_secuencias[k_max] = secuencia(k_max)

    def F(Z, t):
        return np.asarray(F_gmat(Z.tolist(), float(t)), dtype=float)

    U0 = np.asarray(U, dtype=float)
    U1, err, k, nf = macro_paso_GBS(U0, 0.0, float(H), F, n, float(atol), float(rtol))
    aceptado = bool(err <= 1.0)
    factor = GBS._factor(err, k)

    contadores["llamadas"] += 1
    contadores["n_feval"] += nf
    contadores["aceptados" if aceptado else "rechazados"] += 1
    return U1.tolist(), aceptado, float(factor), int(nf), int(k + 1)


def estadisticas():
    """Contadores acumulados en esta ejecución de GMAT (para R3)."""
    return dict(contadores)
