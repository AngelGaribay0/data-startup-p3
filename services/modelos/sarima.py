"""
SARIMA(p,0,q)(P,0,Q)_s con variables exógenas (SARIMAX) · Gamer House Colima (E3)

Implementado con NumPy/SciPy para poder explicar cada pieza en la defensa:

    A(B) · (y_t − x_tᵀβ) = M(B) · ε_t
    A(B) = (1 − φ₁B − … − φ_pB^p)(1 − Φ₁B^s − … − Φ_PB^{Ps})      parte autorregresiva (memoria de valores)
    M(B) = (1 + θ₁B + … + θ_qB^q)(1 + Θ₁B^s + … + Θ_QB^{Qs})      parte de media móvil (memoria de errores)

* Estimación por suma de cuadrados condicional (CSS): se minimiza Σ ε_t² con L-BFGS-B.
* Se exige estacionariedad (raíces de A fuera del círculo unitario) e invertibilidad (raíces de M).
* Pronóstico h pasos con intervalo: Var(e_h) = σ² Σ_{k<h} ψ_k²  con  Ψ(B) = M(B)/A(B).
* d = D = 0 porque la ADF de E2 mostró que la venta diaria ya es estacionaria.
"""
from __future__ import annotations

import itertools
import math
from dataclasses import dataclass, field
from statistics import NormalDist

import numpy as np
import pandas as pd
from scipy.optimize import minimize
from scipy.signal import lfilter


def _polinomio(coefs, salto: int, signo: float) -> np.ndarray:
    """(1 + signo·c₁B^salto + signo·c₂B^{2·salto} + …) como arreglo de coeficientes en B."""
    poly = np.zeros(len(coefs) * salto + 1)
    poly[0] = 1.0
    for i, c in enumerate(coefs, start=1):
        poly[i * salto] = signo * c
    return poly


def _raices_fuera(poly: np.ndarray, margen: float = 1.001) -> bool:
    if len(poly) <= 1 or np.allclose(poly[1:], 0):
        return True
    return bool(np.all(np.abs(np.roots(poly[::-1])) > margen))


@dataclass
class SARIMA:
    p: int = 1
    q: int = 0
    P: int = 0
    Q: int = 0
    s: int = 7
    columnas: list = field(default_factory=lambda: ["constante"])
    # parámetros estimados
    beta: np.ndarray | None = None
    phi: np.ndarray = field(default_factory=lambda: np.array([]))
    Phi: np.ndarray = field(default_factory=lambda: np.array([]))
    theta: np.ndarray = field(default_factory=lambda: np.array([]))
    Theta: np.ndarray = field(default_factory=lambda: np.array([]))
    sigma2: float = float("nan")
    aic: float = float("nan")
    bic: float = float("nan")
    n_efectivo: int = 0

    # ------------------------------------------------------------------ polinomios
    @property
    def orden(self) -> str:
        return f"SARIMA({self.p},0,{self.q})({self.P},0,{self.Q})[{self.s}]"

    @property
    def max_rezago_ar(self) -> int:
        return self.p + self.P * self.s

    def _A(self, phi=None, Phi=None):
        phi = self.phi if phi is None else phi
        Phi = self.Phi if Phi is None else Phi
        return np.convolve(_polinomio(phi, 1, -1.0), _polinomio(Phi, self.s, -1.0))

    def _M(self, theta=None, Theta=None):
        theta = self.theta if theta is None else theta
        Theta = self.Theta if Theta is None else Theta
        return np.convolve(_polinomio(theta, 1, 1.0), _polinomio(Theta, self.s, 1.0))

    def _desempacar(self, x, k):
        i = k
        b = x[:k]
        phi = x[i:i + self.p]; i += self.p
        Phi = x[i:i + self.P]; i += self.P
        theta = x[i:i + self.q]; i += self.q
        Theta = x[i:i + self.Q]
        return b, phi, Phi, theta, Theta

    # ----------------------------------------------------------------- estimación
    def ajustar(self, y: pd.Series, X: pd.DataFrame, inicio: int | None = None) -> "SARIMA":
        """Estima β, φ, Φ, θ, Θ por CSS. `inicio` fija la primera observación del SSE (muestra común para AIC)."""
        y = np.asarray(y, dtype=float)
        Xm = np.asarray(X[self.columnas], dtype=float)
        escala = float(np.std(y)) or 1.0
        ys = y / escala
        inicio = self.max_rezago_ar if inicio is None else max(inicio, self.max_rezago_ar)
        k = Xm.shape[1]
        b0 = np.linalg.lstsq(Xm, ys, rcond=None)[0]
        x0 = np.r_[b0, np.full(self.p + self.P + self.q + self.Q, 0.1)]

        def sse(x):
            b, phi, Phi, theta, Theta = self._desempacar(x, k)
            A, M = self._A(phi, Phi), self._M(theta, Theta)
            if not (_raices_fuera(A) and _raices_fuera(M)):
                return 1e10
            e = lfilter(A, M, ys - Xm @ b)
            return float(e[inicio:] @ e[inicio:])

        limites = [(None, None)] * k + [(-0.99, 0.99)] * (self.p + self.P + self.q + self.Q)
        res = minimize(sse, x0, method="L-BFGS-B", bounds=limites)
        b, self.phi, self.Phi, self.theta, self.Theta = self._desempacar(res.x, k)
        self.beta = b * escala
        n = len(y) - inicio
        self.n_efectivo = n
        self.sigma2 = res.fun * escala ** 2 / n
        n_param = k + self.p + self.P + self.q + self.Q + 1  # +1 por σ²
        loglik = -0.5 * n * (math.log(2 * math.pi * self.sigma2) + 1)
        self.aic = -2 * loglik + 2 * n_param
        self.bic = -2 * loglik + math.log(n) * n_param
        return self

    # ------------------------------------------------------------------- uso
    def residuos(self, y: pd.Series, X: pd.DataFrame) -> np.ndarray:
        u = np.asarray(y, dtype=float) - np.asarray(X[self.columnas], dtype=float) @ self.beta
        return lfilter(self._A(), self._M(), u)

    def ajustados(self, y: pd.Series, X: pd.DataFrame) -> pd.Series:
        """Pronóstico a un paso dentro de la muestra (ŷ_t = y_t − ε_t)."""
        return pd.Series(np.asarray(y, dtype=float) - self.residuos(y, X), index=getattr(y, "index", None))

    def psi(self, h: int) -> np.ndarray:
        """Pesos ψ de la representación MA(∞): Ψ(B) = M(B)/A(B)."""
        A, M = self._A(), self._M()
        psi = np.zeros(h)
        psi[0] = 1.0
        for k in range(1, h):
            m_k = M[k] if k < len(M) else 0.0
            psi[k] = m_k - sum(A[i] * psi[k - i] for i in range(1, min(k, len(A) - 1) + 1))
        return psi

    def pronosticar(self, y: pd.Series, X: pd.DataFrame, X_futuro: pd.DataFrame, nivel: float = 0.95) -> pd.DataFrame:
        """Pronóstico de len(X_futuro) pasos con intervalo de confianza; usa la historia (y, X) como estado."""
        A, M = self._A(), self._M()
        u = list(np.asarray(y, dtype=float) - np.asarray(X[self.columnas], dtype=float) @ self.beta)
        e = list(self.residuos(y, X))
        h = len(X_futuro)
        for _ in range(h):
            ar = -sum(A[i] * u[-i] for i in range(1, len(A)))
            ma = sum(M[j] * e[-j] for j in range(1, len(M)))
            u.append(ar + ma)
            e.append(0.0)
        media = np.asarray(X_futuro[self.columnas], dtype=float) @ self.beta + np.array(u[-h:])
        z = NormalDist().inv_cdf(0.5 + nivel / 2)
        sd = np.sqrt(self.sigma2 * np.cumsum(self.psi(h) ** 2))
        return pd.DataFrame({"pronostico": media, "limite_inferior": media - z * sd,
                             "limite_superior": media + z * sd}, index=X_futuro.index)

    def intervalo_suma(self, pronostico: pd.DataFrame, nivel: float = 0.95) -> dict:
        """
        Intervalo para la SUMA de los primeros h días pronosticados (p. ej. la venta de la semana).
        El error de la suma es Σ_k e_k = Σ_j (ψ_0 + … + ψ_j) ε_{n+h−j}  ⇒  Var = σ² Σ_j (Σ_{i≤j} ψ_i)².
        Sumar los límites diarios exageraría el rango porque supone que todos los días fallan a la vez.
        """
        h = len(pronostico)
        acumulados = np.cumsum(self.psi(h))
        sd = math.sqrt(self.sigma2 * float(np.sum(acumulados ** 2)))
        z = NormalDist().inv_cdf(0.5 + nivel / 2)
        total = float(pronostico["pronostico"].sum())
        return {"total": total, "limite_inferior": max(0.0, total - z * sd), "limite_superior": total + z * sd}

    # ----------------------------------------------------------- serialización
    def a_dict(self) -> dict:
        return {
            "tipo": "SARIMAX-CSS", "orden": self.orden, "p": self.p, "q": self.q, "P": self.P, "Q": self.Q,
            "s": self.s, "columnas": list(self.columnas), "beta": list(map(float, self.beta)),
            "phi": list(map(float, self.phi)), "Phi": list(map(float, self.Phi)),
            "theta": list(map(float, self.theta)), "Theta": list(map(float, self.Theta)),
            "sigma2": float(self.sigma2), "aic": float(self.aic), "bic": float(self.bic),
            "n_efectivo": int(self.n_efectivo),
        }

    @classmethod
    def desde_dict(cls, d: dict) -> "SARIMA":
        m = cls(d["p"], d["q"], d["P"], d["Q"], d["s"], list(d["columnas"]))
        m.beta = np.array(d["beta"])
        m.phi, m.Phi = np.array(d["phi"]), np.array(d["Phi"])
        m.theta, m.Theta = np.array(d["theta"]), np.array(d["Theta"])
        m.sigma2, m.aic, m.bic, m.n_efectivo = d["sigma2"], d["aic"], d["bic"], d["n_efectivo"]
        return m


def buscar_orden(y: pd.Series, X: pd.DataFrame, columnas, p_max=2, q_max=2, P_max=1, Q_max=1, s=7) -> pd.DataFrame:
    """Ajusta todas las combinaciones sobre la MISMA muestra (inicio común) y las ordena por AIC."""
    inicio = p_max + P_max * s
    filas = []
    for p, q, P, Q in itertools.product(range(p_max + 1), range(q_max + 1), range(P_max + 1), range(Q_max + 1)):
        m = SARIMA(p, q, P, Q, s, list(columnas)).ajustar(y, X, inicio=inicio)
        filas.append({"orden": m.orden, "p": p, "q": q, "P": P, "Q": Q, "AIC": m.aic, "BIC": m.bic,
                      "sigma": math.sqrt(m.sigma2)})
    return pd.DataFrame(filas).sort_values("AIC").reset_index(drop=True)
