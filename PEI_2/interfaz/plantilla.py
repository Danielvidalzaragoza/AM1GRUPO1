"""plantilla.py -- crea un script de GMAT a partir del formulario de la interfaz.

No hace falta Claude: rellenas la órbita, las fuerzas, el integrador y la duración y
sale un script listo para ejecutar. Opcionalmente añade una segunda nave idéntica,
propagada con otro integrador (cada nave con su propio Propagate, para que cada
una conserve sus pasos), para comparar con GBSPropio.
"""
from __future__ import annotations

import math
import re

MU_TIERRA = 398600.4415                     # km^3/s^2 (el de GMAT)

CAMPOS_GBS = """GMAT {p}.InitialStepSize = 60;
GMAT {p}.Accuracy = {acc};
GMAT {p}.MinStep = 0.001;
GMAT {p}.MaxStep = {hmax};
GMAT {p}.MaxStepAttempts = 50;
GMAT {p}.StopIfAccuracyIsViolated = true;
GMAT {p}.AbsoluteTolerance = 1e-15;
GMAT {p}.MaxDepth = 8;
GMAT {p}.PythonModule = 'numerics.gmat_puente';"""

CAMPOS_GMAT = """GMAT {p}.InitialStepSize = 60;
GMAT {p}.Accuracy = {acc};
GMAT {p}.MinStep = 0.001;
GMAT {p}.MaxStep = {hmax};
GMAT {p}.MaxStepAttempts = 50;
GMAT {p}.StopIfAccuracyIsViolated = true;"""

INTEGRADORES = ("GBSPropio", "PrinceDormand78", "RungeKutta89", "RungeKutta68", "PrinceDormand45")
SIGLAS = {"GBSPropio": "GBS", "PrinceDormand78": "PD78", "RungeKutta89": "RK89",
          "RungeKutta68": "RK68", "PrinceDormand45": "PD45"}
ATMOSFERAS = ("None", "JacchiaRoberts", "MSISE90", "Exponential")


def _f(params: dict, clave: str, defecto: float) -> float:
    try:
        v = float(params.get(clave, defecto))
    except (TypeError, ValueError):
        return defecto
    return v if math.isfinite(v) else defecto


def _g(x: float) -> str:
    """Número para el script, sin notación rara."""
    return repr(float(x)) if abs(x) < 1e-4 or abs(x) >= 1e7 else f"{x:.10g}"


def _id(texto: str, defecto: str) -> str:
    t = re.sub(r"[^A-Za-z0-9_]", "", str(texto or ""))
    return t if t and t[0].isalpha() else defecto


def _periodo(params: dict) -> float:
    if params.get("estado") == "cartesiano":
        r = math.dist((0, 0, 0), [_f(params, k, 0) for k in ("x", "y", "z")])
        v = math.dist((0, 0, 0), [_f(params, k, 0) for k in ("vx", "vy", "vz")])
        a = 1.0 / (2.0 / r - v * v / MU_TIERRA) if r > 0 else 0
    else:
        a = _f(params, "sma", 7000)
    return 2 * math.pi * math.sqrt(a ** 3 / MU_TIERRA) if a > 0 else 86400.0


def _nave(nombre: str, p: dict, con_masa: bool) -> list[str]:
    l = [f"Create Spacecraft {nombre};",
         f"GMAT {nombre}.DateFormat = UTCGregorian;",
         f"GMAT {nombre}.Epoch = '{p['epoca']}';",
         f"GMAT {nombre}.CoordinateSystem = EarthMJ2000Eq;"]
    if p.get("estado") == "cartesiano":
        l.append(f"GMAT {nombre}.DisplayStateType = Cartesian;")
        for k in ("X", "Y", "Z", "VX", "VY", "VZ"):
            l.append(f"GMAT {nombre}.{k} = {_g(_f(p, k.lower(), 0))};")
    else:
        l.append(f"GMAT {nombre}.DisplayStateType = Keplerian;")
        for k, d in (("SMA", 7000), ("ECC", 0.001), ("INC", 51.6), ("RAAN", 0), ("AOP", 0), ("TA", 0)):
            l.append(f"GMAT {nombre}.{k} = {_g(_f(p, k.lower(), d))};")
    if con_masa:
        l += [f"GMAT {nombre}.DryMass = {_g(_f(p, 'masa', 850))};",
              f"GMAT {nombre}.Cd = {_g(_f(p, 'cd', 2.2))};",
              f"GMAT {nombre}.DragArea = {_g(_f(p, 'area', 15))};",
              f"GMAT {nombre}.Cr = {_g(_f(p, 'cr', 1.8))};",
              f"GMAT {nombre}.SRPArea = {_g(_f(p, 'area', 15))};"]
    return l + [""]


def _propagador(nombre: str, tipo: str, acc: float, hmax: float) -> list[str]:
    campos = CAMPOS_GBS if tipo == "GBSPropio" else CAMPOS_GMAT
    return ([f"Create Propagator {nombre};", f"GMAT {nombre}.FM = FM;", f"GMAT {nombre}.Type = {tipo};"]
            + campos.format(p=nombre, acc=_g(acc), hmax=_g(hmax)).split("\n") + [""])


def crear_script(p: dict) -> str:
    p = dict(p)
    nave = _id(p.get("nombre"), "Sat")
    epoca = str(p.get("epoca") or "01 Jan 2026 00:00:00.000").strip()
    if not re.fullmatch(r"\d{1,2} [A-Z][a-z]{2} \d{4} \d{2}:\d{2}:\d{2}(\.\d+)?", epoca):
        epoca = "01 Jan 2026 00:00:00.000"
    p["epoca"] = epoca
    grado = max(0, min(70, int(_f(p, "grav", 0))))
    sol, luna = bool(p.get("sol")), bool(p.get("luna"))
    atm = p.get("drag") if p.get("drag") in ATMOSFERAS else "None"
    srp = bool(p.get("srp"))
    integ = p.get("integrador") if p.get("integrador") in INTEGRADORES else "GBSPropio"
    otro = p.get("comparar") if p.get("comparar") in INTEGRADORES and p.get("comparar") != integ else ""
    acc = _f(p, "precision", 1e-12)
    hmax = _f(p, "paso_max", 2700)
    dur = max(_f(p, "duracion", 1), 1e-6)
    unidad = p.get("unidad", "dias")
    segundos = dur * {"horas": 3600, "dias": 86400, "orbitas": _periodo(p)}.get(unidad, 86400)

    fuerzas = []
    if grado >= 2 or atm != "None":
        fuerzas.append(f"grav. {grado}x{grado}" if grado >= 2 else "masa puntual")
    else:
        fuerzas.append("masa puntual")
    fuerzas += [n for n, s in (("Sol", sol), ("Luna", luna)) if s]
    if atm != "None":
        fuerzas.append(f"resistencia {atm}")
    if srp:
        fuerzas.append("pres. radiacion")

    l = [f"%  Script creado con el formulario de la interfaz de PEI_2.",
         f"%  {nave}: {', '.join(fuerzas)}; integrador {integ}"
         + (f", comparado con {otro} (nave {nave}_{SIGLAS[otro]})" if otro else "")
         + f"; {_g(dur)} {unidad}.", ""]
    con_masa = atm != "None" or srp
    l += _nave(nave, p, con_masa)
    nave2 = f"{nave}_{SIGLAS[otro]}" if otro else ""
    if otro:
        l += _nave(nave2, p, con_masa)

    l += ["Create ForceModel FM;", "GMAT FM.CentralBody = Earth;"]
    terceros = [n for n, s in (("Sun", sol), ("Luna", luna)) if s]
    if grado >= 2 or atm != "None":
        l += ["GMAT FM.PrimaryBodies = {Earth};",
              f"GMAT FM.GravityField.Earth.Degree = {grado};",
              f"GMAT FM.GravityField.Earth.Order = {grado};",
              "GMAT FM.GravityField.Earth.PotentialFile = 'JGM2.cof';"]
        if terceros:
            l.append(f"GMAT FM.PointMasses = {{{', '.join(terceros)}}};")
    else:
        l.append(f"GMAT FM.PointMasses = {{{', '.join(['Earth'] + terceros)}}};")
    l.append(f"GMAT FM.Drag.AtmosphereModel = {atm};" if atm != "None" else "GMAT FM.Drag = None;")
    l += [f"GMAT FM.SRP = {'On' if srp else 'Off'};", ""]

    l += _propagador("Prop", integ, acc, hmax)
    if otro:
        l += _propagador("Prop2", otro, acc, hmax)

    l.append("BeginMissionSequence;")
    l.append(f"Propagate Prop({nave}) {{{nave}.ElapsedSecs = {_g(segundos)}}};")
    if otro:
        # Cada nave por separado (no "Synchronized"): con Synchronized la segunda nave
        # se ve obligada a pararse en los instantes de la primera, y la grafica de
        # "Paso del integrador" mostraria los pasos de la primera para las dos.
        l.append(f"Propagate Prop2({nave2}) {{{nave2}.ElapsedSecs = {_g(segundos)}}};")
    return "\n".join(l) + "\n"
