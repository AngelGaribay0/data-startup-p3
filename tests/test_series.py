import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.append(str(Path(__file__).resolve().parent.parent / "services" / "modelos"))
from series import (  # noqa: E402
    acf, ajustar_regresion, descomposicion_clasica, matriz_diseno, metricas, ols, pacf,
    prueba_adf, serie_diaria, _p_valor_mackinnon,
)

rng = np.random.default_rng(0)


def test_ols_coincide_con_minimos_cuadrados_de_numpy():
    X = np.column_stack([np.ones(200), rng.normal(size=(200, 3))])
    y = X @ np.array([5.0, 2.0, -1.0, 0.5]) + rng.normal(scale=0.1, size=200)
    beta = ols(X, y)
    esperado, *_ = np.linalg.lstsq(X, y, rcond=None)
    assert np.allclose(beta, esperado)
    assert np.allclose(beta, [5.0, 2.0, -1.0, 0.5], atol=0.05)


def test_metricas_basicas():
    m = metricas([1, 2, 3, 4], [1, 2, 3, 5])
    assert m["MSE"] == 0.25 and m["MAE"] == 0.25 and m["RMSE"] == 0.5
    assert round(m["R2"], 3) == 0.8


def test_acf_y_pacf_de_un_ar1():
    x = np.zeros(5000)
    for t in range(1, 5000):
        x[t] = 0.7 * x[t - 1] + rng.normal()
    r = acf(x, 5)
    p = pacf(x, 5)
    assert r[0] == 1.0 and abs(r[1] - 0.7) < 0.05 and abs(r[2] - 0.49) < 0.06
    assert abs(p[1] - 0.7) < 0.05 and abs(p[2]) < 0.05  # en un AR(1) la PACF se corta después del rezago 1


def test_adf_distingue_ruido_blanco_de_caminata_aleatoria():
    ruido = rng.normal(size=600)
    caminata = np.cumsum(rng.normal(size=600))
    assert prueba_adf(ruido).p_valor < 0.01
    assert prueba_adf(caminata).p_valor > 0.10


def test_p_valor_mackinnon_en_los_valores_criticos():
    assert abs(_p_valor_mackinnon(-2.86) - 0.05) < 0.003
    assert abs(_p_valor_mackinnon(-3.43) - 0.01) < 0.002


def test_descomposicion_reconstruye_la_serie():
    idx = pd.date_range("2025-01-01", periods=140, freq="D")
    patron = np.tile([0, -1, 0, 1, 3, 5, 2], 20)
    y = pd.Series(100 + 0.5 * np.arange(140) + patron, index=idx, dtype=float)
    d = descomposicion_clasica(y, 7)
    reconstruida = (d.tendencia + d.estacional + d.residuo).dropna()
    assert np.allclose(reconstruida, y.loc[reconstruida.index])
    assert abs(d.estacional.iloc[:7].sum()) < 1e-9
    assert d.residuo.dropna().abs().max() < 1e-9  # serie sin ruido: el residuo es cero


def test_serie_diaria_rellena_dias_sin_venta():
    df = pd.DataFrame({"fecha": ["2026-01-01", "2026-01-01", "2026-01-03"], "total": [100.0, 50.0, 30.0]})
    s = serie_diaria(df)
    assert list(s) == [150.0, 0.0, 30.0]


def test_regresion_recupera_tendencia_y_quincena():
    idx = pd.date_range("2025-01-01", "2026-09-30", freq="D")
    X = matriz_diseno(idx)
    verdadero = np.zeros(X.shape[1])
    verdadero[list(X.columns).index("constante")] = 2000
    verdadero[list(X.columns).index("t_dias")] = 1.5
    verdadero[list(X.columns).index("quincena")] = 900
    y = pd.Series(X.to_numpy() @ verdadero + rng.normal(scale=50, size=len(idx)), index=idx)
    modelo = ajustar_regresion(y)
    c = modelo.coeficientes()
    assert abs(c["t_dias"] - 1.5) < 0.1 and abs(c["quincena"] - 900) < 30
    assert np.allclose(np.diff(modelo.tendencia(idx)), c["t_dias"])
