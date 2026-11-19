"""
Worker de limpieza como función serverless (AWS Lambda) · Gamer House Colima (E3)

SQS dispara la función con un lote de mensajes (batch_size = 1 en Terraform). Se reutiliza EXACTAMENTE
la misma lógica del worker de E2 (worker.procesar_mensaje → limpieza.py), solo cambia quién lo despierta:
  * E2: un proceso en la VM preguntando a la cola cada 20 s (se paga aunque no haya archivos).
  * E3: AWS ejecuta la función solo cuando llega un mensaje (se paga por ejecución).

Si un mensaje falla, se reporta en `batchItemFailures`: SQS lo reintenta y, tras 3 intentos,
lo manda a la cola de fallidos (DLQ). Las credenciales vienen del rol de ejecución de la Lambda.
"""
from __future__ import annotations

import json
import logging

import worker

log = logging.getLogger("worker")
log.setLevel(logging.INFO)
_clientes = None  # se reutilizan entre invocaciones "tibias" (menos latencia que en un arranque en frío)


def handler(event, context):
    global _clientes
    if _clientes is None:
        _clientes = worker.Clientes()
    fallidos = []
    for registro in event.get("Records", []):
        try:
            reporte = worker.procesar_mensaje(_clientes.vigentes(), json.loads(registro["body"]))
            log.info("Mensaje %s procesado: %s", registro["messageId"], reporte.get("ultima_carga"))
        except Exception:
            log.exception("Falló el mensaje %s", registro.get("messageId"))
            fallidos.append({"itemIdentifier": registro["messageId"]})
    return {"batchItemFailures": fallidos}
