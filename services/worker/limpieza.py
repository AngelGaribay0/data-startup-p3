"""
Módulo de limpieza automática · Gamer House Colima
Cada registro es una venta u orden de reparación (un ticket). Corrige los 5 tipos de error de captura de mostrador (duplicados, faltantes,
negativos, atípicos 999 y formato de texto) y recalcula las columnas derivadas
(`horas_taller`, `total` y `ganancia_neta_mxn`) a partir del catálogo del local.

Lo usan: el worker (services/worker/worker.py), el generador de datos
(generar_ventas.py), el notebook de EDA y las pruebas unitarias (tests/).
"""
import numpy as np
import pandas as pd

# Costo de la hora de mesa de trabajo (insumos, desgaste y luz) en MXN
COSTO_HORA_TALLER = 75.0

# Unidades imposibles en un solo ticket de un local de 1 a 4 empleados (p. ej. el 999 de captura)
UMBRAL_ATIPICO = 50

# Catálogo oficial: producto -> (categoria, plataforma, condicion, precio, costo, horas por unidad)
CATALOGO = {
    "Cambio Joystick Drift Control":               ("Reparación", "Multiplataforma", "Servicio Taller", 280.0, 65.0, 0.8),
    "Mantenimiento + Pasta Termica Consola":       ("Reparación", "Multiplataforma", "Servicio Taller", 350.0, 55.0, 1.2),
    "Mantenimiento + Metal Liquido PS5":           ("Reparación", "Sony", "Servicio Taller", 580.0, 130.0, 1.6),
    "Reemplazo Puerto HDMI Consola":               ("Reparación", "Multiplataforma", "Servicio Taller", 850.0, 160.0, 2.2),
    "Cambio Centro de Carga USB-C Switch":         ("Reparación", "Nintendo", "Servicio Taller", 520.0, 110.0, 1.8),
    "Videojuego Seminuevo Switch (First Party)":   ("Videojuego", "Nintendo", "Seminuevo", 750.0, 480.0, 0.1),
    "Videojuego Seminuevo PS4/Xbox (Tier A)":      ("Videojuego", "Multiplataforma", "Seminuevo", 420.0, 210.0, 0.1),
    "Videojuego Estreno Fisico Sellado":           ("Videojuego", "Multiplataforma", "Nuevo", 1180.0, 820.0, 0.0),
    "Control Reacondicionado Original PS4/Xbox":   ("Accesorio", "Multiplataforma", "Seminuevo", 680.0, 380.0, 0.5),
    "Cable HDMI 2.1 / USB-C + Mica Templada":      ("Accesorio", "Multiplataforma", "Nuevo", 180.0, 55.0, 0.0),
    "Diadema Gamer Economica con Microfono":       ("Accesorio", "Multiplataforma", "Nuevo", 380.0, 180.0, 0.0),
    "Consola Seminueva Reacondicionada (PS4/Switch/Series S)": ("Consola", "Multiplataforma", "Seminuevo", 3350.0, 2200.0, 1.5),
}

COLUMNAS = [
    "id_ticket", "fecha", "hora", "producto", "categoria", "plataforma", "condicion", "unidades",
    "precio_unitario", "costo_unitario", "horas_taller", "dias_en_vitrina",
    "canal_contacto", "metodo_pago", "calificacion_cliente", "total", "ganancia_neta_mxn",
]

# Llave sin mayúsculas ni espacios extra -> nombre oficial
_NOMBRES = {" ".join(p.split()).casefold(): p for p in CATALOGO}


def normalizar_producto(nombre):
    """Devuelve el nombre oficial del catálogo ('  cambio JOYSTICK drift control ' -> 'Cambio Joystick Drift Control')."""
    if pd.isna(nombre):
        return nombre
    llave = " ".join(str(nombre).split()).casefold()
    return _NOMBRES.get(llave, " ".join(str(nombre).split()))


def horas_por_unidad(producto):
    return CATALOGO.get(producto, (None,) * 6)[5]


def calcular_derivadas(df: pd.DataFrame) -> pd.DataFrame:
    """Recalcula horas_taller, total y ganancia_neta_mxn con la lógica del negocio."""
    df = df.copy()
    hxu = df["producto"].map(horas_por_unidad)
    df["horas_taller"] = np.where(hxu.notna(), (df["unidades"] * hxu).round(1), df["horas_taller"])
    df["total"] = (df["unidades"] * df["precio_unitario"]).round(2)
    df["ganancia_neta_mxn"] = (
        df["unidades"] * (df["precio_unitario"] - df["costo_unitario"])
        - df["horas_taller"] * COSTO_HORA_TALLER
    ).round(2)
    return df


def limpiar_datos_ventas(df: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """
    Limpia el DataFrame de ventas/reparaciones corrigiendo los 5 errores evaluados.
    Retorna el DataFrame depurado y un diccionario con el reporte cuantitativo.
    """
    reporte = {"registros_raw": int(len(df))}
    df_clean = df.copy()

    # 1. Duplicados exactos (el mismo ticket capturado dos veces al pasar la libreta)
    duplicados = int(df_clean.duplicated().sum())
    reporte["duplicados_eliminados"] = duplicados
    df_clean = df_clean.drop_duplicates().reset_index(drop=True)

    # 5. Formato de texto: se corrige primero para que las agrupaciones por producto funcionen
    normalizado = df_clean["producto"].map(normalizar_producto)
    reporte["formato_normalizado"] = int((normalizado != df_clean["producto"]).sum())
    df_clean["producto"] = normalizado

    unidades = pd.to_numeric(df_clean["unidades"], errors="coerce")
    validas = unidades.notna() & (unidades >= 0) & (unidades < UMBRAL_ATIPICO)

    # Inconsistencias en `total` (multiplicaciones mal hechas) en filas con unidades válidas
    esperado = (unidades * df_clean["precio_unitario"]).round(2)
    inconsistentes = validas & ~np.isclose(df_clean["total"], esperado)
    reporte["totales_inconsistentes"] = int(inconsistentes.sum())

    # 2. Faltantes (NaN) en unidades: mediana del mismo producto
    nulos = int(unidades.isna().sum())
    reporte["nulos_imputados"] = nulos

    # 3. Negativos por error de captura: valor absoluto
    negativos = int((unidades < 0).sum())
    reporte["negativos_corregidos"] = negativos
    unidades = unidades.abs()

    # 4. Atípicos imposibles (999): mediana válida del mismo producto
    mask_atipicos = unidades >= UMBRAL_ATIPICO
    reporte["atipicos_corregidos"] = int(mask_atipicos.sum())

    df_clean["unidades"] = unidades
    mediana_prod = (
        df_clean[~mask_atipicos & unidades.notna()].groupby("producto")["unidades"].median()
    )
    # Sin otros tickets del mismo producto en el corte, se usa 1 pieza (el ticket típico del local)
    reemplazo = df_clean["producto"].map(mediana_prod).fillna(1)
    df_clean.loc[mask_atipicos | unidades.isna(), "unidades"] = reemplazo
    df_clean["unidades"] = df_clean["unidades"].round().astype(int)

    # Recálculo de coherencia lógica: horas, total y ganancia neta
    df_clean = calcular_derivadas(df_clean)

    df_clean["fecha"] = pd.to_datetime(df_clean["fecha"]).dt.strftime("%Y-%m-%d")
    orden = [c for c in ("fecha", "hora", "id_ticket", "producto") if c in df_clean.columns]
    df_clean = df_clean.sort_values(orden).reset_index(drop=True)
    reporte["registros_clean"] = int(len(df_clean))
    return df_clean[[c for c in COLUMNAS if c in df_clean.columns]], reporte
