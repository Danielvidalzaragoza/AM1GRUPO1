"""Envoltorio de numerics.gmat_puente que además guarda las estadísticas.

El servidor MCP (gmat_mcp.py) pone este módulo en Prop.PythonModule en lugar de
'numerics.gmat_puente'. La matemática es exactamente la misma: paso_gmat llama a
la de gmat_puente. Lo único que se añade es que, tras cada intento de macro-paso,
los contadores (llamadas, evaluaciones de F, pasos aceptados y rechazados) se
escriben en el JSON que indica la variable de entorno GBS_STATS_FILE.

Hace falta porque GMAT solo imprime las estadísticas del plugin al destruir el
propagador, y GmatConsole termina sin hacerlo.
"""
import json
import os

from numerics import gmat_puente as _puente

_FICHERO = os.environ.get("GBS_STATS_FILE")


def paso_gmat(U, H, F_gmat, rtol, atol, k_max):
    resultado = _puente.paso_gmat(U, H, F_gmat, rtol, atol, k_max)
    if _FICHERO:
        with open(_FICHERO, "w") as f:
            json.dump(_puente.estadisticas(), f)
    return resultado


def estadisticas():
    return _puente.estadisticas()
