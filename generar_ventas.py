"""
Generador de la bitácora de ventas y reparaciones de Gamer House Colima (raw/ y clean/).

Cada renglón es UNA venta u orden de reparación (un ticket), como las anota el encargado
en su libreta/Excel: folio, fecha, hora, producto, piezas, precio, costo, etc.

Escala de un local pequeño (1 técnico + 1 persona en mostrador):
  * ~3 a 5 tickets por día (≈2,000 en 21 meses), ticket típico de $280 a $850 MXN,
    alrededor de $65 mil a $100 mil MXN de venta al mes.
  * Abre lunes a sábado de 11:00 a 21:00 y domingo de 11:00 a 17:00; la hora pico es de 16 a 20 h.
  * Patrones contados en la entrevista de E0: viernes y sábado fuertes, martes flojo,
    quincena (días 15, 16, 30, 31 y 1), calor/vacaciones (mayo, julio, agosto) que disparan
    mantenimientos, y diciembre-Reyes (aguinaldo). Crecimiento de ~25% en el periodo.
  * Los juegos de Switch rotan rápido en vitrina; las consolas seminuevas tardan semanas.

Después siembra los errores de captura de mostrador:
  30 duplicados, 40 NaN, 15 negativos, 10 atípicos 999, 25 errores de formato y 39 totales mal multiplicados.

Uso:
    python generar_ventas.py            # escribe data/raw/ y data/clean/ (y la muestra de 100)
    python generar_ventas.py --subir    # además sube raw/ y clean/ al bucket S3 del .env
    python generar_ventas.py --corte 2026-10-01
        # crea data/sample/corte_2026-10-01.csv: las ventas de ese día (folios nuevos y algunos errores
        # de captura) para la demo en vivo de E2: subirlo por la API y verlo limpio en el tablero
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
from procesamiento import armar_reporte  # noqa: E402

INICIO, FIN = pd.Timestamp("2025-01-01"), pd.Timestamp("2026-09-30")

RUTA_RAW = RAIZ / "data" / "raw" / "ventas_gamer_house_raw.csv"
RUTA_CLEAN = RAIZ / "data" / "clean" / "ventas_gamer_house_clean.csv"
RUTA_REPORTE = RAIZ / "data" / "clean" / "reporte_limpieza.json"
RUTA_MUESTRA = RAIZ / "data" / "sample" / "muestra_gamer_house_100.csv"

# producto -> (tickets por día en un día normal, probabilidades de 1, 2 y 3 piezas por ticket,
#              rango de días en vitrina o de espera en taller)
DEMANDA = {
    "Cambio Joystick Drift Control":            (0.60, (0.75, 0.22, 0.03), (0, 2)),
    "Mantenimiento + Pasta Termica Consola":    (0.33, (0.95, 0.05, 0.00), (0, 2)),
    "Mantenimiento + Metal Liquido PS5":        (0.18, (1.00, 0.00, 0.00), (1, 3)),
    "Reemplazo Puerto HDMI Consola":            (0.15, (1.00, 0.00, 0.00), (1, 4)),
    "Cambio Centro de Carga USB-C Switch":      (0.20, (1.00, 0.00, 0.00), (1, 3)),
    "Videojuego Seminuevo Switch (First Party)": (0.42, (0.85, 0.13, 0.02), (2, 15)),
    "Videojuego Seminuevo PS4/Xbox (Tier A)":   (0.45, (0.70, 0.22, 0.08), (4, 30)),
    "Videojuego Estreno Fisico Sellado":        (0.18, (0.92, 0.08, 0.00), (1, 20)),
    "Control Reacondicionado Original PS4/Xbox": (0.22, (0.85, 0.15, 0.00), (3, 25)),
    "Cable HDMI 2.1 / USB-C + Mica Templada":   (0.45, (0.70, 0.25, 0.05), (2, 35)),
    "Diadema Gamer Economica con Microfono":    (0.18, (0.95, 0.05, 0.00), (5, 40)),
    "Consola Seminueva Reacondicionada (PS4/Switch/Series S)": (0.06, (1.00, 0.00, 0.00), (10, 60)),
}
#                  Lun   Mar   Mié   Jue   Vie   Sáb   Dom
SEMANA = np.array([0.90, 0.75, 0.85, 0.95, 1.20, 1.45, 1.00])
MULT_QUINCENA = 1.60  # los clientes esperan a cobrar para pagar reparaciones caras y consolas
DIAS_QUINCENA = (15, 16, 30, 31, 1)
MESES_CALOR = (5, 7, 8)
MANTENIMIENTOS = ("Mantenimiento + Pasta Termica Consola", "Mantenimiento + Metal Liquido PS5")

HORAS = np.arange(11, 21)  # 11:00 a 20:59
PESO_HORA = np.array([0.05, 0.07, 0.08, 0.08, 0.09, 0.12, 0.15, 0.15, 0.13, 0.08])
CANALES = (["Mostrador Local", "WhatsApp del Local", "Facebook Marketplace"], [0.62, 0.30, 0.08])
PAGOS = (["Efectivo", "Transferencia SPEI", "Terminal (Clip / MercadoPago)"], [0.55, 0.28, 0.17])
PAGOS_CAROS = [0.25, 0.45, 0.30]  # consolas y estrenos: menos efectivo
CALIFICACIONES = ([3.0, 4.0, 5.0, 2.0, 1.0], [0.07, 0.30, 0.60, 0.02, 0.01])


def generar_tickets(rng: np.random.Generator, desde=INICIO, hasta=FIN, primer_folio: int = 1) -> pd.DataFrame:
    dias = pd.date_range(desde, hasta, freq="D")
    filas = []
    for dia in dias:
        t = (dia - INICIO).days
        tendencia = 1 + 0.25 * t / (FIN - INICIO).days
        quincena = MULT_QUINCENA if dia.day in DIAS_QUINCENA else 1.0
        fiestas = 1.40 if (dia.month == 12 and dia.day >= 10) or (dia.month == 1 and dia.day <= 6) else 1.0
        domingo = dia.weekday() == 6
        horas_abierto = HORAS[:6] if domingo else HORAS
        peso = PESO_HORA[: len(horas_abierto)] / PESO_HORA[: len(horas_abierto)].sum()

        for prod, (tasa, piezas, vitrina) in DEMANDA.items():
            cat, plat, cond, precio, costo, _ = CATALOGO[prod]
            calor = (1.60 if prod in MANTENIMIENTOS else 1.10) if dia.month in MESES_CALOR else 1.0
            n_tickets = rng.poisson(tasa * tendencia * SEMANA[dia.weekday()] * quincena * calor * fiestas)
            for _ in range(n_tickets):
                caro = precio >= 1000
                filas.append({
                    "fecha": dia.strftime("%Y-%m-%d"),
                    "hora": f"{rng.choice(horas_abierto, p=peso):02d}:{rng.integers(0, 60):02d}",
                    "producto": prod, "categoria": cat, "plataforma": plat, "condicion": cond,
                    "unidades": int(rng.choice([1, 2, 3], p=piezas)),
                    "precio_unitario": precio, "costo_unitario": costo, "horas_taller": 0.0,
                    "dias_en_vitrina": int(rng.integers(vitrina[0], vitrina[1] + 1)),
                    "canal_contacto": rng.choice(CANALES[0], p=CANALES[1]),
                    "metodo_pago": rng.choice(PAGOS[0], p=PAGOS_CAROS if caro else PAGOS[1]),
                    "calificacion_cliente": float(rng.choice(CALIFICACIONES[0], p=CALIFICACIONES[1])),
                    "total": 0.0, "ganancia_neta_mxn": 0.0,
                })

    df = pd.DataFrame(filas).sort_values(["fecha", "hora"]).reset_index(drop=True)
    df.insert(0, "id_ticket", [f"GH-{i:05d}" for i in range(primer_folio, primer_folio + len(df))])
    return calcular_derivadas(df)[COLUMNAS]


def sembrar_errores(df: pd.DataFrame, rng: np.random.Generator) -> pd.DataFrame:
    """Errores de captura reales de mostrador, en tickets distintos para que el conteo sea auditable."""
    raw = df.copy()
    raw["unidades"] = raw["unidades"].astype(float)
    elegidos = rng.choice(raw.index.to_numpy(), 40 + 15 + 10 + 25 + 39 + 30, replace=False)
    i_nan, i_neg, i_999, i_fmt, i_tot, i_dup = np.split(elegidos, np.cumsum([40, 15, 10, 25, 39]))

    raw.loc[i_nan, "unidades"] = np.nan
    raw.loc[i_neg, "unidades"] *= -1
    raw.loc[i_999, "unidades"] = 999
    variantes = [str.lower, str.upper, lambda s: f"  {s} ", lambda s: s.lower().replace(" ", "  ")]
    for k, i in enumerate(i_fmt):
        raw.at[i, "producto"] = variantes[k % len(variantes)](raw.at[i, "producto"])
    # Total mal multiplicado: se cobró/anotó una pieza de más
    raw.loc[i_tot, "total"] = (raw.loc[i_tot, "unidades"] + 1) * raw.loc[i_tot, "precio_unitario"]

    # Duplicados: el mismo ticket se pasó dos veces de la libreta al Excel
    raw = pd.concat([raw, raw.loc[i_dup]], ignore_index=True)
    return raw.sort_values(["fecha", "hora"], kind="stable").reset_index(drop=True)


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


def generar_corte(fecha: str) -> Path:
    """Ventas de un día nuevo, con los errores típicos de mostrador, para la demo de punta a punta."""
    dia = pd.Timestamp(fecha)
    rng = np.random.default_rng(int(dia.strftime("%Y%m%d")))
    ultimo = pd.read_csv(RUTA_CLEAN, usecols=["id_ticket"])["id_ticket"].str[3:].astype(int).max() \
        if RUTA_CLEAN.exists() else 0
    corte = pd.DataFrame()
    while len(corte) < 4:  # un día normal trae de 3 a 8 tickets; se asegura que haya con qué demostrar
        corte = generar_tickets(rng, dia, dia, ultimo + 1)
    corte["unidades"] = corte["unidades"].astype(float)
    corte.loc[corte.index[0], "unidades"] = np.nan                                  # no se anotó la cantidad
    corte.loc[corte.index[1], "producto"] = "  " + corte.loc[corte.index[1], "producto"].lower()  # formato
    corte.loc[corte.index[2], "total"] = corte.loc[corte.index[2], "total"] * 10    # total mal multiplicado
    corte = pd.concat([corte, corte.iloc[[3]]], ignore_index=True)                  # nota capturada dos veces
    ruta = RAIZ / "data" / "sample" / f"corte_{dia.date()}.csv"
    corte.to_csv(ruta, index=False)
    print(f"Corte de demo -> {ruta.relative_to(RAIZ)} ({len(corte)} renglones, folios "
          f"{corte['id_ticket'].iloc[0]} a {corte['id_ticket'].iloc[-2]}, con 4 errores de captura)")
    return ruta


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--subir", action="store_true", help="Sube raw/ y clean/ al bucket de S3")
    parser.add_argument("--corte", metavar="AAAA-MM-DD", help="Solo genera el CSV de ventas de ese día para la demo")
    args = parser.parse_args()
    if args.corte:
        generar_corte(args.corte)
        return

    rng = np.random.default_rng(1)
    tickets = generar_tickets(rng)
    raw = sembrar_errores(tickets, rng)
    clean, reporte = limpiar_datos_ventas(raw)

    for ruta in (RUTA_RAW, RUTA_CLEAN, RUTA_MUESTRA):
        ruta.parent.mkdir(parents=True, exist_ok=True)
    raw.to_csv(RUTA_RAW, index=False)
    clean.to_csv(RUTA_CLEAN, index=False)
    reporte_tablero = armar_reporte(reporte, None, len(clean), RUTA_RAW.name)
    RUTA_REPORTE.write_text(json.dumps(reporte_tablero, indent=2, ensure_ascii=False), encoding="utf-8")
    clean.sample(100, random_state=1).sort_values(["fecha", "hora"]).to_csv(RUTA_MUESTRA, index=False)

    dias = pd.to_datetime(clean["fecha"])
    meses = dias.dt.to_period("M").nunique()
    print(f"raw/   -> {RUTA_RAW.relative_to(RAIZ)}  ({len(raw):,} tickets)")
    print(f"clean/ -> {RUTA_CLEAN.relative_to(RAIZ)}  ({len(clean):,} tickets en {meses} meses, "
          f"{len(clean) / dias.nunique():.1f} tickets por día con venta, "
          f"${clean['total'].sum() / meses:,.0f} MXN de venta promedio al mes)")
    print("Reporte de limpieza:", json.dumps(reporte, ensure_ascii=False))

    if args.subir:
        subir_a_s3([
            (RUTA_RAW, "raw/ventas_gamer_house_raw.csv"),
            (RUTA_CLEAN, "clean/ventas_gamer_house_clean.csv"),
            (RUTA_REPORTE, "clean/reporte_limpieza.json"),
        ])


if __name__ == "__main__":
    main()
