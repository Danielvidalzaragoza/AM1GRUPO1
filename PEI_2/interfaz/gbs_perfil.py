"""gbs_perfil.py -- envoltorio de numerics.gmat_puente que mide el ESFUERZO COMPUTACIONAL.

La interfaz lo pone en Prop.PythonModule en vez de 'numerics.gmat_puente'. La
matemática es exactamente la misma (paso_gmat llama a la de gmat_puente); solo se
añaden contadores y cronómetros y se escriben, tras cada intento de macro-paso, en
el JSON que indica la variable de entorno GBS_STATS_FILE. Incluye las claves del
envoltorio de mcp_gmat/gbs_estadisticas.py (llamadas, n_feval, aceptados, rechazados)
y además:

  llamadas_F   veces que GBS llamó a la F de GMAT (= n_feval)
  t_paso_s     tiempo total dentro de paso_gmat (Python + F de GMAT)
  t_F_s        tiempo dentro de la F de GMAT (ForceModel, en C++)
  columnas     {k: pasos aceptados que necesitaron k filas de la tabla de extrapolación}
  trabajo      suma de evaluaciones de F de todos los intentos (= n_feval)
  camino       suma del camino crítico: si cada fila de la tabla fuese a otro
               procesador, un intento solo tardaría 1 + n_k evaluaciones seguidas
  trabajo_4    lo mismo con 4 procesadores: max(trabajo/4, camino) por intento
"""
import json
import os
from time import perf_counter

from numerics import gmat_puente as _puente
from numerics.gbs import secuencia

_FICHERO = os.environ.get("GBS_STATS_FILE")
_extra = {"llamadas_F": 0, "t_paso_s": 0.0, "t_F_s": 0.0, "columnas": {},
          "trabajo": 0, "camino": 0, "trabajo_4": 0.0}
_n = {}


def _datos():
    d = dict(_puente.estadisticas())
    d.update(_extra)
    return d


def paso_gmat(U, H, F_gmat, rtol, atol, k_max):
    t_F = [0.0]

    def F(Z, dt):
        t = perf_counter()
        r = F_gmat(Z, dt)
        t_F[0] += perf_counter() - t
        return r

    t0 = perf_counter()
    res = _puente.paso_gmat(U, H, F, rtol, atol, k_max)
    _extra["t_paso_s"] += perf_counter() - t0
    _extra["t_F_s"] += t_F[0]
    nf, filas = int(res[3]), int(res[4])
    n = _n.get(int(k_max))
    if n is None:
        n = _n[int(k_max)] = secuencia(int(k_max))
    camino = 1 + int(n[min(filas, len(n)) - 1])
    _extra["llamadas_F"] += nf
    _extra["trabajo"] += nf
    _extra["camino"] += camino
    _extra["trabajo_4"] += max(nf / 4.0, camino)
    if res[1]:
        c = _extra["columnas"]
        c[str(filas)] = c.get(str(filas), 0) + 1
    if _FICHERO:
        with open(_FICHERO, "w") as f:
            json.dump(_datos(), f)
    return res


def estadisticas():
    return _datos()
