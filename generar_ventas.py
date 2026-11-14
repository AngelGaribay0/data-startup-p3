"""
Generador de la bitácora histórica de Gamer House Colima (raw/) y su versión depurada (clean/).

Reproduce la operación diaria del local del 2025-01-01 al 2026-09-30 (638 días x 12
productos/servicios = 7,656 registros) con los patrones que contó el encargado en la
entrevista de E0:
  * ciclo semanal (viernes y sábado fuertes, martes flojo),
  * efecto quincena (días 15, 16, 30, 31 y 1),
  * calor y vacaciones (mayo, julio y agosto) que disparan mantenimientos,
  * aguinaldo y Reyes (diciembre y primera semana de enero),
  * crecimiento de ~28% a lo largo de los 21 meses.

Después siembra los 5 errores de captura de mostrador + totales mal multiplicados:
  30 duplicados, 40 NaN, 15 negativos, 10 atípicos 999, 25 errores de formato y 39 totales.

Uso:
    python generar_ventas.py            # escribe data/raw/ y data/clean/
    python generar_ventas.py --subir    # además sube ambos archivos al bucket S3 (.env)
"""
import argparse
import json
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd

RAIZ = Path(__file__).resolve().parent
sys.path.insert(0, str(RAIZ / "services" / "worker"))
from limpieza import CATALOGO, COLUMNAS, calcular_derivadas, limpiar_datos_ventas  # noqa: E402

RUTA_RAW = RAIZ / "data" / "raw" / "ventas_gamer_house_raw.csv"
RUTA_CLEAN = RAIZ / "data" / "clean" / "ventas_gamer_house_clean.csv"
RUTA_REPORTE = RAIZ / "data" / "clean" / "reporte_limpieza.json"

# Demanda base diaria (unidades) por producto/servicio
BASE = {
    "Cambio Joystick Drift Control": 3.4,
    "Mantenimiento + Pasta Termica Consola": 2.0,
    "Mantenimiento + Metal Liquido PS5": 1.4,
    "Reemplazo Puerto HDMI Consola": 1.2,
    "Cambio Centro de Carga USB-C Switch": 1.5,
    "Videojuego Seminuevo Switch (First Party)": 2.4,
    "Videojuego Seminuevo PS4/Xbox (Tier A)": 2.8,
    "Videojuego Estreno Fisico Sellado": 1.2,
    "Control Reacondicionado Original PS4/Xbox": 1.9,
    "Cable HDMI 2.1 / USB-C + Mica Templada": 2.6,
    "Diadema Gamer Economica con Microfono": 1.5,
    "Consola Seminueva Reacondicionada (PS4/Switch/Series S)": 0.55,
}
#               Lun   Mar   Mié   Jue   Vie   Sáb   Dom
SEMANA = np.array([0.90, 0.80, 0.85, 0.95, 1.15, 1.35, 1.05])
DIAS_QUINCENA = (15, 16, 30, 31, 1)
MESES_CALOR = (5, 7, 8)
MANTENIMIENTOS = ("Mantenimiento + Pasta Termica Consola", "Mantenimiento + Metal Liquido PS5")

CANALES = (["Mostrador Local", "WhatsApp del Local", "Facebook Marketplace"], [0.60, 0.30, 0.10])
PAGOS = (["Efectivo", "Transferencia SPEI", "Terminal (Clip / MercadoPago)"], [0.50, 0.30, 0.20])


def generar_limpio(rng: np.random.Generator) -> pd.DataFrame:
    dias = pd.date_range("2025-01-01", "2026-09-30", freq="D")
    filas = []
    for dia in dias:
        t = (dia - dias[0]).days
        tendencia = 1 + 0.28 * t / (len(dias) - 1)
        quincena = 1.30 if dia.day in DIAS_QUINCENA else 1.0
        fiestas = 1.35 if (dia.month == 12 and dia.day >= 10) or (dia.month == 1 and dia.day <= 6) else 1.0
        for prod, (cat, plat, cond, precio, costo, _) in CATALOGO.items():
            calor = 1.0
            if dia.month in MESES_CALOR:
                calor = 1.45 if prod in MANTENIMIENTOS else 1.12
            lam = BASE[prod] * tendencia * SEMANA[dia.weekday()] * quincena * calor * fiestas
            unidades = int(rng.poisson(lam))
            vitrina = int(rng.integers(0, 5)) if cat == "Reparación" else int(rng.integers(1, 15))
            filas.append({
                "fecha": dia.strftime("%Y-%m-%d"),
                "producto": prod, "categoria": cat, "plataforma": plat, "condicion": cond,
                "unidades": unidades, "precio_unitario": precio, "costo_unitario": costo,
                "horas_taller": 0.0, "dias_en_vitrina": vitrina,
                "canal_contacto": rng.choice(CANALES[0], p=CANALES[1]),
                "metodo_pago": rng.choice(PAGOS[0], p=PAGOS[1]),
                "calificacion_cliente": float(np.clip(round(rng.normal(4.6, 0.22), 1), 3.5, 5.0)),
                "total": 0.0, "ganancia_neta_mxn": 0.0,
            })
    df = calcular_derivadas(pd.DataFrame(filas))
    return df[COLUMNAS]


def sembrar_errores(df: pd.DataFrame, rng: np.random.Generator) -> pd.DataFrame:
    """Errores de captura reales de mostrador, en filas distintas para que el conteo sea auditable."""
    raw = df.copy()
    raw["unidades"] = raw["unidades"].astype(float)
    con_venta = raw.index[raw["unidades"] > 0].to_numpy()
    elegidos = rng.choice(con_venta, 40 + 15 + 10 + 25 + 39 + 30, replace=False)
    i_nan, i_neg, i_999, i_fmt, i_tot, i_dup = np.split(elegidos, np.cumsum([40, 15, 10, 25, 39]))

    raw.loc[i_nan, "unidades"] = np.nan
    raw.loc[i_neg, "unidades"] *= -1
    raw.loc[i_999, "unidades"] = 999
    variantes = [str.lower, str.upper, lambda s: f"  {s} ", lambda s: s.lower().replace(" ", "  ")]
    for k, i in enumerate(i_fmt):
        raw.at[i, "producto"] = variantes[k % len(variantes)](raw.at[i, "producto"])
    # Total mal multiplicado: se capturó una unidad de más o el precio de otra línea
    raw.loc[i_tot, "total"] = (raw.loc[i_tot, "unidades"] + 1) * raw.loc[i_tot, "precio_unitario"]

    raw = pd.concat([raw, raw.loc[i_dup]], ignore_index=True)
    return raw.sample(frac=1, random_state=7).reset_index(drop=True)


def subir_a_s3(rutas_y_llaves):
    import boto3
    from dotenv import load_dotenv

    load_dotenv(RAIZ / ".env")
    bucket = os.getenv("S3_BUCKET_NAME") or os.getenv("AWS_S3_BUCKET")
    if not bucket:
        sys.exit("Falta S3_BUCKET_NAME en .env")
    s3 = boto3.client("s3", region_name=os.getenv("AWS_DEFAULT_REGION", "us-east-1"))
    for ruta, llave in rutas_y_llaves:
        s3.upload_file(str(ruta), bucket, llave)
        print(f"Subido: s3://{bucket}/{llave}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--subir", action="store_true", help="Sube raw/ y clean/ al bucket de S3")
    args = parser.parse_args()

    rng = np.random.default_rng(2025)
    raw = sembrar_errores(generar_limpio(rng), rng)
    clean, reporte = limpiar_datos_ventas(raw)

    for ruta in (RUTA_RAW, RUTA_CLEAN):
        ruta.parent.mkdir(parents=True, exist_ok=True)
    raw.to_csv(RUTA_RAW, index=False)
    clean.to_csv(RUTA_CLEAN, index=False)
    RUTA_REPORTE.write_text(json.dumps(reporte, indent=2, ensure_ascii=False), encoding="utf-8")

    print(f"raw/   -> {RUTA_RAW.relative_to(RAIZ)}  ({len(raw):,} registros)")
    print(f"clean/ -> {RUTA_CLEAN.relative_to(RAIZ)}  ({len(clean):,} registros)")
    print("Reporte de limpieza:", json.dumps(reporte, ensure_ascii=False))

    if args.subir:
        subir_a_s3([
            (RUTA_RAW, "raw/ventas_gamer_house_raw.csv"),
            (RUTA_CLEAN, "clean/ventas_gamer_house_clean.csv"),
            (RUTA_REPORTE, "clean/reporte_limpieza.json"),
        ])


if __name__ == "__main__":
    main()
