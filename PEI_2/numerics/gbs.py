"""Pilar 2 · Motor numérico: integrador Gragg–Bulirsch–Stoer (GBS) propio.

Desacoplado de la física: resuelve  dU/dt = F(U, t),  U(t0) = U0  con la
misma convención F(U, t) que los Milestones.

Formulación (documento PEI 2, apartado 4.1):

  * Punto medio modificado (Gragg) con n_k subpasos, h_k = H / n_k:
        Z0 = U0,  Z1 = Z0 + h F(Z0, t0)
        Z_{j+1} = Z_{j-1} + 2 h F(Z_j, t0 + j h)          j = 1 .. n-1
        M_k = 1/2 [ Z_n + Z_{n-1} + h F(Z_n, t0 + H) ]    (suavizado de Gragg)

  * Extrapolación polinómica en h^2 (tabla de Aitken–Neville):
        T_{k,0} = M_k
        T_{k,j} = T_{k,j-1} + (T_{k,j-1} - T_{k-1,j-1}) / ((n_k / n_{k-j})^2 - 1)

    T_{k,k} tiene orden 2k+2 en H.

  * Control del error: err_k = || T_{k,k} - T_{k,k-1} ||  (norma RMS escalada
    con atol + rtol |U|). Si err_k <= 1 se acepta el macro-paso; si no se
    alcanza en la columna k_max se rechaza y se reduce H.
    Nuevo paso:  H_new = H * fac * (1/err_k)^(1/(2k+1)), acotado.

Secuencia de subpasos por defecto: n_k = 2, 4, 6, 8, ... (Deuflhard), la
misma que usa el BulirschStoer de GMAT (plugin ExtraPropagators,
BulirschStoer.cpp: subinterval[i] = 2 i).

Referencias:
  Hairer, Nørsett & Wanner, Solving ODEs I, 2ª ed., sec. II.9.
  Press et al., Numerical Recipes, 3ª ed., sec. 17.3.
"""
from __future__ import annotations

import numpy as np
from dataclasses import dataclass, field
from typing import Callable, Sequence

Funcion = Callable[[np.ndarray, float], np.ndarray]


@dataclass
class EstadisticasGBS:
    """Contadores de esfuerzo computacional (requisito R3)."""
    n_feval: int = 0          # evaluaciones de F
    pasos_aceptados: int = 0
    pasos_rechazados: int = 0
    columnas_usadas: list = field(default_factory=list)  # k con que se aceptó cada paso

    def como_dict(self) -> dict:
        k = self.columnas_usadas
        return {
            "n_feval": self.n_feval,
            "pasos_aceptados": self.pasos_aceptados,
            "pasos_rechazados": self.pasos_rechazados,
            "k_medio": float(np.mean(k)) if k else None,
        }


# ---------------------------------------------------------------------------
# Bloques elementales
# ---------------------------------------------------------------------------
def punto_medio_modificado(U0: np.ndarray, t0: float, H: float, n: int,
                           F: Funcion, F0: np.ndarray | None = None):
    """Esquema de Gragg con n subpasos (n par). Devuelve (M, n_feval).

    F0 = F(U0, t0) se puede pasar ya calculado (se comparte entre filas).
    """
    h = H / n
    n_feval = 0
    if F0 is None:
        F0 = F(U0, t0)
        n_feval += 1
    Z_prev = U0
    Z = U0 + h * F0
    for j in range(1, n):
        Z_next = Z_prev + 2 * h * F(Z, t0 + j * h)
        n_feval += 1
        Z_prev, Z = Z, Z_next
    M = 0.5 * (Z + Z_prev + h * F(Z, t0 + H))
    n_feval += 1
    return M, n_feval


def secuencia(k_max: int, tipo: str = "deuflhard") -> np.ndarray:
    """Números de subpasos n_1 .. n_kmax."""
    if tipo == "deuflhard":            # 2, 4, 6, 8, ...
        return np.array([2 * (k + 1) for k in range(k_max)])
    if tipo == "romberg":              # 2, 4, 8, 16, ...
        return np.array([2 ** (k + 1) for k in range(k_max)])
    if tipo == "bulirsch":             # 2, 4, 6, 8, 12, 16, 24, ...
        n = [2, 4, 6]
        while len(n) < k_max:
            n.append(2 * n[-2])
        return np.array(n[:k_max])
    raise ValueError(f"Secuencia desconocida: {tipo}")


def _norma_error(e: np.ndarray, U0: np.ndarray, U1: np.ndarray,
                 atol: float, rtol: float) -> float:
    escala = atol + rtol * np.maximum(np.abs(U0), np.abs(U1))
    return float(np.sqrt(np.mean((e / escala) ** 2)))


def macro_paso_GBS(U0: np.ndarray, t0: float, H: float, F: Funcion,
                   n: Sequence[int], atol: float, rtol: float,
                   k_min: int = 2):
    """Intenta un macro-paso H. Devuelve (U1, err, k, n_feval).

    Rellena la tabla de extrapolación fila a fila y para en la primera
    columna k >= k_min cuyo error estimado sea <= 1. Si no se alcanza,
    devuelve el error de la última fila (el llamador rechazará el paso).
    """
    k_max = len(n)
    T = [None] * k_max
    F0 = F(U0, t0)
    n_feval = 1
    err = np.inf
    for k in range(k_max):
        M, nf = punto_medio_modificado(U0, t0, H, int(n[k]), F, F0)
        n_feval += nf
        fila = [M]
        for j in range(1, k + 1):
            r = (n[k] / n[k - j]) ** 2 - 1.0
            fila.append(fila[j - 1] + (fila[j - 1] - T[k - 1][j - 1]) / r)
        T[k] = fila
        if k >= 1:
            err = _norma_error(fila[k] - fila[k - 1], U0, fila[k], atol, rtol)
            if k + 1 >= k_min and err <= 1.0:
                return fila[k], err, k, n_feval
    return T[k_max - 1][k_max - 1], err, k_max - 1, n_feval


# ---------------------------------------------------------------------------
# Integrador adaptativo
# ---------------------------------------------------------------------------
class GBS:
    """Integrador GBS con paso adaptativo y estadísticas.

    Parámetros
    ----------
    rtol, atol : tolerancias relativa y absoluta (error local por macro-paso)
    k_max      : profundidad máxima de la tabla (GMAT usa 8 por defecto)
    tipo_secuencia : 'deuflhard' (2,4,6,...), 'romberg' o 'bulirsch'
    H_inicial, H_min, H_max : límites del macro-paso (mismas unidades que t)
    """

    def __init__(self, rtol: float = 1e-12, atol: float = 1e-12,
                 k_max: int = 8, tipo_secuencia: str = "deuflhard",
                 H_inicial: float | None = None, H_min: float = 1e-10,
                 H_max: float = np.inf, max_rechazos: int = 50):
        self.rtol = rtol
        self.atol = atol
        self.n = secuencia(k_max, tipo_secuencia)
        self.H_inicial = H_inicial
        self.H_min = H_min
        self.H_max = H_max
        self.max_rechazos = max_rechazos
        self.stats = EstadisticasGBS()
        self._H = H_inicial

    # Control de paso (Hairer–Wanner II.9, ec. 9.8 simplificada)
    @staticmethod
    def _factor(err: float, k: int) -> float:
        fac, fac_min, fac_max = 0.94, 0.02, 4.0
        if err == 0.0:
            return fac_max
        return min(fac_max, max(fac_min, fac * (0.65 / err) ** (1.0 / (2 * k + 1))))

    def avanzar(self, U: np.ndarray, t: float, t_fin: float, F: Funcion) -> np.ndarray:
        """Integra desde t hasta t_fin (llega exactamente a t_fin)."""
        U = np.asarray(U, dtype=float).copy()
        sentido = np.sign(t_fin - t) if t_fin != t else 1.0
        if self._H is None:
            self._H = min(abs(t_fin - t), self.H_max) if self.H_inicial is None else self.H_inicial
        H = abs(self._H)
        rechazos = 0
        while sentido * (t_fin - t) > 0:
            ultimo = H >= abs(t_fin - t)
            H_try = abs(t_fin - t) if ultimo else H
            U_new, err, k, nf = macro_paso_GBS(U, t, sentido * H_try, F, self.n,
                                               self.atol, self.rtol)
            self.stats.n_feval += nf
            if err <= 1.0:
                U = U_new
                t = t_fin if ultimo else t + sentido * H_try
                self.stats.pasos_aceptados += 1
                self.stats.columnas_usadas.append(k + 1)
                rechazos = 0
                H_nuevo = H_try * self._factor(err, k)
                # si el último paso se recortó para caer en t_fin, no reducir H
                H = min(self.H_max, max(H if ultimo else 0.0, H_nuevo))
            else:
                self.stats.pasos_rechazados += 1
                rechazos += 1
                H = max(self.H_min, H_try * self._factor(err, k))
                if rechazos > self.max_rechazos or H_try <= self.H_min:
                    raise RuntimeError(
                        f"GBS: no se alcanza la tolerancia en t={t:.6g} "
                        f"(H={H_try:.3e}, err={err:.3e})")
        self._H = H
        return U

    def integrar(self, U0: np.ndarray, t: np.ndarray, F: Funcion) -> np.ndarray:
        """Solución en los instantes de salida t[0..N] (como Cauchy_problem).

        Los instantes de salida NO fijan el paso interno: entre dos salidas
        el GBS da los macro-pasos que necesite su control de error.
        """
        U = np.zeros((len(t), len(U0)))
        U[0] = U0
        for i in range(len(t) - 1):
            U[i + 1] = self.avanzar(U[i], t[i], t[i + 1], F)
        return U


# ---------------------------------------------------------------------------
# Interfaz "esquema temporal" compatible con Cauchy_problem del curso
# ---------------------------------------------------------------------------
def GBS_scheme(U: np.ndarray, dt: float, t: float, F: Funcion,
               q: int = 8, Tolerance: float = 1e-10) -> np.ndarray:
    """Mismo prototipo que Embedded_RK(U, dt, t, F, q, Tolerance) del curso.

    q = profundidad k_max de la tabla. Integra de t a t+dt con paso adaptativo
    interno. Útil para enchufarlo en Cauchy_problem(F, t, U0, GBS_scheme, q, Tol).
    """
    #return U+dt*F(U,t)
    integ = GBS(rtol=Tolerance, atol=Tolerance, k_max=q)
    return integ.avanzar(U, t, t + dt, F)
    
