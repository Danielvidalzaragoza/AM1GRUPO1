# Preparar el entorno de PEI 2 en otro equipo

Guía para dejar funcionando, en un Windows nuevo, nuestro GBS como integrador de GMAT
(`GBSPropio`), la interfaz gráfica y, si se quiere, el servidor MCP para Claude.

Probado en Windows 11 con GMAT R2026a, Python 3.14 y Visual Studio 2022 Build Tools.
Se tarda una media hora, casi toda en descargas.

## Qué hace falta

| Programa | Para qué | ¿Obligatorio? |
|---|---|---|
| GMAT R2026a | Es el programa que propaga la misión | Sí |
| Python 3 de python.org, con numpy | Ejecuta el GBS (`numerics/`) dentro de GMAT | Sí |
| Visual Studio 2022 Build Tools, con C++ | Compilar el plugin `libGBSPropio.dll` (una vez) | Sí |
| Git | Clonar el repo y descargar las cabeceras de GMAT al compilar | Sí |
| Edge o Chrome | La ventana de la interfaz | Ya viene con Windows |
| Claude Code | *Pedir a Claude* en la interfaz y el servidor MCP | No |

## 1. Clonar el repositorio

```powershell
git clone https://github.com/Danielvidalzaragoza/AM1GRUPO1.git
cd AM1GRUPO1\PEI_2
```

Todos los comandos de esta guía se ejecutan desde `AM1GRUPO1\PEI_2` salvo que se diga otra cosa.

## 2. Instalar GMAT R2026a

1. Descarga el `.zip` de Windows de la versión **R2026a** desde la
   [página de GMAT en SourceForge](https://sourceforge.net/projects/gmat/files/GMAT/)
   (enlazada también desde la [wiki de GMAT](https://gmat.atlassian.net/wiki/spaces/GW/overview)).
2. Descomprímelo en una carpeta **donde tu usuario pueda escribir**, por ejemplo
   `C:\GMAT\R2026a`. No uses `C:\Program Files`: el plugin se copia a `plugins\`, y
   GMAT y la interfaz escriben en `output\`, `interfaz_work\` y `mcp_work\` dentro de esa carpeta.
3. Comprueba que existe `C:\GMAT\R2026a\bin\GmatConsole.exe`.
4. Define la variable de entorno `GMAT_ROOT` con esa carpeta y **abre un terminal nuevo**,
   porque `setx` no afecta a los que ya están abiertos:

   ```powershell
   setx GMAT_ROOT "C:\GMAT\R2026a"
   ```

Tiene que ser R2026a: el plugin se compila con las cabeceras de esa versión.

## 3. Instalar Python y los paquetes

1. Instala Python 3 desde [python.org](https://www.python.org/downloads/windows/) con el
   lanzador `py` (viene por defecto). No uses el Python de Microsoft Store: los scripts
   de compilación y de arranque usan `py` para encontrar Python.
2. Instala los paquetes:

   ```powershell
   py -m pip install -r requirements.txt
   ```

**Regla importante:** el Python con el que compilas el plugin (paso 4) tiene que ser el
mismo con el que luego ejecutas `lanzar_gmat.py`, `interfaz_gmat.py` y el servidor MCP. Los
scripts usan `py`, que elige la versión más reciente instalada; `py --list` muestra cuáles hay.
Si tienes varias, usa siempre la misma, por ejemplo `py -3.14 ...`.

## 4. Compilar el plugin GBSPropio

1. Instala las *Build Tools* de Visual Studio desde
   [visualstudio.microsoft.com](https://visualstudio.microsoft.com/es/downloads/). Se ha
   probado con la versión 2022. En el instalador marca la carga de trabajo
   **Desarrollo para el escritorio con C++**, que ya incluye el compilador, el SDK de Windows
   y CMake.
2. Abre, desde el menú Inicio, **x64 Native Tools Command Prompt for VS 2022**. Tiene que ser
   esa consola: un PowerShell normal no encuentra `cl`, `dumpbin` ni `lib`.
3. Ejecuta:

   ```bat
   cd ruta\a\AM1GRUPO1\PEI_2\gmat_plugin
   compilar_windows.bat
   ```

El script hace cuatro cosas:
1. Descarga solo las cabeceras de GMAT R2026a, unos 25 MB, en `C:\GMAT\fuente_R2026a`.
   Para usar otra carpeta, define antes `set GMAT_SOURCE=...`.
2. Genera las bibliotecas de enlace a partir de las DLL de tu GMAT.
3. Compila el plugin.
4. Lo copia a `%GMAT_ROOT%\plugins\libGBSPropio.dll`.

Si termina con `OK: plugin instalado en ...`, está listo. La carpeta
`gmat_plugin\build\` que se crea es local y no se sube al repositorio.

Solo hay que volver a compilar si cambias el C++ de `gmat_plugin\src\` o la versión de
Python. Los cambios en el GBS (`numerics\*.py`) se usan directamente, sin compilar.

## 5. Comprobar que funciona

```powershell
py lanzar_gmat.py
```

Se abre GMAT con `mision.script` propagada con GBSPropio, con la órbita 3D y la traza sobre
el suelo. GMAT hay que abrirlo siempre así, y no con `GMAT.exe` directamente: `lanzar_gmat.py`
le pasa un archivo de arranque temporal que carga el plugin, y sin él GMAT no conoce
`GBSPropio`.

```powershell
py interfaz_gmat.py
```

La interfaz imprime algo así y abre su ventana:

```
GMAT:          C:\GMAT\R2026a  (consola: sí, plugin GBSPropio: sí)
Claude Code:   no encontrado (el formulario funciona igual)
```

Pulsa *Ejecutar* con `mision.script` y deberías ver la órbita, la traza y las gráficas.
El uso de la interfaz está en [interfaz/README.md](interfaz/README.md).

## 6. Opcional: Claude

### Pedir scripts a Claude desde la interfaz

Hace falta [Claude Code](https://claude.com/claude-code) con la sesión iniciada. Sirve la extensión de VS Code o la versión de terminal. La interfaz lo busca
sola en el `PATH` y en la carpeta de extensiones de VS Code. Si está en otro sitio, define la
ruta del ejecutable:

```powershell
setx CLAUDE_CLI "C:\ruta\a\claude.exe"
```

Al arrancar, `interfaz_gmat.py` muestra en la línea `Claude Code:` qué ejecutable ha encontrado.

### Servidor MCP (Claude ejecuta GMAT por su cuenta)

1. Saca la ruta de tu Python, que debe ser el mismo del paso 4:

   ```powershell
   py -c "import sys; print(sys.executable)"
   ```

2. **Claude Code:** desde la carpeta raíz `AM1GRUPO1`, registra el servidor para este proyecto.
   Se guarda en `.mcp.json`, que no se sube porque lleva rutas de tu equipo:

   ```powershell
   claude mcp add --scope project --env GMAT_ROOT=C:\GMAT\R2026a --transport stdio gmat -- "C:\ruta\a\python.exe" "C:\ruta\a\AM1GRUPO1\PEI_2\mcp_gmat\gmat_mcp.py"
   ```

   **Claude Desktop:** copia el bloque de
   [mcp_gmat/claude_desktop_config.ejemplo.json](mcp_gmat/claude_desktop_config.ejemplo.json),
   con tus rutas, dentro de `%APPDATA%\Claude\claude_desktop_config.json`, y reinicia Claude Desktop.

3. Prueba el servidor sin Claude con `py mcp_gmat\test_cliente.py`. Debe acabar con
   `"ok": true` y un bloque `"gbs"`. Después, en Claude: *"Comprueba con gmat_status que
   todo está listo"*.

Más detalles en [mcp_gmat/README.md](mcp_gmat/README.md).

## Problemas frecuentes

| Mensaje o síntoma | Causa y solución |
|---|---|
| `No encuentro ...\plugins\libGBSPropio.dll` | El plugin no está compilado, o `GMAT_ROOT` apunta a otro GMAT. Repite el paso 4 o revisa la variable con `echo $env:GMAT_ROOT`. |
| `GMAT_ROOT no válido` o `consola: NO` | `GMAT_ROOT` no está definida en ese terminal o no apunta a la carpeta que contiene `bin\`. Abre un terminal nuevo después de `setx`. |
| `dumpbin falló` o `'cl' no se reconoce` | No estás en la *x64 Native Tools Command Prompt for VS 2022*. |
| `GMAT_SOURCE no válido` | Falló la descarga de las cabeceras: falta Git o internet. Borra `C:\GMAT\fuente_R2026a` y repite. |
| `AVISO: este Python es 3.X y el plugin se compiló con 3.Y` | Arranca con `py -3.Y interfaz_gmat.py`, o recompila el plugin con el Python que quieras usar. |
| `*** Library "..\plugins\libPythonInterface_py312" did not open` | Es normal. Es el plugin de Python propio de GMAT para otra versión; GBSPropio no lo usa. |
| GMAT dice que no conoce `GBSPropio` | Has abierto GMAT directamente. Usa `py lanzar_gmat.py` o la interfaz. |
| `No module named numpy` al propagar | numpy está instalado en otro Python. Repite el paso 3 con el Python del plugin. |
| No se abre la ventana de la interfaz | Arranca con `py interfaz_gmat.py --no-abrir` y abre en el navegador la URL que imprime. |

## Qué no está en el repositorio

Son cosas que dependen de cada equipo y se generan solas:

- `PEI_2/gmat_plugin/build/`, la compilación del plugin.
- `.mcp.json`, la configuración del servidor MCP con tus rutas.
- Lo que escribe GMAT dentro de `GMAT_ROOT`: `output\`, `interfaz_work\` y `mcp_work\`.
