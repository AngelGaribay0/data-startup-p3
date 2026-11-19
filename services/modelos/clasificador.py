"""
Clasificador de días de alta demanda · Gamer House Colima (E3)

Pregunta de negocio (E0): ¿el próximo día será de "alta demanda / saturación de taller"
para reforzar stock y turno en mostrador?

Variable objetivo:  dia_alta_demanda = 1 si la venta del día supera el percentil 75
                    de la venta diaria del periodo de ENTRENAMIENTO (el umbral no ve el futuro).

Variables (todas conocidas la noche anterior, sin fuga de información):
  calendario: día de la semana, quincena, días que faltan para la quincena, calor/vacaciones, aguinaldo
  rezagos:    venta de ayer, venta del mismo día la semana pasada, promedio de los últimos 7 y 28 días
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from series import DIAS_QUINCENA, MESES_CALOR

CARACTERISTICAS = [
    "martes", "miercoles", "jueves", "viernes", "sabado", "domingo",
    "quincena", "dias_para_quincena", "calor_vacaciones", "aguinaldo_reyes",
    "venta_ayer", "venta_hace_7", "media_7", "media_28",
]


def dias_para_quincena(fechas: pd.DatetimeIndex) -> np.ndarray:
    """Días que faltan para el siguiente día de pago (15 o fin de mes); 0 si hoy es día de quincena."""
    salida = []
    for f in pd.DatetimeIndex(fechas):
        if f.day in DIAS_QUINCENA:
            salida.append(0)
        elif f.day < 15:
            salida.append(15 - f.day)
        else:
            salida.append(f.days_in_month - f.day)
    return np.array(salida, dtype=float)


def construir_caracteristicas(serie: pd.Series) -> pd.DataFrame:
    """Una fila por día de la serie (la primera de cada fila usa solo datos de días anteriores)."""
    f = pd.DatetimeIndex(serie.index)
    X = pd.DataFrame(index=f)
    for i, nombre in enumerate(["martes", "miercoles", "jueves", "viernes", "sabado", "domingo"], start=1):
        X[nombre] = (f.dayofweek == i).astype(float)
    X["quincena"] = f.day.isin(DIAS_QUINCENA).astype(float)
    X["dias_para_quincena"] = dias_para_quincena(f)
    X["calor_vacaciones"] = f.month.isin(MESES_CALOR).astype(float)
    X["aguinaldo_reyes"] = (((f.month == 12) & (f.day >= 10)) | ((f.month == 1) & (f.day <= 6))).astype(float)
    pasada = serie.shift(1)  # todo lo que sigue usa solo días anteriores
    X["venta_ayer"] = pasada
    X["venta_hace_7"] = serie.shift(7)
    X["media_7"] = pasada.rolling(7).mean()
    X["media_28"] = pasada.rolling(28).mean()
    return X[CARACTERISTICAS]


def etiquetas(serie: pd.Series, umbral: float) -> pd.Series:
    return (serie > umbral).astype(int).rename("dia_alta_demanda")


def caracteristicas_futuras(historia: pd.Series, pronostico: pd.Series) -> pd.DataFrame:
    """
    Características para días futuros: para mañana los rezagos son reales; para días más lejanos
    los rezagos que aún no existen se llenan con el pronóstico del SARIMA.
    """
    extendida = pd.concat([historia, pronostico])
    return construir_caracteristicas(extendida).loc[pronostico.index]
