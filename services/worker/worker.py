"""
Worker de limpieza · Gamer House Colima
Escucha la cola SQS; por cada CSV que la API de ingesta deja en raw/, lo descarga,
aplica limpieza.py y publica en clean/ el archivo depurado y su reporte de limpieza
(que el dashboard muestra en la barra lateral).
"""
import io
import json
import os
import time
from pathlib import Path

import boto3
import pandas as pd
from dotenv import load_dotenv

from limpieza import limpiar_datos_ventas

load_dotenv(Path(__file__).resolve().parent.parent.parent / ".env")

REGION = os.getenv("AWS_DEFAULT_REGION", "us-east-1")
s3 = boto3.client("s3", region_name=REGION)
sqs = boto3.client("sqs", region_name=REGION)

QUEUE_URL = os.getenv("SQS_QUEUE_URL")
CLEAN_KEY = os.getenv("AWS_S3_CLEAN_KEY", "clean/ventas_gamer_house_clean.csv")
REPORTE_KEY = CLEAN_KEY.rsplit("/", 1)[0] + "/reporte_limpieza.json"


def procesar_mensaje(msg):
    cuerpo = json.loads(msg["Body"])
    bucket, raw_key = cuerpo["bucket"], cuerpo["s3_key"]
    print(f"\n[EVENTO RECIBIDO] Procesando: s3://{bucket}/{raw_key}")

    obj = s3.get_object(Bucket=bucket, Key=raw_key)
    df_raw = pd.read_csv(io.BytesIO(obj["Body"].read()))

    df_clean, reporte = limpiar_datos_ventas(df_raw)
    reporte["origen_raw"] = raw_key
    print("Limpieza completada:", reporte)

    buffer = io.BytesIO()
    df_clean.to_csv(buffer, index=False)
    s3.put_object(Bucket=bucket, Key=CLEAN_KEY, Body=buffer.getvalue())
    s3.put_object(Bucket=bucket, Key=REPORTE_KEY,
                  Body=json.dumps(reporte, ensure_ascii=False, indent=2).encode("utf-8"),
                  ContentType="application/json")
    print(f"[EXITO] Guardado en: s3://{bucket}/{CLEAN_KEY} y s3://{bucket}/{REPORTE_KEY}")


def procesar_cola():
    print("Worker activo. Esperando mensajes en SQS...")
    while True:
        respuesta = sqs.receive_message(QueueUrl=QUEUE_URL, MaxNumberOfMessages=1, WaitTimeSeconds=10)
        for msg in respuesta.get("Messages", []):
            try:
                procesar_mensaje(msg)
            except Exception as e:  # el mensaje vuelve a la cola tras el visibility timeout
                print(f"[ERROR] No se pudo procesar el mensaje: {e}")
                continue
            # Eliminar mensaje de la cola para no reprocesarlo
            sqs.delete_message(QueueUrl=QUEUE_URL, ReceiptHandle=msg["ReceiptHandle"])
            print("[INFO] Mensaje confirmado y eliminado de SQS.")
        time.sleep(1)


if __name__ == "__main__":
    procesar_cola()
