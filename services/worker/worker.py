"""
Worker de limpieza · Gamer House Colima (E2)

Escucha la cola SQS. Por cada mensaje que publica la API de ingesta:
  1. descarga el CSV de s3://<bucket>/raw/...
  2. lo limpia con limpieza.py (los 5 tipos de error)
  3. guarda la carga y sus ventas en PostgreSQL (RDS) en una sola transacción
  4. reconstruye clean/ventas_gamer_house_clean.csv y clean/reporte_limpieza.json desde la BD
  5. borra el mensaje de la cola

Reintentos y mensajes fallidos:
  * Si algo falla, el mensaje NO se borra: vuelve a la cola con espera creciente (30 s, 60 s, ...).
  * Al tercer intento fallido SQS lo mueve sola a la cola de mensajes fallidos (DLQ) por la
    redrive policy (maxReceiveCount = 3), para revisarlo sin bloquear a los demás.

Identidad: si existe WORKER_ROLE_ARN, el worker asume ese rol de mínimo privilegio
(lee raw/, escribe clean/, consume la cola y nada más) en lugar de usar el rol de la VM.

Variables de entorno: SQS_QUEUE_URL, S3_BUCKET_NAME, AWS_DEFAULT_REGION,
                      DATABASE_URL (recomendada), WORKER_ROLE_ARN (recomendada en la nube).
Ejecutar:  cd services/worker && python worker.py
"""
from __future__ import annotations

import io
import json
import logging
import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import boto3
import pandas as pd
from dotenv import load_dotenv

import db
from procesamiento import armar_reporte, combinar, leer_acumulado, limpiar_corte

load_dotenv(Path(__file__).resolve().parent.parent.parent / ".env")
logging.basicConfig(level=logging.INFO, format="%(asctime)s [worker] %(levelname)s %(message)s")
log = logging.getLogger("worker")

REGION = os.getenv("AWS_DEFAULT_REGION", "us-east-1")
QUEUE_URL = os.getenv("SQS_QUEUE_URL")
BUCKET = os.getenv("S3_BUCKET_NAME")
ROLE_ARN = os.getenv("WORKER_ROLE_ARN")
CLEAN_KEY = os.getenv("AWS_S3_CLEAN_KEY", "clean/ventas_gamer_house_clean.csv")
REPORTE_KEY = CLEAN_KEY.rsplit("/", 1)[0] + "/reporte_limpieza.json"
MAX_INTENTOS = int(os.getenv("WORKER_MAX_INTENTOS", "3"))  # debe coincidir con maxReceiveCount de la DLQ


class Clientes:
    """Clientes de S3 y SQS; si hay WORKER_ROLE_ARN usa credenciales temporales del rol y las renueva."""

    def __init__(self):
        self._expira = None
        self.s3 = self.sqs = None
        self.renovar()

    def renovar(self):
        if ROLE_ARN:
            cred = boto3.client("sts", region_name=REGION).assume_role(
                RoleArn=ROLE_ARN, RoleSessionName="gamer-house-worker", DurationSeconds=3600)["Credentials"]
            sesion = boto3.Session(aws_access_key_id=cred["AccessKeyId"],
                                   aws_secret_access_key=cred["SecretAccessKey"],
                                   aws_session_token=cred["SessionToken"], region_name=REGION)
            self._expira = cred["Expiration"]
            log.info("Rol asumido: %s (expira %s)", ROLE_ARN, self._expira.isoformat())
        else:
            sesion = boto3.Session(region_name=REGION)
        self.s3, self.sqs = sesion.client("s3"), sesion.client("sqs")

    def vigentes(self):
        if self._expira and datetime.now(timezone.utc) > self._expira - timedelta(minutes=5):
            self.renovar()
        return self


def leer_json_s3(s3, bucket, key):
    try:
        return json.loads(s3.get_object(Bucket=bucket, Key=key)["Body"].read())
    except s3.exceptions.NoSuchKey:
        return None


def procesar_mensaje(c: Clientes, cuerpo: dict) -> dict:
    bucket = cuerpo.get("bucket") or BUCKET
    raw_key = cuerpo["s3_key"]
    carga_id = cuerpo.get("carga_id") or raw_key
    archivo = cuerpo.get("filename", raw_key.rsplit("/", 1)[-1])
    if not raw_key.startswith("raw/"):
        raise ValueError(f"El mensaje apunta fuera de raw/: {raw_key}")

    inicio = time.monotonic()
    obj = c.s3.get_object(Bucket=bucket, Key=raw_key)
    df_raw = pd.read_csv(io.BytesIO(obj["Body"].read()))
    df_nuevo, reporte_carga = limpiar_corte(df_raw)
    log.info("Carga %s limpia: %s", carga_id, reporte_carga)

    if db.disponible():
        conn = db.conectar()
        try:
            with conn:  # una transacción: si algo falla, no queda nada a medias
                db.asegurar_catalogo(conn)
                db.guardar_carga(conn, carga_id, raw_key, archivo, df_nuevo, reporte_carga)
                df_total = db.exportar_clean(conn)
                acumulado = db.acumulado(conn)
        finally:
            conn.close()
        acumulado["registros_clean"] = len(df_total)
        reporte = {"ultima_carga": {**reporte_carga, "archivo": archivo,
                                    "procesado_en": datetime.now(timezone.utc).isoformat(timespec="seconds")},
                   "acumulado": acumulado}
    else:
        # Modo desarrollo sin BD: combina con el clean/ anterior (requiere s3:GetObject en clean/)
        log.warning("DATABASE_URL no definida: se combina con el clean/ existente en S3")
        try:
            previo = pd.read_csv(io.BytesIO(c.s3.get_object(Bucket=bucket, Key=CLEAN_KEY)["Body"].read()))
        except c.s3.exceptions.NoSuchKey:
            previo = None
        df_total = combinar(previo, df_nuevo)
        reporte = armar_reporte(reporte_carga, leer_acumulado(leer_json_s3(c.s3, bucket, REPORTE_KEY)),
                                len(df_total), archivo)

    buffer = io.BytesIO()
    df_total.to_csv(buffer, index=False)
    c.s3.put_object(Bucket=bucket, Key=CLEAN_KEY, Body=buffer.getvalue(), ContentType="text/csv")
    c.s3.put_object(Bucket=bucket, Key=REPORTE_KEY, ContentType="application/json",
                    Body=json.dumps(reporte, ensure_ascii=False, indent=2).encode("utf-8"))
    log.info("clean/ actualizado: %d ventas (+%d de esta carga) en %.1f s",
             len(df_total), len(df_nuevo), time.monotonic() - inicio)
    return reporte


def procesar_cola():
    if not QUEUE_URL:
        raise SystemExit("Falta SQS_QUEUE_URL en el entorno")
    c = Clientes()
    log.info("Worker activo. Esperando mensajes en %s", QUEUE_URL)
    while True:
        c.vigentes()
        respuesta = c.sqs.receive_message(
            QueueUrl=QUEUE_URL, MaxNumberOfMessages=1, WaitTimeSeconds=20,  # long polling: menos llamadas
            AttributeNames=["ApproximateReceiveCount"])
        for msg in respuesta.get("Messages", []):
            intento = int(msg["Attributes"].get("ApproximateReceiveCount", "1"))
            try:
                procesar_mensaje(c, json.loads(msg["Body"]))
            except Exception:
                log.exception("Falló el intento %d/%d del mensaje %s", intento, MAX_INTENTOS, msg["MessageId"])
                if intento < MAX_INTENTOS:
                    # Backoff: el mensaje reaparece en 30 s, 60 s, ... (si no, SQS lo manda a la DLQ)
                    c.sqs.change_message_visibility(QueueUrl=QUEUE_URL, ReceiptHandle=msg["ReceiptHandle"],
                                                    VisibilityTimeout=min(30 * 2 ** (intento - 1), 900))
                else:
                    log.error("Mensaje %s agotó sus intentos: SQS lo moverá a la cola de fallidos (DLQ)",
                              msg["MessageId"])
                continue
            c.sqs.delete_message(QueueUrl=QUEUE_URL, ReceiptHandle=msg["ReceiptHandle"])
            log.info("Mensaje %s confirmado y eliminado de la cola", msg["MessageId"])


if __name__ == "__main__":
    procesar_cola()
