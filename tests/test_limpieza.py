import sys
from pathlib import Path

import numpy as np
import pandas as pd

# Agregar la ruta de los servicios para importar el módulo
sys.path.append(str(Path(__file__).resolve().parent.parent / "services" / "worker"))
from limpieza import CATALOGO, COSTO_HORA_TALLER, UMBRAL_ATIPICO, limpiar_datos_ventas  # noqa: E402

JOYSTICK = "Cambio Joystick Drift Control"
HDMI = "Reemplazo Puerto HDMI Consola"


def fila(producto=JOYSTICK, fecha="2026-09-01", unidades=2, total=None, ticket="GH-00001"):
    """Construye un ticket con el esquema de ventas_gamer_house usando el catálogo del local."""
    nombre_oficial = " ".join(producto.split()).casefold()
    oficial = next(p for p in CATALOGO if p.casefold() == nombre_oficial)
    cat, plat, cond, precio, costo, hxu = CATALOGO[oficial]
    u = 0 if unidades is None or pd.isna(unidades) else unidades
    horas = round(abs(u) * hxu, 1)
    return {
        "id_ticket": ticket, "fecha": fecha, "hora": "17:30", "producto": producto, "categoria": cat, "plataforma": plat, "condicion": cond,
        "unidades": unidades, "precio_unitario": precio, "costo_unitario": costo,
        "horas_taller": horas, "dias_en_vitrina": 1, "canal_contacto": "Mostrador Local",
        "metodo_pago": "Efectivo", "calificacion_cliente": 4.7,
        "total": u * precio if total is None else total,
        "ganancia_neta_mxn": u * (precio - costo) - horas * COSTO_HORA_TALLER,
    }


def test_elimina_duplicados():
    df = pd.DataFrame([fila(), fila()])
    df_clean, reporte = limpiar_datos_ventas(df)
    assert len(df_clean) == 1
    assert reporte["duplicados_eliminados"] == 1


def test_imputa_nulos_con_mediana_del_producto():
    df = pd.DataFrame([fila(fecha="2026-09-01", unidades=1, ticket="GH-00001"),
                       fila(fecha="2026-09-02", unidades=3, ticket="GH-00002"),
                       fila(fecha="2026-09-03", unidades=np.nan, ticket="GH-00003")])
    df_clean, reporte = limpiar_datos_ventas(df)
    assert reporte["nulos_imputados"] == 1
    assert df_clean["unidades"].notna().all()
    assert df_clean.loc[df_clean["id_ticket"] == "GH-00003", "unidades"].iloc[0] == 2


def test_corrige_negativos_y_atipicos_999():
    df = pd.DataFrame([fila(unidades=-1, ticket="GH-00001"), fila(unidades=999, ticket="GH-00002"),
                       fila(unidades=1, ticket="GH-00003")])
    df_clean, reporte = limpiar_datos_ventas(df)
    assert (df_clean["unidades"] >= 0).all()
    assert (df_clean["unidades"] < UMBRAL_ATIPICO).all()
    assert reporte["negativos_corregidos"] == 1
    assert reporte["atipicos_corregidos"] == 1


def test_normaliza_formato_al_nombre_oficial():
    df = pd.DataFrame([fila(producto="  cambio joystick  DRIFT control ")])
    df_clean, reporte = limpiar_datos_ventas(df)
    assert df_clean["producto"].iloc[0] == JOYSTICK
    assert reporte["formato_normalizado"] == 1


def test_recalcula_total_horas_y_ganancia():
    df = pd.DataFrame([fila(producto=HDMI, unidades=2, total=999.0)])
    df_clean, reporte = limpiar_datos_ventas(df)
    r = df_clean.iloc[0]
    assert reporte["totales_inconsistentes"] == 1
    assert r["total"] == 2 * 850
    assert r["horas_taller"] == 4.4
    assert r["ganancia_neta_mxn"] == 2 * (850 - 160) - 4.4 * COSTO_HORA_TALLER  # 1050


def test_muestra_del_repositorio_ya_esta_limpia():
    muestra = Path(__file__).resolve().parent.parent / "data" / "sample" / "muestra_gamer_house_100.csv"
    df = pd.read_csv(muestra)
    df_clean, reporte = limpiar_datos_ventas(df)
    assert reporte["duplicados_eliminados"] == 0
    assert reporte["totales_inconsistentes"] == 0
    assert np.allclose(df_clean["ganancia_neta_mxn"].sum(), df["ganancia_neta_mxn"].sum())
