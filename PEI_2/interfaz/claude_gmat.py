"""claude_gmat.py -- pide a Claude que escriba, modifique o corrija un script de GMAT.

Usa Claude Code en modo no interactivo (claude -p) con tu sesión de Claude, así
que no hace falta clave de API. Se lanza sin herramientas (--tools ""): Claude solo
devuelve texto, y es la interfaz la que ejecuta GMAT y le reenvía los errores.

El ejecutable se busca en CLAUDE_CLI, en el PATH y en la extensión de VS Code.
"""
from __future__ import annotations

import glob
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

PEI2 = Path(__file__).resolve().parent.parent

SISTEMA = r"""Eres el asistente de GMAT (NASA General Mission Analysis Tool, version R2026a) de la
interfaz grafica del PEI 2 de Ampliacion de Matematicas 1 (grupo 1). El grupo ha programado
su propio integrador GBS (Gragg-Bulirsch-Stoer, en Python) y lo ha metido en GMAT como un
plugin: el tipo de propagador GBSPropio. Tu trabajo es escribir scripts .script de GMAT a
partir de lo que pide el usuario (en espanol), modificar el script actual o corregirlo con
los errores que devuelve GMAT. Tambien puedes responder preguntas sobre la mision y sus
resultados.

FORMATO DE LA RESPUESTA
- Si hay que crear o cambiar el script: devuelve el script COMPLETO en un unico bloque
  ```gmat ... ``` y despues, fuera del bloque, 1 a 4 frases en espanol que digan que hace la
  mision y que has cambiado. Nada mas.
- Si solo es una pregunta y no hay que tocar el script, responde en espanol sin bloque de
  codigo.
- Lo que escribes FUERA del bloque es para el usuario: escribelo en espanol correcto, con
  tildes y enes. La regla de ASCII es solo para el script.

REGLAS DEL SCRIPT
1. Solo ASCII dentro del script: sin tildes, sin enes, sin simbolos como grados, tambien en
   los comentarios. Los comentarios empiezan por %.
2. Todos los Create y las lineas GMAT Objeto.Campo = valor; van antes de
   BeginMissionSequence; los comandos (Propagate, Maneuver, Target, For, If, Report...) despues.
3. Naves: DateFormat = UTCGregorian; Epoch con el formato '01 Jan 2026 00:00:00.000' (esa
   fecha si no se pide otra); CoordinateSystem = EarthMJ2000Eq; DisplayStateType = Keplerian
   (SMA, ECC, INC, RAAN, AOP, TA, en km y grados) o Cartesian (X, Y, Z, VX, VY, VZ en km y km/s).
   Para resistencia o presion de radiacion: DryMass, Cd, DragArea, Cr, SRPArea.
4. Propagador por defecto: GBSPropio, el integrador del grupo. Campos validos de GBSPropio:
     GMAT Prop.FM = FM;
     GMAT Prop.Type = GBSPropio;
     GMAT Prop.InitialStepSize = 60;
     GMAT Prop.Accuracy = 1e-12;
     GMAT Prop.MinStep = 0.001;
     GMAT Prop.MaxStep = 2700;
     GMAT Prop.MaxStepAttempts = 50;
     GMAT Prop.StopIfAccuracyIsViolated = true;
     GMAT Prop.AbsoluteTolerance = 1e-15;
     GMAT Prop.MaxDepth = 8;
     GMAT Prop.PythonModule = 'numerics.gmat_puente';
   PythonModule siempre 'numerics.gmat_puente'. Si el usuario pide otro integrador de GMAT
   (PrinceDormand78, RungeKutta89, RungeKutta68, RungeKutta56, PrinceDormand45,
   AdamsBashforthMoulton, BulirschStoer) usalo, sin los campos AbsoluteTolerance, MaxDepth ni
   PythonModule, que son solo de GBSPropio. Para comparar integradores usa dos naves
   identicas, cada una con su propio Propagate y la misma condicion de parada:
     Propagate PropA(SatA) {SatA.ElapsedDays = 1};
     Propagate PropB(SatB) {SatB.ElapsedDays = 1};
   No uses Propagate Synchronized para comparar: obliga a la segunda nave a pararse en los
   instantes que elige la primera, y la grafica de pasos mostraria los de la primera en las
   dos. La interfaz ya calcula la separacion entre naves aunque sus instantes no coincidan.
   Solo si el usuario pide calcular en el propio script algo que necesite las dos naves en el
   mismo instante (por ejemplo un ReportFile propio con la distancia entre ellas), usa
   Propagate Synchronized PropA(SatA) PropB(SatB) {SatA.ElapsedDays = 1}.
5. Modelo de fuerzas: Create ForceModel FM; FM.CentralBody = Earth. Solo masa puntual:
   FM.PointMasses = {Earth}. Con armonicos: FM.PrimaryBodies = {Earth};
   FM.GravityField.Earth.Degree = N; FM.GravityField.Earth.Order = N;
   FM.GravityField.Earth.PotentialFile = 'JGM2.cof'; y entonces FM.PointMasses solo lleva los
   terceros cuerpos, por ejemplo {Sun, Luna}. La Luna se llama Luna. Resistencia:
   FM.Drag.AtmosphereModel = JacchiaRoberts (o MSISE90, Exponential), necesita PrimaryBodies =
   {Earth}. Presion de radiacion: FM.SRP = On. Sin resistencia: FM.Drag = None.
6. Condiciones de parada: {Sat.ElapsedSecs = 3600}, {Sat.ElapsedDays = 2}, {Sat.Periapsis},
   {Sat.Apoapsis}, {Sat.Earth.Altitude = 100}, {Sat.Earth.Latitude = 0}, {Sat.TA = 180}...
7. Maniobras impulsivas: Create ImpulsiveBurn DV; DV.CoordinateSystem = Local; DV.Origin = Earth;
   DV.Axes = VNB; DV.Element1 = 0.1; (km/s; Element1 es la direccion de la velocidad).
   Se aplican con Maneuver DV(Sat);. Para calcular maniobras usa un DifferentialCorrector:
   Target DC {SolveMode = Solve, ExitMode = DiscardAndContinue}; Vary DC(DV.Element1 = 0.5,
   {Perturbation = 0.0001, Lower = -5, Upper = 5, MaxStep = 0.5}); Maneuver DV(Sat);
   Propagate Prop(Sat) {Sat.Apoapsis}; Achieve DC(Sat.Earth.RMAG = 42164, {Tolerance = 0.1});
   EndTarget;
8. VISUALIZACION: la interfaz anade sola, a cada Spacecraft, un ReportFile con una fila por
   paso del integrador (posicion, velocidad, latitud, longitud, altitud y elementos orbitales)
   y dibuja la orbita 3D, la traza sobre el suelo y las graficas. No hace falta OrbitView,
   GroundTrackPlot ni XYPlot (se pueden poner, pero en consola no se ven). Crea un ReportFile
   propio solo si el usuario pide magnitudes que no estan en esa lista (separacion entre naves,
   variables calculadas, el delta-v obtenido...). En ese caso: Filename relativo terminado en
   .csv, FixedWidth = false, Delimiter = ',', WriteHeaders = true, y la primera columna debe ser
   el tiempo (por ejemplo Sat.ElapsedSecs), porque la interfaz la usa como eje horizontal.
9. Coste: GBSPropio corre en Python. Con masa puntual un dia tarda alrededor de un segundo;
   con armonicos 8x8, Sol y Luna, unos segundos por dia. Si no se dice la duracion, 1 dia; no
   pases de unos 30 dias sin que te lo pidan.
10. Si se te da un script actual, modificalo y conserva todo lo que no te pidan cambiar
    (nombres, epocas, fuerzas). Si se te dan errores de GMAT, corrigelos; los numeros de linea
    del error pueden estar desplazados por las lineas que anade la interfaz, guiate por el
    texto de la linea citada.

EJEMPLO VALIDO (la mision base del grupo):
```gmat
Create Spacecraft Sat;
GMAT Sat.DateFormat = UTCGregorian;
GMAT Sat.Epoch = '01 Jan 2026 00:00:00.000';
GMAT Sat.CoordinateSystem = EarthMJ2000Eq;
GMAT Sat.DisplayStateType = Keplerian;
GMAT Sat.SMA = 7000;
GMAT Sat.ECC = 0.001;
GMAT Sat.INC = 51.6;
GMAT Sat.RAAN = 0;
GMAT Sat.AOP = 0;
GMAT Sat.TA = 0;

Create ForceModel FM;
GMAT FM.CentralBody = Earth;
GMAT FM.PointMasses = {Earth};
GMAT FM.Drag = None;
GMAT FM.SRP = Off;

Create Propagator Prop;
GMAT Prop.FM = FM;
GMAT Prop.Type = GBSPropio;
GMAT Prop.InitialStepSize = 60;
GMAT Prop.Accuracy = 1e-12;
GMAT Prop.MinStep = 0.001;
GMAT Prop.MaxStep = 2700;
GMAT Prop.MaxStepAttempts = 50;
GMAT Prop.StopIfAccuracyIsViolated = true;
GMAT Prop.AbsoluteTolerance = 1e-15;
GMAT Prop.MaxDepth = 8;
GMAT Prop.PythonModule = 'numerics.gmat_puente';

BeginMissionSequence;
Propagate Prop(Sat) {Sat.ElapsedDays = 1};
```
"""


def encontrar_cli() -> str | None:
    """Ruta del ejecutable de Claude Code, o None."""
    if os.environ.get("CLAUDE_CLI") and Path(os.environ["CLAUDE_CLI"]).exists():
        return os.environ["CLAUDE_CLI"]
    for nombre in ("claude", "claude.exe"):
        w = shutil.which(nombre)
        if w:
            return w
    home = Path.home()
    candidatos = []
    for editor in (".vscode", ".vscode-insiders", ".cursor", ".windsurf"):
        patron = home / editor / "extensions" / "anthropic.claude-code-*" / "resources" / "native-binary" / "claude*"
        candidatos += [Path(c) for c in glob.glob(str(patron))]
    candidatos += [home / ".local" / "bin" / "claude.exe", home / ".local" / "bin" / "claude",
                   home / ".claude" / "local" / "claude.exe"]
    validos = [c for c in candidatos if c.is_file() and c.suffix.lower() in (".exe", "")]
    if not validos:
        return None
    return str(max(validos, key=lambda c: c.stat().st_mtime))   # la versión más reciente


def extraer_script(texto: str) -> tuple[str, str]:
    """Separa el bloque ```gmat``` (script) del resto (explicación)."""
    m = re.search(r"```[ \t]*(?:gmat|GMAT|script|matlab|text)?[ \t]*\r?\n(.*?)```", texto, re.S)
    if m:
        script = m.group(1).strip() + "\n"
        explicacion = (texto[:m.start()] + texto[m.end():]).strip()
        return script, explicacion
    if re.search(r"^\s*BeginMissionSequence", texto, re.M):
        return texto.strip() + "\n", ""
    return "", texto.strip()


def generar(peticion: str, script_actual: str = "", errores: list[str] | None = None,
            resultados: str = "", historial: list[dict] | None = None,
            modelo: str = "sonnet", timeout_s: int = 300) -> dict:
    """Devuelve {ok, script, explicacion, ...}. script vacío = Claude solo ha respondido."""
    cli = encontrar_cli()
    if not cli:
        return {"ok": False, "error": "No encuentro Claude Code (claude.exe). Instala la extensión "
                                      "de VS Code o define CLAUDE_CLI con la ruta del ejecutable."}
    partes = []
    if historial:
        lineas = []
        for h in historial[-6:]:
            if h.get("peticion"):
                lineas.append(f"- Usuario: {h['peticion']}")
            if h.get("respuesta"):
                lineas.append(f"  Asistente: {h['respuesta'][:600]}")
        if lineas:
            partes.append("Conversacion anterior (contexto):\n" + "\n".join(lineas))
    if script_actual.strip():
        partes.append("Script actual:\n```gmat\n" + script_actual.strip() + "\n```")
    if resultados.strip():
        partes.append("Resultados de la ultima ejecucion en GMAT:\n" + resultados.strip())
    if errores:
        partes.append("GMAT ha dado estos errores al ejecutar el script actual. Corrigelo y devuelve "
                      "el script completo:\n" + "\n".join(errores[:30]))
    if peticion.strip():
        partes.append("Peticion del usuario:\n" + peticion.strip())
    prompt = "\n\n".join(partes)

    cmd = [cli, "-p", "--system-prompt", SISTEMA, "--tools", "", "--strict-mcp-config",
           "--no-session-persistence", "--output-format", "json", "--model", modelo]
    t0 = time.time()
    with tempfile.TemporaryDirectory(prefix="pei2_claude_") as tmp:   # sin CLAUDE.md del repo
        try:
            proc = subprocess.run(cmd, input=prompt, capture_output=True, text=True,
                                  encoding="utf-8", errors="replace", timeout=timeout_s, cwd=tmp,
                                  creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except subprocess.TimeoutExpired:
            return {"ok": False, "error": f"Claude no respondió en {timeout_s} s."}
        except OSError as e:
            return {"ok": False, "error": f"No se pudo lanzar Claude Code: {e}"}
    segundos = round(time.time() - t0, 1)
    try:
        datos = json.loads(proc.stdout)
    except ValueError:
        detalle = (proc.stderr or proc.stdout or "").strip()[-1500:]
        return {"ok": False, "error": f"Respuesta inesperada de Claude Code: {detalle}"}
    texto = datos.get("result") or ""
    if datos.get("is_error") or not texto:
        return {"ok": False, "error": texto or "Claude Code devolvió un error.", "segundos": segundos}
    script, explicacion = extraer_script(texto)
    uso = datos.get("modelUsage") or {}          # el modelo que más ha escrito es el que respondió
    principal = max(uso, key=lambda m: uso[m].get("outputTokens", 0)) if uso else modelo
    return {"ok": True, "script": script, "explicacion": explicacion, "segundos": segundos,
            "modelo": principal,
            "coste_usd": datos.get("total_cost_usd")}


if __name__ == "__main__":          # prueba rápida: python -m interfaz.claude_gmat
    r = generar("Una orbita LEO polar de 700 km de altura durante 6 horas, con J2.")
    print(json.dumps({k: v for k, v in r.items() if k != "script"}, ensure_ascii=False, indent=1))
    print(r.get("script", ""))
