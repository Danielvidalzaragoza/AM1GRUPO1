"""Localiza la carpeta PEI_2 (la del repositorio) y la pone en sys.path.

Esta carpeta puede estar:  dentro de PEI_2 (p. ej. PEI_2/esfuerzo/),  al lado de
PEI_2 (Python/PEI_2 y Python/PEI_2_esfuerzo)  o en cualquier sitio si defines
la variable de entorno PEI2_PATH.
"""
import os
import sys
from pathlib import Path

AQUI = Path(__file__).resolve().parent


def _buscar() -> Path:
    cands = []
    if os.environ.get("PEI2_PATH"):
        cands.append(Path(os.environ["PEI2_PATH"]))
    cands += [AQUI, AQUI.parent, AQUI.parent / "PEI_2", AQUI.parent.parent / "PEI_2"]
    for c in cands:
        if (c / "numerics" / "gbs.py").exists():
            return c.resolve()
    raise SystemExit("No encuentro la carpeta PEI_2 (la que contiene numerics/gbs.py).\n"
                     "Define la variable de entorno PEI2_PATH con su ruta.")


PEI2 = _buscar()
if str(PEI2) not in sys.path:
    sys.path.insert(0, str(PEI2))

GMAT_ROOT = Path(os.environ.get("GMAT_ROOT", Path.home() / "Desktop" / "gmat-win-R2026a"))
RESULTADOS = AQUI / "resultados"
RESULTADOS.mkdir(exist_ok=True)
