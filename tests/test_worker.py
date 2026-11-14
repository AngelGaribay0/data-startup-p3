import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.append(str(Path(__file__).resolve().parent.parent / "services" / "worker"))
sys.path.append(str(Path(__file__).resolve().parent))
from procesamiento import armar_reporte, combinar, leer_acumulado, limpiar_corte  # noqa: E402
from test_limpieza import fila  # noqa: E402


def corte(*filas):
    return pd.DataFrame(list(filas))


def test_corte_nuevo_se_suma_al_historico_sin_duplicar():
    historico, _ = limpiar_corte(corte(fila(ticket="GH-00001"), fila(ticket="GH-00002")))
    nuevo, _ = limpiar_corte(corte(fila(ticket="GH-00002", unidades=3), fila(ticket="GH-00003")))
    total = combinar(historico, nuevo)
    assert list(total["id_ticket"]) == ["GH-00001", "GH-00002", "GH-00003"]
    assert total.loc[total["id_ticket"] == "GH-00002", "unidades"].iloc[0] == 3  # gana la versión más reciente


def test_reenviar_el_mismo_corte_es_idempotente():
    nuevo, _ = limpiar_corte(corte(fila(ticket="GH-00010"), fila(ticket="GH-00011")))
    una_vez = combinar(None, nuevo)
    dos_veces = combinar(una_vez, nuevo)
    pd.testing.assert_frame_equal(una_vez, dos_veces)


def test_producto_fuera_de_catalogo_se_aparta_y_se_reporta():
    raro = fila(ticket="GH-00020")
    raro["producto"] = "Reparacion De Laptop"
    limpio, reporte = limpiar_corte(corte(fila(ticket="GH-00021"), raro))
    assert list(limpio["id_ticket"]) == ["GH-00021"]
    assert reporte["productos_desconocidos"] == 1 and reporte["registros_clean"] == 1


def test_corte_con_errores_de_mostrador_queda_limpio():
    sucio = corte(fila(ticket="GH-00030", unidades=np.nan), fila(ticket="GH-00031", unidades=-1),
                  fila(producto="  cambio JOYSTICK drift control", ticket="GH-00032"))
    limpio, reporte = limpiar_corte(sucio)
    assert (limpio["unidades"] >= 0).all() and limpio["unidades"].notna().all()
    assert reporte["nulos_imputados"] == 1 and reporte["negativos_corregidos"] == 1
    assert reporte["formato_normalizado"] == 1


def test_reporte_acumula_cargas_y_acepta_formato_de_e1():
    e1 = {"registros_raw": 2899, "duplicados_eliminados": 30, "registros_clean": 2869}
    rep = armar_reporte({"registros_raw": 6, "duplicados_eliminados": 1}, leer_acumulado(e1), 2874, "corte.csv")
    assert rep["acumulado"]["registros_raw"] == 2905
    assert rep["acumulado"]["duplicados_eliminados"] == 31
    assert rep["acumulado"]["registros_clean"] == 2874
    assert rep["ultima_carga"]["archivo"] == "corte.csv"
    assert leer_acumulado(rep) == rep["acumulado"]
