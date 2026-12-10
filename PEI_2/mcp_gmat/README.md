# Servidor MCP: Claude ejecuta GMAT con GBSPropio

`lanzar_gmat.py` abre la interfaz de GMAT para que mires tú. Este servidor lanza
GmatConsole (GMAT sin ventanas), espera a que termine y le devuelve a Claude, en
texto, lo que ha pasado: errores, informes y estadísticas del GBS.

## Archivos

| Archivo | Qué es |
|---|---|
| `gmat_mcp.py` | El servidor: 6 herramientas que Claude puede llamar |
| `gbs_estadisticas.py` | Envoltorio de `numerics.gmat_puente`: misma matemática, y guarda pasos y evaluaciones de F en un JSON |
| `mision_informe.script` | `mision.script` con un ReportFile en vez de ventanas (una fila por paso) |
| `validacion_GBSPropio_vs_PD78.script` | GBSPropio frente a PrinceDormand78 con gravedad 8×8, Sol y Luna, 1 día |
| `test_cliente.py` | Prueba el servidor sin Claude |
| `claude_desktop_config.ejemplo.json` | Bloque de configuración para Claude Desktop |

## Herramientas

| Herramienta | Qué hace |
|---|---|
| `gmat_status` | Comprueba GmatConsole, la DLL del plugin, que el Python del servidor sea el del plugin, numpy, y que GMAT arranque con el plugin |
| `run_script` | Guarda un script escrito por Claude en `GMAT/mcp_work/` y lo ejecuta |
| `run_script_file` | Ejecuta un script que ya existe, por ejemplo `pei2/mcp_gmat/mision_informe.script` |
| `list_files` | Lista `output`, `pei2`, `work`, `samples`, `plugins` o `bin` |
| `read_file` | Lee un informe, script, log o archivo de PEI_2 |
| `report_stats` | Resume un ReportFile (primero, último, mínimo, máximo y media de cada columna) |

Con `con_gbs = true` (por defecto) cada ejecución usa el mismo arranque temporal y
el mismo entorno que `lanzar_gmat.py`, así que no se toca la instalación de GMAT.

## Instalación

Los pasos completos, incluido registrar el servidor en Claude Code o Claude Desktop,
están en [../INSTALACION.md](../INSTALACION.md#6-opcional-claude). Para probarlo sin
Claude, desde PowerShell en la carpeta `PEI_2`:

```powershell
py mcp_gmat\test_cliente.py
```

Si `run_script_file` devuelve `"ok": true` y un bloque `"gbs"` con pasos y
evaluaciones, el servidor funciona. Usa el mismo Python contra el que se compiló
el plugin: `gmat_status` avisa si no coinciden.

## Primeras peticiones

- "Comprueba con gmat_status que todo está listo para GBSPropio."
- "Ejecuta mision_informe.script y dime cuántos pasos dio el GBS y cuánto varía el semieje mayor."
- "Ejecuta la validación contra PrinceDormand78 y dime la separación máxima en metros."
- "Repite mision_informe con Accuracy 1e-8, 1e-10 y 1e-12 y haz una tabla de evaluaciones de F frente a error."
