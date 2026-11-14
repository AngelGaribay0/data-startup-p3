"""
Series de tiempo y regresión por mínimos cuadrados · Gamer House Colima (E2)

Implementado con NumPy para que cada paso se pueda explicar en la defensa:
  * serie_diaria ............ ventas por día (los días sin venta cuentan como $0)
  * descomposicion_clasica .. tendencia + estacionalidad + residuo (modelo aditivo)
  * acf / pacf .............. autocorrelación simple y parcial (Durbin-Levinson)
  * prueba_adf .............. Dickey-Fuller aumentada con rezagos por AIC y p-valor de MacKinnon
  * matriz_diseno / ols ..... regresión lineal con la ecuación normal  β = (XᵀX)⁻¹ Xᵀy
  * metricas ................ MSE, RMSE, MAE y R²

Lo usan el notebook de E2, el tablero (v2) y las pruebas (tests/test_series.py).
Si statsmodels está instalado, el notebook compara estos resultados contra la librería.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from statistics import NormalDist

import numpy as np
import pandas as pd

DIAS_QUINCENA = (15, 16, 30, 31, 1)
MESES_CALOR = (5, 7, 8)
DIAS_ESP = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]
_NORMAL = NormalDist()


# ----------------------------------------------------------------------------- serie
def serie_diaria(df: pd.DataFrame, columna: str = "total") -> pd.Series:
    """Suma `columna` por día y rellena con 0 los días sin ventas (serie continua)."""
    fechas = pd.to_datetime(df["fecha"])
    serie = df.assign(fecha=fechas).groupby("fecha")[columna].sum()
    calendario = pd.date_range(fechas.min(), fechas.max(), freq="D")
    return serie.reindex(calendario, fill_value=0.0).astype(float).rename(columna)


# ----------------------------------------------------------------------- descomposición
@dataclass
class Descomposicion:
    observado: pd.Series
    tendencia: pd.Series
    estacional: pd.Series
    residuo: pd.Series
    periodo: int

    def efecto_por_posicion(self) -> pd.Series:
        """Efecto estacional promedio por día de la semana (solo si periodo = 7 y el índice es de fechas)."""
        return self.estacional.groupby(self.estacional.index.dayofweek).mean().rename(lambda d: DIAS_ESP[d])

    def fuerza(self) -> dict:
        """Fuerza de tendencia y estacionalidad (Hyndman): 1 − Var(resid) / Var(resid + componente)."""
        r = self.residuo.dropna()
        t = self.tendencia.loc[r.index]
        s = self.estacional.loc[r.index]
        return {
            "fuerza_tendencia": max(0.0, 1 - r.var() / (r + t).var()),
            "fuerza_estacional": max(0.0, 1 - r.var() / (r + s).var()),
        }


def media_movil_centrada(serie: pd.Series, periodo: int) -> pd.Series:
    """Media móvil centrada; para periodo par usa la media 2×m para que quede centrada."""
    if periodo % 2 == 1:
        return serie.rolling(periodo, center=True).mean()
    pesos = np.r_[0.5, np.ones(periodo - 1), 0.5] / periodo
    valores = np.convolve(serie.to_numpy(), pesos, mode="valid")
    mitad = periodo // 2
    salida = np.full(len(serie), np.nan)
    salida[mitad: mitad + len(valores)] = valores
    return pd.Series(salida, index=serie.index)


def descomposicion_clasica(serie: pd.Series, periodo: int = 7) -> Descomposicion:
    """Descomposición aditiva clásica:  y = tendencia + estacionalidad + residuo."""
    tendencia = media_movil_centrada(serie, periodo)
    sin_tendencia = serie - tendencia
    posicion = np.arange(len(serie)) % periodo
    indices = pd.Series(sin_tendencia.to_numpy()).groupby(posicion).mean()
    indices = indices - indices.mean()  # los efectos estacionales suman cero
    estacional = pd.Series(indices.to_numpy()[posicion], index=serie.index)
    residuo = serie - tendencia - estacional
    return Descomposicion(serie, tendencia, estacional, residuo, periodo)


# ------------------------------------------------------------------------- ACF / PACF
def acf(x, nlags: int = 30) -> np.ndarray:
    """Autocorrelación muestral r_k = Σ (x_t − x̄)(x_{t+k} − x̄) / Σ (x_t − x̄)²  para k = 0..nlags."""
    x = np.asarray(x, dtype=float)
    x = x[~np.isnan(x)] - np.nanmean(x)
    denom = np.dot(x, x)
    return np.array([1.0] + [np.dot(x[:-k], x[k:]) / denom for k in range(1, nlags + 1)])


def pacf(x, nlags: int = 30) -> np.ndarray:
    """Autocorrelación parcial por Yule-Walker resuelto con la recursión de Durbin-Levinson."""
    r = acf(x, nlags)
    phi = np.zeros((nlags + 1, nlags + 1))
    salida = np.zeros(nlags + 1)
    salida[0] = 1.0
    v = 1.0
    for k in range(1, nlags + 1):
        num = r[k] - np.dot(phi[k - 1, 1:k], r[1:k][::-1])
        phi[k, k] = num / v
        phi[k, 1:k] = phi[k - 1, 1:k] - phi[k, k] * phi[k - 1, 1:k][::-1]
        v *= 1 - phi[k, k] ** 2
        salida[k] = phi[k, k]
    return salida


def banda_confianza(n: int, nivel: float = 0.95) -> float:
    """Banda aproximada ±z/√n bajo la hipótesis de ruido blanco."""
    return _NORMAL.inv_cdf(0.5 + nivel / 2) / math.sqrt(n)


# -------------------------------------------------------------------------------- ADF
# Valores críticos de MacKinnon (2010) con constante:  τ = b0 + b1/T + b2/T² + b3/T³
_ADF_CRITICOS = {
    "1%": (-3.43035, -6.5393, -16.786, -79.433),
    "5%": (-2.86154, -2.8903, -4.234, -40.040),
    "10%": (-2.56677, -1.5384, -2.809, 0.0),
}
# Aproximación del p-valor de MacKinnon (1994), caso con constante y una serie
_ADF_P_CHICO = (2.1659, 1.4412, 0.038269)
_ADF_P_GRANDE = (1.7339, 0.93202, -0.12745, -0.010368)


def _p_valor_mackinnon(tau: float) -> float:
    if tau > 2.74:
        return 1.0
    if tau < -18.83:
        return 0.0
    coef = _ADF_P_CHICO if tau <= -1.61 else _ADF_P_GRANDE
    return _NORMAL.cdf(sum(c * tau ** i for i, c in enumerate(coef)))


def _ols_simple(X: np.ndarray, y: np.ndarray):
    beta = np.linalg.solve(X.T @ X, X.T @ y)
    resid = y - X @ beta
    ssr = float(resid @ resid)
    n, k = X.shape
    sigma2 = ssr / (n - k)
    se = np.sqrt(np.diag(sigma2 * np.linalg.inv(X.T @ X)))
    aic = n * (math.log(2 * math.pi) + math.log(ssr / n) + 1) + 2 * k
    return beta, se, aic


def _matriz_adf(y: np.ndarray, lags: int, inicio: int):
    dy = np.diff(y)
    filas = range(inicio, len(dy))
    X = np.column_stack(
        [np.ones(len(filas)), y[inicio: len(dy)]]
        + [dy[inicio - j: len(dy) - j] for j in range(1, lags + 1)]
    )
    return X, dy[inicio:]


@dataclass
class ResultadoADF:
    estadistico: float
    p_valor: float
    rezagos: int
    n_obs: int
    criticos: dict = field(default_factory=dict)

    @property
    def es_estacionaria(self) -> bool:
        return self.p_valor < 0.05

    def interpretar(self) -> str:
        if self.es_estacionaria:
            return (f"ADF = {self.estadistico:.3f} (p = {self.p_valor:.4f} < 0.05): se rechaza la raíz unitaria; "
                    "la serie es estacionaria.")
        return (f"ADF = {self.estadistico:.3f} (p = {self.p_valor:.4f} ≥ 0.05): no se rechaza la raíz unitaria; "
                "la serie NO es estacionaria y hay que diferenciarla.")


def prueba_adf(serie, max_rezagos: int | None = None) -> ResultadoADF:
    """
    Dickey-Fuller aumentada con constante:  Δy_t = α + γ·y_{t−1} + Σ δ_j·Δy_{t−j} + ε_t
    H0: γ = 0 (raíz unitaria, no estacionaria).  Rezagos elegidos por AIC sobre una muestra común.
    """
    y = np.asarray(pd.Series(serie).dropna(), dtype=float)
    n = len(y)
    if max_rezagos is None:
        max_rezagos = int(math.ceil(12 * (n / 100) ** 0.25))
    max_rezagos = min(max_rezagos, n // 2 - 3)

    aics = {}
    for p in range(max_rezagos + 1):
        X, dy = _matriz_adf(y, p, max_rezagos)
        aics[p] = _ols_simple(X, dy)[2]
    mejor = min(aics, key=aics.get)

    X, dy = _matriz_adf(y, mejor, mejor)
    beta, se, _ = _ols_simple(X, dy)
    tau = float(beta[1] / se[1])
    T = len(dy)
    criticos = {k: b0 + b1 / T + b2 / T ** 2 + b3 / T ** 3 for k, (b0, b1, b2, b3) in _ADF_CRITICOS.items()}
    return ResultadoADF(tau, _p_valor_mackinnon(tau), mejor, T, criticos)


# --------------------------------------------------------------------------- regresión
def matriz_diseno(fechas: pd.DatetimeIndex, inicio: pd.Timestamp | None = None) -> pd.DataFrame:
    """
    Variables explicativas de la venta diaria:
      constante, t (días desde el inicio), día de la semana (lunes = base),
      quincena (15, 16, 30, 31, 1), calor/vacaciones (mayo, julio, agosto) y aguinaldo-Reyes.
    """
    fechas = pd.DatetimeIndex(fechas)
    inicio = fechas.min() if inicio is None else inicio
    X = pd.DataFrame(index=fechas)
    X["constante"] = 1.0
    X["t_dias"] = (fechas - inicio).days.astype(float)
    for d in range(1, 7):
        X[DIAS_ESP[d].lower()] = (fechas.dayofweek == d).astype(float)
    X["quincena"] = fechas.day.isin(DIAS_QUINCENA).astype(float)
    X["calor_vacaciones"] = fechas.month.isin(MESES_CALOR).astype(float)
    X["aguinaldo_reyes"] = (((fechas.month == 12) & (fechas.day >= 10)) |
                            ((fechas.month == 1) & (fechas.day <= 6))).astype(float)
    return X


def ols(X, y) -> np.ndarray:
    """Mínimos cuadrados con la ecuación normal: (XᵀX) β = Xᵀy  →  β = (XᵀX)⁻¹ Xᵀy."""
    X = np.asarray(X, dtype=float)
    y = np.asarray(y, dtype=float)
    XtX = X.T @ X
    Xty = X.T @ y
    # solve() resuelve el sistema sin invertir explícitamente (más estable numéricamente)
    return np.linalg.solve(XtX, Xty)


def errores_estandar(X, y, beta) -> np.ndarray:
    X = np.asarray(X, dtype=float)
    resid = np.asarray(y, dtype=float) - X @ beta
    sigma2 = resid @ resid / (X.shape[0] - X.shape[1])
    return np.sqrt(np.diag(sigma2 * np.linalg.inv(X.T @ X)))


def metricas(y_real, y_pred) -> dict:
    y_real = np.asarray(y_real, dtype=float)
    y_pred = np.asarray(y_pred, dtype=float)
    e = y_real - y_pred
    mse = float(np.mean(e ** 2))
    return {
        "MSE": mse,
        "RMSE": math.sqrt(mse),
        "MAE": float(np.mean(np.abs(e))),
        "R2": float(1 - np.sum(e ** 2) / np.sum((y_real - y_real.mean()) ** 2)),
    }


def durbin_watson(resid) -> float:
    """≈2 sin autocorrelación; <2 autocorrelación positiva; >2 negativa."""
    e = np.asarray(resid, dtype=float)
    return float(np.sum(np.diff(e) ** 2) / np.sum(e ** 2))


@dataclass
class ModeloRegresion:
    columnas: list
    beta: np.ndarray
    inicio: pd.Timestamp

    def predecir(self, fechas) -> pd.Series:
        X = matriz_diseno(pd.DatetimeIndex(fechas), self.inicio)[self.columnas]
        return pd.Series(X.to_numpy() @ self.beta, index=X.index)

    def tendencia(self, fechas) -> pd.Series:
        """Línea de tendencia: constante + pendiente·t + efecto promedio de las demás variables."""
        X = matriz_diseno(pd.DatetimeIndex(fechas), self.inicio)[self.columnas]
        promedio = X.mean()
        promedio["t_dias"] = 0.0
        promedio["constante"] = 1.0
        base = float(promedio.to_numpy() @ self.beta)
        pendiente = self.beta[self.columnas.index("t_dias")]
        return pd.Series(base + pendiente * X["t_dias"].to_numpy(), index=X.index)

    def coeficientes(self) -> pd.Series:
        return pd.Series(self.beta, index=self.columnas)


def ajustar_regresion(serie: pd.Series) -> ModeloRegresion:
    X = matriz_diseno(serie.index)
    return ModeloRegresion(list(X.columns), ols(X, serie.to_numpy()), serie.index.min())
