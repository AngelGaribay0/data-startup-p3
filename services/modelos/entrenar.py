"""
Entrena y versiona los modelos de Gamer House Colima (E3).

    python services/modelos/entrenar.py                 # entrena con data/clean/ y crea models/<tipo>/vN/
    python services/modelos/entrenar.py --subir         # además sube models/ a s3://<bucket>/models/

Resultado:
    models/pronostico/vN/modelo.json + metadata.json      SARIMAX elegido por AIC y su validación
    models/clasificador/vN/modelo.joblib + metadata.json  mejor clasificador, umbral calibrado y métricas
    models/registro.json                                  versión vigente de cada modelo (la lee la API)
"""
from __future__ import annotations

import argparse
import json
import math
import os
import platform
import sys
from datetime import datetime, timezone
from pathlib import Path

import joblib
import pandas as pd

AQUI = Path(__file__).resolve().parent
RAIZ = AQUI.parents[1]
sys.path.insert(0, str(AQUI))
from entrenamiento import (EXOGENAS, comparar_clasificadores, entrenar_final,  # noqa: E402
                           mejor_por_validacion, seleccionar_sarima, validar_pronostico)
from series import serie_diaria  # noqa: E402

DIR_MODELOS = RAIZ / "models"


def siguiente_version(tipo: str) -> str:
    existentes = [int(p.name[1:]) for p in (DIR_MODELOS / tipo).glob("v*") if p.name[1:].isdigit()]
    return f"v{max(existentes, default=0) + 1}"


def _sin_nan(x):
    """NaN/inf no son JSON válido (la API respondería 500): se guardan como null."""
    if isinstance(x, dict):
        return {k: _sin_nan(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_sin_nan(v) for v in x]
    if isinstance(x, float) and not math.isfinite(x):
        return None
    return x


def guardar_json(ruta: Path, datos: dict):
    ruta.parent.mkdir(parents=True, exist_ok=True)
    texto = json.dumps(_sin_nan(datos), indent=2, ensure_ascii=False, default=str, allow_nan=False)
    ruta.write_text(texto, encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--datos", default=str(RAIZ / "data" / "clean" / "ventas_gamer_house_clean.csv"))
    parser.add_argument("--subir", action="store_true", help="Sube models/ al bucket S3 del .env")
    args = parser.parse_args()

    df = pd.read_csv(args.datos)
    y = serie_diaria(df)
    ahora = datetime.now(timezone.utc).isoformat(timespec="seconds")
    comun = {"entrenado_en": ahora, "datos": Path(args.datos).name, "dias": len(y),
             "desde": str(y.index.min().date()), "hasta": str(y.index.max().date()),
             "python": platform.python_version()}

    # ------------------------------------------------------------------ pronóstico
    print("1/2 Pronóstico: búsqueda del orden SARIMA por AIC…")
    sarima, tabla_aic = seleccionar_sarima(y)
    sarima_puro, tabla_puro = seleccionar_sarima(y, columnas=["constante"])
    candidatos = {
        f"SARIMAX {sarima.orden} + quincena/temporada": (sarima.p, sarima.q, sarima.P, sarima.Q, EXOGENAS),
        f"SARIMA puro {sarima_puro.orden}": (sarima_puro.p, sarima_puro.q, sarima_puro.P, sarima_puro.Q, ["constante"]),
    }
    validacion = validar_pronostico(y, candidatos)
    print(validacion.round(3).to_string())
    v_p = siguiente_version("pronostico")
    guardar_json(DIR_MODELOS / "pronostico" / v_p / "modelo.json", sarima.a_dict())
    guardar_json(DIR_MODELOS / "pronostico" / v_p / "metadata.json", {
        **comun, "version": v_p, "modelo": sarima.orden, "exogenas": EXOGENAS, "criterio": "AIC (CSS)",
        "top_aic": tabla_aic.head(5).to_dict("records"), "top_aic_sin_exogenas": tabla_puro.head(3).to_dict("records"),
        "validacion_origenes_moviles": validacion.reset_index().to_dict("records")})

    # ---------------------------------------------------------------- clasificador
    print("2/2 Clasificador: Naive Bayes, KNN, árbol y SVM con validación temporal…")
    tabla_clf, ajustados, info = comparar_clasificadores(y)
    ganador = mejor_por_validacion(ajustados)
    print(tabla_clf.round(3).to_string(index=False))
    elegido = ajustados[ganador]
    modelo_final, umbral_venta, columnas = entrenar_final(y, elegido["estimador"], {})
    v_c = siguiente_version("clasificador")
    destino = DIR_MODELOS / "clasificador" / v_c
    destino.mkdir(parents=True, exist_ok=True)
    joblib.dump(modelo_final, destino / "modelo.joblib")
    guardar_json(destino / "metadata.json", {
        **comun, "version": v_c, "modelo": ganador, "hiperparametros": elegido["parametros"],
        "umbral_decision": elegido["umbral_decision"], "umbral_venta_alta_mxn": umbral_venta,
        "caracteristicas": columnas, "criterio": "Mayor F1 fuera de muestra en entrenamiento (TimeSeriesSplit), umbral calibrado",
        "F1_validacion": elegido["F1_validacion"],
        "evaluacion_prueba": {**info, "tabla": tabla_clf.to_dict("records")},
        "sklearn": __import__("sklearn").__version__})

    guardar_json(DIR_MODELOS / "registro.json", {"pronostico": v_p, "clasificador": v_c, "actualizado_en": ahora})
    print(f"\nGuardado: models/pronostico/{v_p} ({sarima.orden}) y models/clasificador/{v_c} ({ganador}, "
          f"umbral {elegido['umbral_decision']:.2f})")

    if args.subir:
        import boto3
        from dotenv import load_dotenv
        load_dotenv(RAIZ / ".env")
        bucket = os.environ["S3_BUCKET_NAME"]
        s3 = boto3.client("s3", region_name=os.getenv("AWS_DEFAULT_REGION", "us-east-1"))
        for archivo in DIR_MODELOS.rglob("*"):
            if archivo.is_file():
                llave = "models/" + archivo.relative_to(DIR_MODELOS).as_posix()
                s3.upload_file(str(archivo), bucket, llave)
                print(f"Subido: s3://{bucket}/{llave}")


if __name__ == "__main__":
    main()
