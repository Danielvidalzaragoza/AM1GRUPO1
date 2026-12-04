# PEI 2: nuestro GBS como integrador de GMAT

```
python lanzar_gmat.py
```
Abre GMAT con `mision.script`, propagada con **GBSPropio** (nuestro GBS), y muestra la órbita 3D y la traza sobre el suelo.

## Archivos

| Archivo | Qué es |
|---|---|
| `lanzar_gmat.py` | Abre GMAT con la misión y el plugin cargado |
| `mision.script` | La misión de GMAT. Aquí se cambian la órbita inicial, la duración, las fuerzas, etc. |
| `numerics/gbs.py` | El método GBS: punto medio de Gragg, extrapolación y paso adaptativo |
| `numerics/gmat_puente.py` | `paso_gmat()`: lo que GMAT llama en cada paso |
| `gmat_plugin/` | Plugin C++ (`libGBSPropio.dll`) que registra `GBSPropio` en GMAT |

## Cómo funciona

```
GMAT (Propagate) -> libGBSPropio.dll -> numerics/gmat_puente.py -> numerics/gbs.py
                                           F(U,t) = ForceModel de GMAT
```

## Instalación (ya hecha en este PC)

1. GMAT R2026a en `C:\GMAT\R2026a`, con la variable de entorno `GMAT_ROOT` apuntando ahí.
2. `python -m pip install -r requirements.txt`
3. Una sola vez, desde "x64 Native Tools Command Prompt for VS 2022":
   `gmat_plugin\compilar_windows.bat`
   Compila el plugin y lo copia a `C:\GMAT\R2026a\plugins`.
   Hay que recompilarlo solo si cambias el C++ o la versión de Python.
   Para cambiar el GBS (`numerics/*.py`) no hace falta recompilar.
