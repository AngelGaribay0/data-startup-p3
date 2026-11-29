"""E4: backtesting walk-forward (sin fugas de futuro) y cadena de Markov del inventario."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "services" / "modelos"))
from backtesting import (INGENUO, backtest, escala_mase, ingenuo_estacional, media_estacional,  # noqa: E402
                         metricas_bt, origenes_walk_forward, resumen)
from markov import (ESTADOS, dias_esperados_hasta, distribucion_n_pasos, estacionaria, estimar_matriz,  # noqa: E402
                    simular_inventario)


def serie(n=420, semilla=0):
    rng = np.random.default_rng(semilla)
    fechas = pd.date_range("2025-01-01", periods=n, freq="D")
    patron = np.array([1, 0.8, 0.9, 1.0, 1.3, 1.8, 1.1])
    return pd.Series(2000 * patron[fechas.dayofweek] + rng.normal(0, 150, n), index=fechas)


def test_origenes_avanzan_de_h_en_h_y_no_se_salen():
    o = origenes_walk_forward(500, h=7, semanas=10, minimo_entrenamiento=100)
    assert o == list(range(430, 494, 7)) and o[-1] + 7 <= 500


def test_el_pronosticador_nunca_ve_el_futuro():
    y = serie()
    vistos = []

    def espia(hist, fechas):
        vistos.append((hist.index.max(), fechas.min()))
        return np.zeros(len(fechas))
    backtest(y, {"espia": espia}, h=7, semanas=5, minimo_entrenamiento=200)
    assert all(ultimo < primero for ultimo, primero in vistos)       # el historial termina antes del pronóstico
    assert len(vistos) == 5


def test_ingenuo_estacional_repite_la_semana_pasada():
    y = serie()
    fechas = pd.date_range(y.index[-1] + pd.Timedelta(days=1), periods=10)
    p = ingenuo_estacional(y, fechas)
    assert np.allclose(p[:7], y.iloc[-7:]) and np.allclose(p[7:], y.iloc[-7:-4])


def test_media_estacional_usa_el_mismo_dia():
    y = serie()
    fechas = pd.date_range(y.index[-1] + pd.Timedelta(days=1), periods=7)
    p = media_estacional(4)(y, fechas)
    lunes = y.iloc[-28:][y.iloc[-28:].index.dayofweek == 0].mean()
    assert np.isclose(p[list(fechas.dayofweek).index(0)], lunes)


def test_mase_del_ingenuo_en_muestra_es_uno():
    y = serie()
    escala = escala_mase(y)
    m = metricas_bt(y.iloc[7:], y.iloc[:-7].to_numpy(), escala)
    assert np.isclose(m["MASE"], 1.0)


def test_resumen_compara_contra_el_ingenuo():
    y = serie()
    det, pts = backtest(y, {INGENUO: ingenuo_estacional, "media": media_estacional(4)}, h=7, semanas=8,
                        minimo_entrenamiento=200)
    tabla = resumen(det)
    assert set(tabla.index) == {INGENUO, "media"} and np.isclose(tabla.loc[INGENUO, "mejora_MAE_vs_ingenuo"], 0)
    assert len(pts) == 2 * 8 * 7


# ------------------------------------------------------------------------------ Markov
def test_inventario_respeta_la_politica():
    demanda = pd.Series([3, 3, 3, 3, 3, 3, 0, 0], index=pd.date_range("2026-01-01", periods=8))
    sim = simular_inventario(demanda, s=3, S=10, L=2)
    assert sim["stock_cierre"].iloc[0] == 7 and sim["stock_cierre"].iloc[1] == 4
    assert sim["pedido"].iloc[2] == 9                       # queda 1 ≤ s: pide hasta 10
    assert sim["perdidas"].iloc[3] == 2                     # solo había 1 pieza; el pedido llega al día 5
    assert sim["stock_cierre"].iloc[4] == 6
    assert (sim["vendidas"] + sim["perdidas"] == sim["demanda"]).all()


def test_matriz_estimada_es_estocastica_y_cuenta_transiciones():
    estados = pd.Series(["Suficiente", "Suficiente", "Bajo", "Agotado", "Suficiente", "Bajo", "Bajo"])
    P, conteos = estimar_matriz(estados)
    assert list(P.index) == ESTADOS and np.allclose(P.sum(axis=1), 1)
    assert conteos.loc["Bajo", "Agotado"] == 1 and conteos.to_numpy().sum() == 6
    assert np.isclose(P.loc["Suficiente", "Bajo"], 2 / 3)


def test_n_pasos_y_largo_plazo_coinciden():
    P = pd.DataFrame([[0.8, 0.15, 0.05], [0.5, 0.4, 0.1], [0.7, 0.1, 0.2]], index=ESTADOS, columns=ESTADOS)
    pi = estacionaria(P)
    assert np.allclose(pi @ P.to_numpy(), pi) and np.isclose(pi.sum(), 1)
    lejos = distribucion_n_pasos(P, "Agotado", 200).iloc[-1]
    assert np.allclose(lejos, pi, atol=1e-9)
    assert (dias_esperados_hasta(P) > 1).all()


def test_red_recurrente_pronostica_h_dias():
    pytest.importorskip("torch")
    from recurrente import RedRecurrente
    y = serie(200)
    red = RedRecurrente(tipo="GRU", epocas=20, paciencia=5).ajustar(y)
    fechas = pd.date_range(y.index[-1] + pd.Timedelta(days=1), periods=7)
    p = red.pronosticar(y, fechas)
    assert p.shape == (7,) and np.isfinite(p).all()
    assert abs(p.mean() - y.mean()) < 3 * y.std()          # en la escala de la venta, no estandarizada
