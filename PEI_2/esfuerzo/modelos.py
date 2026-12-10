"""Modelo físico de prueba (dos cuerpos) con contador de evaluaciones y solución exacta.

Es el MISMO modelo que mision.script (Tierra puntual, mu de GMAT), así que sirve
para medir el esfuerzo del GBS fuera de GMAT y para tener una solución analítica
con la que calcular el error real.
"""
import numpy as np

MU = 398600.4415          # km^3/s^2 (Tierra en GMAT)


class DosCuerpos:
    """F(U, t) = (v, -mu r / |r|^3).  Cuenta las llamadas en self.nfev."""

    def __init__(self, mu: float = MU):
        self.mu = mu
        self.nfev = 0

    def __call__(self, U, t):
        self.nfev += 1
        x, y, z = U[0], U[1], U[2]
        k = -self.mu / (x * x + y * y + z * z) ** 1.5
        return np.array([U[3], U[4], U[5], k * x, k * y, k * z])


def energia(U, mu: float = MU) -> float:
    """Energía específica (km^2/s^2)."""
    return 0.5 * float(U[3] ** 2 + U[4] ** 2 + U[5] ** 2) - mu / float(np.sqrt(U[0] ** 2 + U[1] ** 2 + U[2] ** 2))


def kepler_analitico(U0, dt: float, mu: float = MU):
    """Solución exacta del problema de dos cuerpos (órbita elíptica), con las
    funciones f y g en anomalía excéntrica.  Referencia independiente del GBS."""
    r0v = np.asarray(U0[:3], float)
    v0v = np.asarray(U0[3:], float)
    r0 = float(np.linalg.norm(r0v))
    a = 1.0 / (2.0 / r0 - float(v0v @ v0v) / mu)
    if a <= 0:
        raise ValueError("kepler_analitico solo vale para órbitas elípticas")
    sig = float(r0v @ v0v) / np.sqrt(mu)
    n = np.sqrt(mu / a ** 3)
    nt = n * dt
    c1 = 1.0 - r0 / a
    c2 = sig / np.sqrt(a)
    x = nt
    for _ in range(200):
        g = x - c1 * np.sin(x) + c2 * (1.0 - np.cos(x)) - nt
        dg = 1.0 - c1 * np.cos(x) + c2 * np.sin(x)          # = r/a > 0
        dx = g / dg
        x -= dx
        if abs(dx) < 1e-15 * max(1.0, abs(x)):
            break
    r = a + (r0 - a) * np.cos(x) + sig * np.sqrt(a) * np.sin(x)
    f = 1.0 - a / r0 * (1.0 - np.cos(x))
    g_ = dt - np.sqrt(a ** 3 / mu) * (x - np.sin(x))
    fd = -np.sqrt(mu * a) / (r * r0) * np.sin(x)
    gd = 1.0 - a / r * (1.0 - np.cos(x))
    return np.concatenate((f * r0v + g_ * v0v, fd * r0v + gd * v0v))


def orbita_excentrica(e: float = 0.7, rp: float = 7000.0, inc_deg: float = 10.0, mu: float = MU):
    """Estado en el perigeo de una órbita de excentricidad e (para ver el paso adaptativo)."""
    vp = np.sqrt(mu * (1 + e) / rp)
    i = np.radians(inc_deg)
    return np.array([rp, 0.0, 0.0, 0.0, vp * np.cos(i), vp * np.sin(i)])


ORBITAS = {
    "mision": np.array([7000.0, 0.0, 0.0, 0.0, 7.5, 1.0]),       # la de mision.script
    "excentrica": orbita_excentrica(),                            # e = 0.7
}
