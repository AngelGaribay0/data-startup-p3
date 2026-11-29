"""
E4 · Backtesting walk-forward del pronóstico de venta diaria.

En cada origen se entrena SOLO con los días anteriores, se pronostican los h días siguientes y la ventana avanza
h días (ventana creciente). Nunca se revuelve el orden del tiempo: el modelo no ve el futuro que va a pronosticar.

Métricas (iguales para todos los modelos):
  * MAE y RMSE en pesos.
  * MASE: MAE dividido entre el MAE del ingenuo estacional dentro de la muestra de entrenamiento (< 1 = mejor
    que "el próximo lunes vendo lo mismo que el lunes pasado").
  * WAPE: error absoluto total / venta total (la venta diaria tiene días en $0, por eso no se usa MAPE).
  * Sesgo: promedio de (pronóstico - real); positivo = el modelo sobreestima.
"""
from __future__ import annotations

from typing import Callable

import numpy as np
import pandas as pd
from scipy.stats import binomtest

from sarima import SARIMA
from series import matriz_diseno

Pronosticador = Callable[[pd.Series, pd.DatetimeIndex], np.ndarray]
INGENUO = "Ingenuo estacional (semana pasada)"


# ------------------------------------------------------------------------------ orígenes
def origenes_walk_forward(n: int, h: int = 7, semanas: int = 26, minimo_entrenamiento: int = 365) -> list[int]:
    """Índices de origen: el último bloque de `semanas` pronósticos de h días, sin pasarse del final."""
    primero = max(minimo_entrenamiento, n - semanas * h)
    return list(range(primero, n - h + 1, h))


# ----------------------------------------------------------------------------- métricas
def escala_mase(y_entrenamiento: pd.Series, s: int = 7) -> float:
    y = np.asarray(y_entrenamiento, dtype=float)
    return float(np.mean(np.abs(y[s:] - y[:-s])))


def metricas_bt(y_real, y_pred, escala: float) -> dict:
    y_real, y_pred = np.asarray(y_real, float), np.asarray(y_pred, float)
    e = y_pred - y_real
    mae = float(np.mean(np.abs(e)))
    return {"MAE": mae, "RMSE": float(np.sqrt(np.mean(e ** 2))), "MASE": mae / escala if escala > 0 else np.nan,
            "WAPE": float(np.sum(np.abs(e)) / max(np.sum(np.abs(y_real)), 1e-9)), "sesgo": float(np.mean(e))}


# ------------------------------------------------------------------------- pronosticadores
def ingenuo_estacional(y: pd.Series, fechas: pd.DatetimeIndex) -> np.ndarray:
    """'El próximo lunes vendo lo mismo que el lunes pasado'."""
    return np.resize(y.iloc[-7:].to_numpy(dtype=float), len(fechas))


def media_estacional(semanas: int = 4) -> Pronosticador:
    """Promedio de las últimas `semanas` ventas del mismo día de la semana."""
    def pronosticar(y: pd.Series, fechas: pd.DatetimeIndex) -> np.ndarray:
        ultimos = y.iloc[-7 * semanas:]
        por_dia = ultimos.groupby(ultimos.index.dayofweek).mean()
        return np.array([por_dia.get(f.dayofweek, ultimos.mean()) for f in fechas], dtype=float)
    return pronosticar


def sarima_fijo(p: int, q: int, P: int, Q: int, columnas) -> Pronosticador:
    """Orden fijo (el elegido por AIC en E3); los coeficientes se reestiman en cada origen solo con el pasado."""
    columnas = list(columnas)

    def pronosticar(y: pd.Series, fechas: pd.DatetimeIndex) -> np.ndarray:
        X = matriz_diseno(y.index)
        X_fut = matriz_diseno(fechas, inicio=y.index.min())
        modelo = SARIMA(p, q, P, Q, 7, columnas).ajustar(y, X)
        return modelo.pronosticar(y, X, X_fut)["pronostico"].to_numpy(dtype=float)
    return pronosticar


# ----------------------------------------------------------------------------- backtest
def backtest(y: pd.Series, modelos: dict[str, Pronosticador], h: int = 7, semanas: int = 26,
             minimo_entrenamiento: int = 365, al_avanzar: Callable[[int, int], None] | None = None):
    """
    Devuelve (detalle, pronosticos):
      detalle     = una fila por (origen, modelo) con sus métricas.
      pronosticos = una fila por (fecha, modelo) con real y pronóstico, para graficar.
    """
    y = y.asfreq("D").fillna(0.0)
    origenes = origenes_walk_forward(len(y), h, semanas, minimo_entrenamiento)
    filas, puntos = [], []
    for k, o in enumerate(origenes):
        entrenamiento, prueba = y.iloc[:o], y.iloc[o:o + h]
        escala = escala_mase(entrenamiento)
        for nombre, f in modelos.items():
            pred = np.maximum(np.asarray(f(entrenamiento, prueba.index), dtype=float), 0.0)  # no hay ventas negativas
            filas.append({"origen": prueba.index[0], "modelo": nombre, **metricas_bt(prueba, pred, escala)})
            puntos += [{"fecha": d, "modelo": nombre, "real": r, "pronostico": p}
                       for d, r, p in zip(prueba.index, prueba.to_numpy(), pred)]
        if al_avanzar:
            al_avanzar(k + 1, len(origenes))
    return pd.DataFrame(filas), pd.DataFrame(puntos)


def resumen(detalle: pd.DataFrame, referencia: str = INGENUO) -> pd.DataFrame:
    """Promedio por modelo, mejora contra la referencia y cuántas semanas le gana (prueba del signo)."""
    tabla = detalle.groupby("modelo")[["MAE", "RMSE", "MASE", "WAPE", "sesgo"]].mean()
    ref = detalle[detalle["modelo"] == referencia].set_index("origen")["MAE"]
    extra = []
    for m in tabla.index:
        mae = detalle[detalle["modelo"] == m].set_index("origen")["MAE"]
        gana = int((mae < ref).sum())
        n = int(len(ref))
        p = binomtest(gana, n, 0.5, alternative="greater").pvalue if m != referencia else np.nan
        extra.append({"modelo": m, "semanas_que_gana_al_ingenuo": f"{gana}/{n}" if m != referencia else "—",
                      "p_valor_signo": p,
                      "mejora_MAE_vs_ingenuo": 1 - tabla.loc[m, "MAE"] / tabla.loc[referencia, "MAE"]})
    tabla = tabla.join(pd.DataFrame(extra).set_index("modelo"))
    return tabla.sort_values("MAE")
