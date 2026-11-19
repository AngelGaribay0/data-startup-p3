import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

pytest.importorskip("scipy")
sys.path.append(str(Path(__file__).resolve().parent.parent / "services" / "modelos"))
from sarima import SARIMA, buscar_orden  # noqa: E402
from scipy.signal import lfilter  # noqa: E402

rng = np.random.default_rng(7)


def simular(A, M, n=3000, media=100.0, sigma=1.0):
    e = rng.normal(scale=sigma, size=n + 200)
    u = lfilter(M, A, e)[200:]
    idx = pd.date_range("2020-01-01", periods=n, freq="D")
    return pd.Series(media + u, index=idx), pd.DataFrame({"constante": 1.0}, index=idx)


def test_recupera_un_arma_1_1():
    y, X = simular(A=[1, -0.6], M=[1, 0.3])
    m = SARIMA(1, 1, 0, 0).ajustar(y, X)
    assert abs(m.phi[0] - 0.6) < 0.06 and abs(m.theta[0] - 0.3) < 0.07
    assert abs(m.beta[0] - 100) < 0.3 and abs(m.sigma2 - 1) < 0.08


def test_recupera_ar_estacional_semanal():
    A = np.convolve([1, -0.3], [1, 0, 0, 0, 0, 0, 0, -0.5])
    y, X = simular(A=A, M=[1])
    m = SARIMA(1, 0, 1, 0, 7).ajustar(y, X)
    assert abs(m.phi[0] - 0.3) < 0.05 and abs(m.Phi[0] - 0.5) < 0.05


def test_aic_prefiere_el_orden_verdadero():
    A = np.convolve([1, -0.3], [1, 0, 0, 0, 0, 0, 0, -0.5])
    y, X = simular(A=A, M=[1], n=1500)
    tabla = buscar_orden(y, X, ["constante"], p_max=1, q_max=1, P_max=1, Q_max=1)
    mejor = tabla.iloc[0]
    assert (mejor.p, mejor.P) == (1, 1)


def test_pesos_psi_de_un_ar1():
    m = SARIMA(1, 0, 0, 0)
    m.phi = np.array([0.5])
    assert np.allclose(m.psi(4), [1, 0.5, 0.25, 0.125])


def test_pronostico_ar1_converge_a_la_media_y_la_banda_crece():
    y, X = simular(A=[1, -0.7], M=[1], n=2000, media=50)
    m = SARIMA(1, 0, 0, 0).ajustar(y, X)
    fut_idx = pd.date_range(y.index[-1] + pd.Timedelta(days=1), periods=60, freq="D")
    pr = m.pronosticar(y, X, pd.DataFrame({"constante": 1.0}, index=fut_idx))
    ancho = pr["limite_superior"] - pr["limite_inferior"]
    assert ancho.is_monotonic_increasing
    assert abs(pr["pronostico"].iloc[-1] - m.beta[0]) < 0.05
    # el primer paso coincide con la fórmula AR(1): μ + φ (y_n − μ)
    esperado = m.beta[0] + m.phi[0] * (y.iloc[-1] - m.beta[0])
    assert abs(pr["pronostico"].iloc[0] - esperado) < 1e-9


def test_intervalo_95_cubre_cerca_del_95():
    y, X = simular(A=[1, -0.5], M=[1], n=4000, media=0)
    m = SARIMA(1, 0, 0, 0).ajustar(y.iloc[:2000], X.iloc[:2000])
    cubre = 0
    for t in range(2000, 3990, 10):
        pr = m.pronosticar(y.iloc[:t], X.iloc[:t], X.iloc[t:t + 1])
        cubre += int(pr["limite_inferior"].iloc[0] <= y.iloc[t] <= pr["limite_superior"].iloc[0])
    assert 0.90 <= cubre / 199 <= 0.99


def test_serializacion_ida_y_vuelta():
    y, X = simular(A=[1, -0.4], M=[1, 0.2], n=800)
    m = SARIMA(1, 1, 0, 0).ajustar(y, X)
    copia = SARIMA.desde_dict(m.a_dict())
    fut = pd.DataFrame({"constante": 1.0}, index=pd.date_range("2030-01-01", periods=5, freq="D"))
    pd.testing.assert_frame_equal(m.pronosticar(y, X, fut), copia.pronosticar(y, X, fut))


def test_intervalo_de_la_suma_cubre_cerca_del_95():
    y, X = simular(A=[1, -0.5], M=[1], n=6000, media=100)  # media alta: el límite inferior no se recorta en 0
    m = SARIMA(1, 0, 0, 0).ajustar(y.iloc[:2000], X.iloc[:2000])
    cubre, n = 0, 0
    for t in range(2000, 5990, 14):
        pr = m.pronosticar(y.iloc[:t], X.iloc[:t], X.iloc[t:t + 7])
        r = m.intervalo_suma(pr)
        real = y.iloc[t:t + 7].sum()
        cubre += int(r["limite_inferior"] <= real <= r["limite_superior"])
        n += 1
    assert 0.90 <= cubre / n <= 0.99
