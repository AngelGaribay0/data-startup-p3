"""
Capa de base de datos del worker (PostgreSQL en Amazon RDS).

La conexión se toma de la variable de entorno DATABASE_URL, por ejemplo
    postgresql://gh_worker:<contraseña>@<endpoint-rds>:5432/gamerhouse
(la contraseña nunca va en el código ni en el repositorio). El esquema está en infra/db/schema.sql.
"""
from __future__ import annotations

import json
import os

import pandas as pd

from limpieza import CATALOGO, COLUMNAS

COLUMNAS_VENTAS = [
    "id_ticket", "fecha", "hora", "producto", "unidades", "precio_unitario", "costo_unitario",
    "horas_taller", "dias_en_vitrina", "canal_contacto", "metodo_pago", "calificacion_cliente",
    "total", "ganancia_neta_mxn",
]

SQL_UPSERT_VENTA = f"""
INSERT INTO ventas ({", ".join(COLUMNAS_VENTAS)}, carga_id)
VALUES %s
ON CONFLICT (id_ticket) DO UPDATE SET
    {", ".join(f"{c} = EXCLUDED.{c}" for c in COLUMNAS_VENTAS[1:])},
    carga_id = EXCLUDED.carga_id
"""

SQL_EXPORTAR = """
SELECT v.id_ticket, v.fecha, to_char(v.hora, 'HH24:MI') AS hora, v.producto,
       p.categoria, p.plataforma, p.condicion, v.unidades, v.precio_unitario, v.costo_unitario,
       v.horas_taller, v.dias_en_vitrina, v.canal_contacto, v.metodo_pago, v.calificacion_cliente,
       v.total, v.ganancia_neta_mxn
FROM ventas v JOIN productos p USING (producto)
ORDER BY v.fecha, v.hora, v.id_ticket
"""


def disponible() -> bool:
    return bool(os.getenv("DATABASE_URL"))


def conectar():
    import psycopg2  # se importa aquí para que el worker funcione sin BD en desarrollo
    return psycopg2.connect(os.environ["DATABASE_URL"], connect_timeout=10)


def asegurar_catalogo(conn) -> None:
    """Carga/actualiza la tabla productos con el catálogo oficial del local."""
    from psycopg2.extras import execute_values
    filas = [(p, *v) for p, v in CATALOGO.items()]
    with conn.cursor() as cur:
        execute_values(cur, """
            INSERT INTO productos (producto, categoria, plataforma, condicion,
                                   precio_unitario, costo_unitario, horas_por_unidad)
            VALUES %s
            ON CONFLICT (producto) DO UPDATE SET
                categoria = EXCLUDED.categoria, plataforma = EXCLUDED.plataforma,
                condicion = EXCLUDED.condicion, precio_unitario = EXCLUDED.precio_unitario,
                costo_unitario = EXCLUDED.costo_unitario, horas_por_unidad = EXCLUDED.horas_por_unidad
        """, filas)


def guardar_carga(conn, carga_id: str, s3_key: str, archivo: str, df_clean: pd.DataFrame, reporte: dict) -> None:
    """Registra la carga y hace upsert de sus ventas en UNA transacción (todo o nada)."""
    from psycopg2.extras import execute_values
    with conn.cursor() as cur:
        cur.execute("""
            INSERT INTO cargas (carga_id, s3_key_raw, archivo, procesado_en, estado,
                                registros_raw, registros_clean, reporte)
            VALUES (%s, %s, %s, now(), 'procesada', %s, %s, %s)
            ON CONFLICT (carga_id) DO UPDATE SET
                procesado_en = now(), estado = 'procesada', registros_raw = EXCLUDED.registros_raw,
                registros_clean = EXCLUDED.registros_clean, reporte = EXCLUDED.reporte
        """, (carga_id, s3_key, archivo, reporte.get("registros_raw"), reporte.get("registros_clean"),
              json.dumps(reporte)))
        if len(df_clean):
            # astype(object) convierte los numpy.int64/float64 a tipos de Python que psycopg2 sí sabe adaptar
            valores = df_clean[COLUMNAS_VENTAS].astype(object).to_numpy().tolist()
            filas = [tuple(None if pd.isna(v) else v for v in fila) + (carga_id,) for fila in valores]
            execute_values(cur, SQL_UPSERT_VENTA, filas, page_size=500)


def exportar_clean(conn) -> pd.DataFrame:
    """Reconstruye clean/ completo desde la BD (fuente de verdad del histórico)."""
    with conn.cursor() as cur:
        cur.execute(SQL_EXPORTAR)
        filas = cur.fetchall()
    df = pd.DataFrame(filas, columns=COLUMNAS)
    numericas = ["precio_unitario", "costo_unitario", "horas_taller", "calificacion_cliente", "total", "ganancia_neta_mxn"]
    df[numericas] = df[numericas].astype(float)
    df["fecha"] = pd.to_datetime(df["fecha"]).dt.strftime("%Y-%m-%d")
    return df


def acumulado(conn) -> dict:
    """Suma los contadores de limpieza de todas las cargas procesadas."""
    with conn.cursor() as cur:
        cur.execute("SELECT reporte FROM cargas WHERE estado = 'procesada'")
        reportes = [r[0] if isinstance(r[0], dict) else json.loads(r[0]) for r in cur.fetchall()]
    total = {}
    for rep in reportes:
        for k, v in rep.items():
            if isinstance(v, (int, float)):
                total[k] = total.get(k, 0) + int(v)
    return total
