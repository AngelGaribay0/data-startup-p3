import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.append(str(Path(__file__).resolve().parent.parent / "services" / "modelos"))
from clasificador import (caracteristicas_futuras, construir_caracteristicas,  # noqa: E402
                          dias_para_quincena, etiquetas)

IDX = pd.date_range("2026-01-01", periods=60, freq="D")
SERIE = pd.Series(np.arange(60, dtype=float) * 10, index=IDX)


def test_no_hay_fuga_de_informacion():
    """Cambiar la venta de un día no puede cambiar las características de ese mismo día."""
    X = construir_caracteristicas(SERIE)
    alterada = SERIE.copy()
    alterada.iloc[40] = 99999
    X2 = construir_caracteristicas(alterada)
    pd.testing.assert_series_equal(X.iloc[40], X2.iloc[40])
    assert X2.iloc[41]["venta_ayer"] == 99999


def test_rezagos_correctos():
    X = construir_caracteristicas(SERIE)
    fila = X.iloc[30]
    assert fila["venta_ayer"] == SERIE.iloc[29]
    assert fila["venta_hace_7"] == SERIE.iloc[23]
    assert fila["media_7"] == SERIE.iloc[23:30].mean()
    assert fila["media_28"] == SERIE.iloc[2:30].mean()


def test_dias_para_quincena():
    f = pd.to_datetime(["2026-02-10", "2026-02-15", "2026-02-20", "2026-02-28", "2026-03-01"])
    assert list(dias_para_quincena(f)) == [5, 0, 8, 0, 0]


def test_etiquetas_por_umbral():
    assert list(etiquetas(pd.Series([100.0, 300.0, 500.0]), 300)) == [0, 0, 1]


def test_caracteristicas_futuras_usan_el_pronostico():
    futuro_idx = pd.date_range(IDX[-1] + pd.Timedelta(days=1), periods=3, freq="D")
    pronostico = pd.Series([1000.0, 2000.0, 3000.0], index=futuro_idx)
    X = caracteristicas_futuras(SERIE, pronostico)
    assert X.iloc[0]["venta_ayer"] == SERIE.iloc[-1]   # mañana: rezago real
    assert X.iloc[2]["venta_ayer"] == 2000.0           # pasado mañana: rezago pronosticado
