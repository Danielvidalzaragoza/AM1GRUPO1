# PEI 2: nuestro GBS como integrador de GMAT

```
py lanzar_gmat.py
```
Abre GMAT con `mision.script`, propagada con **GBSPropio** (nuestro GBS), y muestra la órbita 3D y la traza sobre el suelo.

```
py interfaz_gmat.py
```
Abre nuestra interfaz gráfica: pides una misión a Claude (o la rellenas en un formulario),
se ejecuta en GMAT con GBSPropio y ves la órbita 3D, la traza y las gráficas con los datos
de GMAT. Ver [interfaz/README.md](interfaz/README.md).

## Archivos

| Archivo | Qué es |
|---|---|
| `INSTALACION.md` | Cómo preparar el entorno en otro equipo |
| `lanzar_gmat.py` | Abre GMAT con la misión y el plugin cargado |
| `interfaz_gmat.py`, `interfaz/` | Interfaz gráfica: misión → script de GMAT → ejecución → visualización |
| `mision.script` | La misión de GMAT. Aquí se cambian la órbita inicial, la duración, las fuerzas, etc. |
| `numerics/gbs.py` | El método GBS: punto medio de Gragg, extrapolación y paso adaptativo |
| `numerics/gmat_puente.py` | `paso_gmat()`: lo que GMAT llama en cada paso |
| `gmat_plugin/` | Plugin C++ (`libGBSPropio.dll`) que registra `GBSPropio` en GMAT |
| `mcp_gmat/` | Servidor MCP para que Claude ejecute GMAT con GBSPropio. Ver [mcp_gmat/README.md](mcp_gmat/README.md) |
| `requirements.txt` | Paquetes de Python (`numpy`; `mcp` solo para el servidor MCP) |

## Cómo funciona

```
GMAT (Propagate) -> libGBSPropio.dll -> numerics/gmat_puente.py -> numerics/gbs.py
                                           F(U,t) = ForceModel de GMAT
```

## Instalación

En un equipo nuevo sigue [INSTALACION.md](INSTALACION.md). En resumen: GMAT R2026a con
`GMAT_ROOT` definida, `py -m pip install -r requirements.txt` y compilar una vez el
plugin con `gmat_plugin\compilar_windows.bat`. Hay que recompilarlo solo si cambias el C++ o la
versión de Python; los cambios en el GBS (`numerics/*.py`) no necesitan recompilar.
