"""
API de ingesta · Gamer House Colima
Recibe el corte diario de ventas y reparaciones en CSV, lo guarda en s3://<bucket>/raw/
y publica un evento en SQS para que el worker lo limpie de forma asíncrona.

Ejecutar desde services/ingesta:  uvicorn main:app --reload
"""
import csv
import io
import json
import os
from datetime import datetime, timezone
from pathlib import Path

import boto3
from dotenv import load_dotenv
from fastapi import FastAPI, File, HTTPException, UploadFile

load_dotenv(Path(__file__).resolve().parent.parent.parent / ".env")

app = FastAPI(
    title="Gamer House Colima - Ingestion API",
    description="Microservicio de ingesta desacoplado para cortes diarios de ventas y órdenes de reparación.",
    version="2.1.0",
)

REGION = os.getenv("AWS_DEFAULT_REGION", "us-east-1")
s3 = boto3.client("s3", region_name=REGION)
sqs = boto3.client("sqs", region_name=REGION)

BUCKET_NAME = os.getenv("S3_BUCKET_NAME")
QUEUE_URL = os.getenv("SQS_QUEUE_URL")

# Columnas mínimas que necesita el worker para limpiar y recalcular
COLUMNAS_REQUERIDAS = {
    "fecha", "producto", "categoria", "unidades", "precio_unitario",
    "costo_unitario", "horas_taller", "total",
}


@app.get("/")
def health_check():
    return {"status": "online", "service": "ingesta-api", "negocio": "Gamer House Colima"}


@app.post("/upload")
async def upload_csv(file: UploadFile = File(...)):
    if not file.filename.lower().endswith(".csv"):
        raise HTTPException(status_code=400, detail="El archivo debe ser formato CSV.")

    contenido = await file.read()
    encabezado = next(csv.reader(io.StringIO(contenido.decode("utf-8-sig", errors="replace"))), [])
    faltantes = COLUMNAS_REQUERIDAS - {c.strip() for c in encabezado}
    if faltantes:
        raise HTTPException(status_code=422, detail=f"Faltan columnas en el CSV: {sorted(faltantes)}")

    marca = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
    s3_key = f"raw/{marca}_{Path(file.filename).name}"

    try:
        # 1. Guardar en S3 raw/ (tal como llegó)
        s3.put_object(Bucket=BUCKET_NAME, Key=s3_key, Body=contenido)

        # 2. Publicar evento a la cola SQS
        mensaje = {
            "evento": "NUEVO_ARCHIVO_VENTAS",
            "bucket": BUCKET_NAME,
            "s3_key": s3_key,
            "filename": file.filename,
        }
        sqs.send_message(QueueUrl=QUEUE_URL, MessageBody=json.dumps(mensaje))

        return {
            "status": "success",
            "message": "Archivo recibido y encolado para procesamiento asíncrono.",
            "s3_ubicacion": f"s3://{BUCKET_NAME}/{s3_key}",
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
