@echo off
setlocal
set "GMAT_ROOT=C:\Users\IACITAE\Documents\Codex\2026-12-09\sa\work\GMAT-R2026a"
set "PYTHONHOME=C:\ProgramData\Anaconda3"
set "PYTHONDONTWRITEBYTECODE=1"
for /f "delims=" %%C in ('dir /s /b "%LOCALAPPDATA%\Claude-Data\claude.exe" 2^>nul') do set "CLAUDE_CLI=%%C"
"C:\ProgramData\Anaconda3\python.exe" "%~dp0PEI_2\interfaz_gmat.py" %*
if errorlevel 1 pause
