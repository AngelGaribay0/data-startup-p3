"""
Lógica del worker que no depende de AWS (se prueba en tests/test_worker.py).

Cada CSV que llega por la API es un *corte* (las ventas nuevas de uno o varios días).
El worker lo limpia y lo combina con el histórico: si un id_ticket ya existía, gana
la versión más reciente (así reenviar el mismo corte no duplica ventas: es idempotente).
"""
from __future__ import annotations

from datetime import datetime, timezone

import pandas as pd

from limpieza import CATALOGO, COLUMNAS, limpiar_datos_ventas

CONTADORES = ("registros_raw", "duplicados_eliminados", "formato_normalizado", "totales_inconsistentes",
              "nulos_imputados", "negativos_corregidos", "atipicos_corregidos", "productos_desconocidos")


def separar_desconocidos(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Productos que no están en el catálogo no se pueden costear: se apartan y se reportan."""
    conocidos = df["producto"].isin(CATALOGO)
    return df[conocidos].copy(), df[~conocidos].copy()


def limpiar_corte(df_raw: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    df_clean, reporte = limpiar_datos_ventas(df_raw)
    df_clean, desconocidos = separar_desconocidos(df_clean)
    reporte["productos_desconocidos"] = int(len(desconocidos))
    reporte["registros_clean"] = int(len(df_clean))
    return df_clean, reporte


def combinar(historico: pd.DataFrame | None, nuevo: pd.DataFrame) -> pd.DataFrame:
    """Une histórico + corte nuevo sin duplicar tickets (gana la versión del corte nuevo)."""
    partes = [p for p in (historico, nuevo) if p is not None and len(p)]
    if not partes:
        return pd.DataFrame(columns=COLUMNAS)
    todo = pd.concat(partes, ignore_index=True)
    todo = todo.drop_duplicates(subset="id_ticket", keep="last")
    return todo.sort_values(["fecha", "hora", "id_ticket"]).reset_index(drop=True)[COLUMNAS]


def armar_reporte(ultima: dict, acumulado_previo: dict | None, total_clean: int, archivo: str) -> dict:
    """Reporte que lee el tablero: la última carga y el acumulado de todas las cargas."""
    previo = acumulado_previo or {}
    acumulado = {k: int(previo.get(k, 0)) + int(ultima.get(k, 0)) for k in CONTADORES}
    acumulado["registros_clean"] = int(total_clean)
    ultima = {**ultima, "archivo": archivo, "procesado_en": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    return {"ultima_carga": ultima, "acumulado": acumulado}


def leer_acumulado(reporte: dict | None) -> dict | None:
    """Acepta el formato nuevo ({ultima_carga, acumulado}) y el plano de E1."""
    if not reporte:
        return None
    return reporte.get("acumulado", reporte)
