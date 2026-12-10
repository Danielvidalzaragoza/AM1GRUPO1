"""Ejecuta cada caso del formulario en un proceso GmatConsole aislado."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import mkdtemp
from time import perf_counter

from . import motor


def ejecutar(scripts):
    motor.WORK.mkdir(parents=True, exist_ok=True)
    carpeta = Path(mkdtemp(prefix="paralelo_", dir=motor.WORK))

    def correr(nombre):
        return motor.ejecutar(scripts[nombre], f"comparacion_{nombre}", carpeta=carpeta / nombre)

    inicio = perf_counter()
    with ThreadPoolExecutor(max_workers=len(scripts)) as pool:
        resultados = dict(zip(scripts, pool.map(correr, scripts)))
    return resultados, perf_counter() - inicio
