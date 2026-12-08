@echo off
REM ---------------------------------------------------------------------------
REM Compila e instala el plugin GBSPropio en GMAT (Windows).
REM
REM EJECUTAR DESDE: "x64 Native Tools Command Prompt for VS 2022"
REM (menu Inicio, se instala con Visual Studio 2022 Build Tools).
REM
REM Rutas (se pueden definir antes como variables de entorno):
REM   GMAT_ROOT    instalacion de GMAT (contiene bin\ y plugins\)
REM   GMAT_SOURCE  donde se descargan las cabeceras de GMAT (unos 25 MB)
REM Guia completa: PEI_2\INSTALACION.md
REM ---------------------------------------------------------------------------
if "%GMAT_ROOT%"=="" set GMAT_ROOT=C:\GMAT\R2026a
if "%GMAT_SOURCE%"=="" set GMAT_SOURCE=C:\GMAT\fuente_R2026a
REM "py" (lanzador de python.org) evita el alias "python" de la Microsoft Store
for /f "delims=" %%P in ('py -c "import sys; print(sys.base_prefix)"') do set PYROOT=%%P

echo GMAT_ROOT   = %GMAT_ROOT%
echo GMAT_SOURCE = %GMAT_SOURCE%
echo Python      = %PYROOT%

REM 1) Cabeceras de GMAT R2026a (solo src/base y src/gmatutil, unos 25 MB)
if not exist "%GMAT_SOURCE%\src\base\propagator\Integrator.hpp" (
  git clone --depth 1 --branch R2026a --filter=blob:none --sparse https://github.com/nasa/GMAT "%GMAT_SOURCE%" || goto error
  git -C "%GMAT_SOURCE%" sparse-checkout set src/base src/gmatutil || goto error
)

REM 2) Configurar (genera libGmatBase.lib / libGmatUtil.lib desde las DLL)
cmake -S "%~dp0." -B "%~dp0build" -G "NMake Makefiles" -DCMAKE_BUILD_TYPE=Release ^
      -DGMAT_SOURCE="%GMAT_SOURCE%" -DGMAT_ROOT="%GMAT_ROOT%" -DPython3_ROOT_DIR="%PYROOT%" || goto error

REM 3) Compilar
cmake --build "%~dp0build" || goto error

REM 4) Instalar: copia libGBSPropio.dll a %GMAT_ROOT%\plugins
cmake --install "%~dp0build" || goto error

echo.
echo OK: plugin instalado en %GMAT_ROOT%\plugins\libGBSPropio.dll
goto :eof

:error
echo.
echo *** ERROR. Revisa el mensaje anterior (y "Problemas frecuentes" en PEI_2\INSTALACION.md).
exit /b 1
