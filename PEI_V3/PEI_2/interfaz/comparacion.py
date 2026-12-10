"""Compara el esfuerzo de los integradores del formulario en ejecuciones separadas."""
import numpy as np

from . import ejecucion_paralela, motor, plantilla


def _trayectoria(datos, origen):
    t = (np.asarray(datos["t"]) - origen) * 86400
    r = np.column_stack([datos[eje] for eje in ("x", "y", "z")])
    v = np.column_stack([datos[eje] for eje in ("vx", "vy", "vz")])
    return t, r, v


def _posiciones(trayectoria, instantes):
    """Interpola posición con Hermite cúbico usando la velocidad en los extremos."""
    t, r, v = trayectoria
    i = np.clip(np.searchsorted(t, instantes, side="right") - 1, 0, len(t) - 2)
    j = i + 1
    h = (t[j] - t[i])[:, None]
    u = (instantes - t[i])[:, None] / h
    return ((1 + 2*u) * (1-u)**2 * r[i] + u * (1-u)**2 * h * v[i]
            + u**2 * (3 - 2*u) * r[j] + u**2 * (u-1) * h * v[j])


def comparar(formulario):
    """Ejecuta cada método una vez y mide su separación sobre una rejilla común."""
    scripts = {
        integrador: plantilla.crear_script(dict(formulario, integrador=integrador, comparar=""))
        for integrador in plantilla.INTEGRADORES
    }
    paralelo = formulario.get("paralelo") is True
    if paralelo:
        resultados, total = ejecucion_paralela.ejecutar(scripts)
    else:
        resultados = {nombre: motor.ejecutar(script, f"comparacion_{nombre}")
                      for nombre, script in scripts.items()}
        total = sum(r.get("segundos", 0) for r in resultados.values())

    filas, datos = [], {}
    for integrador, resultado in resultados.items():
        orbita = next(iter(resultado.get("datos", {}).values()), None)
        gbs = resultado.get("gbs") or {}
        ok = resultado.get("ok", False)
        filas.append({
            "integrador": integrador,
            "ok": ok,
            "segundos": resultado.get("segundos"),
            "muestras": len(orbita["t"]) if ok and orbita else None,
            "evaluaciones": gbs.get("n_feval") if ok else None,
            "media_m": None,
            "maxima_m": None,
            "error": None if ok else next(iter(resultado.get("errores") or ["Error de GMAT"]), None),
        })
        if ok and orbita and len(orbita["t"]) >= 2:
            datos[integrador] = orbita

    muestras = 0
    base = datos.get("GBSPropio")
    if base:
        origen = base["t"][0]
        trayectorias = {nombre: _trayectoria(orbita, origen) for nombre, orbita in datos.items()}
        trayectorias = {nombre: tr for nombre, tr in trayectorias.items()
                        if np.all(np.diff(tr[0]) > 0) and all(np.isfinite(a).all() for a in tr)}
        if "GBSPropio" in trayectorias:
            inicio = max(tr[0][0] for tr in trayectorias.values())
            fin = min(tr[0][-1] for tr in trayectorias.values())
            if fin > inicio:
                muestras = 1001
                tiempos = np.linspace(inicio, fin, muestras)
                referencia = _posiciones(trayectorias["GBSPropio"], tiempos)
                for fila in filas:
                    tr = trayectorias.get(fila["integrador"])
                    if tr is not None:
                        distancia = np.linalg.norm(_posiciones(tr, tiempos) - referencia, axis=1) * 1000
                        fila.update(media_m=float(distancia.mean()), maxima_m=float(distancia.max()))
    return {"filas": filas, "muestras_comunes": muestras,
            "paralelo": paralelo, "total_s": round(total, 2)}
