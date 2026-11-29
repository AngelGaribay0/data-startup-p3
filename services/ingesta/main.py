"""
API de ingesta · Gamer House Colima (E2, blindada en E4)

Recibe las ventas del local y las deja en la nube SIN hacer esperar al usuario:
  1. exige una llave de cliente (X-API-Key) y aplica un límite de peticiones por cliente (E4)
  2. valida la FORMA (formato, columnas, tamaño) y el CONTENIDO de cada registro (E4, validacion.py)
  3. guarda los registros aceptados en s3://<bucket>/raw/ y los rechazados, con su motivo, en rechazados/
  4. publica un mensaje en la cola SQS y responde 202 (Aceptado) de inmediato
El worker limpia los datos después, a su ritmo.

Lo imposible (fechas futuras, productos inventados, unidades negativas o 999, precios absurdos) se rechaza
aquí, antes de llegar al modelo: es la defensa contra el envenenamiento de datos. Lo corregible (mayúsculas,
espacios, totales mal multiplicados, unidades vacías) lo sigue arreglando el worker con limpieza.py.

Documentación interactiva (OpenAPI): http://<ip-de-la-vm>:8000/docs
Ejecutar:  cd services/ingesta && uvicorn main:app --host 0.0.0.0 --port 8000
"""
from __future__ import annotations

import csv
import io
import json
import logging
import os
import uuid
from datetime import date, datetime, timezone
from pathlib import Path
from typing import List, Optional

import sys

import boto3
from botocore.exceptions import BotoCoreError, ClientError
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, File, HTTPException, UploadFile, status
from pydantic import BaseModel, Field

_AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(_AQUI.parent / "comun"))  # en el contenedor seguridad.py se copia junto a main.py
from seguridad import Guardia  # noqa: E402
from validacion import separar  # noqa: E402

load_dotenv(_AQUI.parent.parent / ".env")
logging.basicConfig(level=logging.INFO, format="%(asctime)s [ingesta] %(levelname)s %(message)s")
log = logging.getLogger("ingesta")

REGION = os.getenv("AWS_DEFAULT_REGION", "us-east-1")
BUCKET_NAME = os.getenv("S3_BUCKET_NAME")
QUEUE_URL = os.getenv("SQS_QUEUE_URL")
# En la VM no hay llaves en .env: boto3 toma las credenciales temporales del rol de la instancia (IAM)
s3 = boto3.client("s3", region_name=REGION)
sqs = boto3.client("sqs", region_name=REGION)

MAX_BYTES = 5 * 1024 * 1024   # 5 MB por archivo
MAX_FILAS = 50_000
MAX_VENTAS_JSON = 1_000
COLUMNAS_REQUERIDAS = [
    "id_ticket", "fecha", "hora", "producto", "categoria", "unidades",
    "precio_unitario", "costo_unitario", "horas_taller", "total",
]
COLUMNAS_CSV = [
    "id_ticket", "fecha", "hora", "producto", "categoria", "plataforma", "condicion", "unidades",
    "precio_unitario", "costo_unitario", "horas_taller", "dias_en_vitrina", "canal_contacto",
    "metodo_pago", "calificacion_cliente", "total", "ganancia_neta_mxn",
]

guardia = Guardia()
app = FastAPI(
    title="Gamer House Colima · API de Ingesta",
    description=("Recibe los cortes de ventas y órdenes de reparación del local, los guarda en el data lake "
                 "(`raw/`) y los encola en SQS para su limpieza asíncrona. Responde **202 Accepted**: el "
                 "procesamiento ocurre después en el worker.\n\n"
                 "**Seguridad (E4):** todas las rutas de carga piden la llave del cliente en el encabezado "
                 "`X-API-Key` y tienen un límite de peticiones por minuto (429 al pasarse). Los registros "
                 "imposibles se rechazan con su motivo y no llegan al modelo."),
    version="4.0.0",
    root_path=os.getenv("ROOT_PATH", ""),  # E4: detrás del ALB vive en /ingesta o /modelos
    dependencies=[Depends(guardia)],
    openapi_tags=[{"name": "ingesta", "description": "Carga de ventas"},
                  {"name": "salud", "description": "Monitoreo del servicio"}],
)


# ------------------------------------------------------------------------------ modelos
class VentaEntrada(BaseModel):
    """Una venta u orden de reparación tal como la captura el punto de venta."""
    id_ticket: str = Field(..., pattern=r"^[A-Z]{2}-\d{1,10}$", examples=["GH-02870"])
    fecha: date = Field(..., examples=["2026-10-01"])
    hora: str = Field(..., pattern=r"^([01]\d|2[0-3]):[0-5]\d$", examples=["17:45"])
    producto: str = Field(..., min_length=3, max_length=120, examples=["Cambio Joystick Drift Control"])
    categoria: str = Field(..., min_length=3, max_length=40, examples=["Reparación"])
    plataforma: Optional[str] = Field(None, max_length=40, examples=["Multiplataforma"])
    condicion: Optional[str] = Field(None, max_length=40, examples=["Servicio Taller"])
    unidades: Optional[float] = Field(None, description="Vacía si no se anotó; el worker la imputa", examples=[1])
    precio_unitario: float = Field(..., gt=0, le=100_000, examples=[280.0])
    costo_unitario: float = Field(..., ge=0, le=100_000, examples=[65.0])
    horas_taller: float = Field(0.0, ge=0, le=24, examples=[0.8])
    dias_en_vitrina: Optional[int] = Field(None, ge=0, le=3650, examples=[1])
    canal_contacto: Optional[str] = Field(None, max_length=40, examples=["Mostrador Local"])
    metodo_pago: Optional[str] = Field(None, max_length=40, examples=["Efectivo"])
    calificacion_cliente: Optional[float] = Field(None, ge=1, le=5, examples=[5.0])
    total: float = Field(..., examples=[280.0])
    ganancia_neta_mxn: Optional[float] = Field(None, examples=[155.0])


class LoteVentas(BaseModel):
    ventas: List[VentaEntrada] = Field(..., min_length=1, max_length=MAX_VENTAS_JSON)


class Rechazo(BaseModel):
    linea: int
    id_ticket: Optional[str] = None
    motivos: List[str]


class CargaAceptada(BaseModel):
    estado: str = Field(..., examples=["encolado"])
    carga_id: str
    registros: int = Field(..., description="Registros aceptados y encolados")
    rechazados: int = Field(0, description="Registros imposibles que no se guardaron en raw/")
    motivos_rechazo: List[Rechazo] = Field(default_factory=list, description="Los primeros 20 rechazos")
    s3_ubicacion: str
    mensaje: str


# ------------------------------------------------------------------------ utilidades
def validar_csv(contenido: bytes) -> tuple[list[str], list[tuple[int, dict]]]:
    """Revisa codificación, encabezado y filas. Devuelve (encabezado, [(línea, registro), …])."""
    try:
        texto = contenido.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "El CSV debe estar en UTF-8.")
    lector = csv.reader(io.StringIO(texto))
    encabezado = [c.strip() for c in next(lector, [])]
    if not encabezado:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "El CSV está vacío.")
    faltantes = [c for c in COLUMNAS_REQUERIDAS if c not in encabezado]
    if faltantes:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"Faltan columnas en el CSV: {faltantes}")
    filas = []
    for n, fila in enumerate(lector, start=2):
        if not any(c.strip() for c in fila):
            continue
        if len(fila) != len(encabezado):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                                f"La línea {n} tiene {len(fila)} columnas y el encabezado {len(encabezado)}.")
        filas.append((n, dict(zip(encabezado, fila))))
        if len(filas) > MAX_FILAS:
            raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, f"Máximo {MAX_FILAS:,} registros por carga.")
    if not filas:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "El CSV no trae registros.")
    return encabezado, filas


def a_csv(encabezado: list[str], filas: list[dict], extra: list[str] | None = None) -> bytes:
    buffer = io.StringIO()
    escritor = csv.DictWriter(buffer, fieldnames=encabezado + (extra or []), extrasaction="ignore")
    escritor.writeheader()
    escritor.writerows(filas)
    return buffer.getvalue().encode("utf-8")


def filtrar_y_encolar(encabezado: list[str], filas: list[tuple[int, dict]], archivo: str) -> CargaAceptada:
    """Aplica las reglas de contenido; guarda los rechazos aparte y encola solo lo aceptado."""
    aceptadas, rechazadas = separar(filas)
    resumen = [Rechazo(linea=r["linea"], id_ticket=r["id_ticket"], motivos=r["motivos"]) for r in rechazadas[:20]]
    if rechazadas:
        log.warning("%s: %d registros rechazados por reglas de contenido", archivo, len(rechazadas))
        guardar_rechazos(encabezado, rechazadas, archivo)
    if not aceptadas:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            {"mensaje": "Ningún registro pasó la validación; no se guardó nada.",
                             "rechazados": len(rechazadas), "motivos_rechazo": [m.model_dump() for m in resumen]})
    respuesta = guardar_y_encolar(a_csv(encabezado, aceptadas), archivo, len(aceptadas))
    respuesta.rechazados, respuesta.motivos_rechazo = len(rechazadas), resumen
    if rechazadas:
        respuesta.mensaje += f" Se rechazaron {len(rechazadas)} registros imposibles; revisa motivos_rechazo."
    return respuesta


def guardar_rechazos(encabezado: list[str], rechazadas: list[dict], archivo: str) -> None:
    """Deja los rechazos en rechazados/ para auditoría (si falla, no detiene la carga de lo válido)."""
    if not BUCKET_NAME:
        return
    filas = [{**r["fila"], "linea": r["linea"], "motivos": " | ".join(r["motivos"])} for r in rechazadas]
    marca = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    clave = f"rechazados/{marca}_{Path(archivo).name.replace(' ', '_')}"
    try:
        s3.put_object(Bucket=BUCKET_NAME, Key=clave, Body=a_csv(encabezado, filas, ["linea", "motivos"]),
                      ContentType="text/csv")
    except (ClientError, BotoCoreError) as e:
        log.error("No se pudieron guardar los rechazos en %s: %s", clave, e)


def guardar_y_encolar(contenido: bytes, archivo: str, registros: int) -> CargaAceptada:
    if not BUCKET_NAME or not QUEUE_URL:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Servicio sin configurar (S3_BUCKET_NAME / SQS_QUEUE_URL).")
    carga_id = str(uuid.uuid4())
    marca = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    nombre = Path(archivo).name.replace(" ", "_")
    s3_key = f"raw/{marca}_{carga_id[:8]}_{nombre}"

    try:
        s3.put_object(Bucket=BUCKET_NAME, Key=s3_key, Body=contenido, ContentType="text/csv",
                      Metadata={"carga-id": carga_id})
    except (ClientError, BotoCoreError) as e:
        log.error("No se pudo guardar en S3: %s", e)
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "No se pudo guardar el archivo en el data lake. Intenta de nuevo.")

    mensaje = {"evento": "NUEVO_ARCHIVO_VENTAS", "carga_id": carga_id, "bucket": BUCKET_NAME,
               "s3_key": s3_key, "filename": nombre, "registros": registros}
    extra = {}
    if QUEUE_URL.endswith(".fifo"):
        # Cola FIFO (E3): un solo grupo ⇒ las cargas se procesan de una en una y en orden, así dos
        # ejecuciones del worker nunca reescriben clean/ al mismo tiempo. El id evita duplicados por 5 min.
        extra = {"MessageGroupId": "cargas-gamer-house", "MessageDeduplicationId": carga_id}
    try:
        sqs.send_message(QueueUrl=QUEUE_URL, MessageBody=json.dumps(mensaje), **extra)
    except (ClientError, BotoCoreError) as e:
        log.error("Archivo %s guardado pero no se pudo encolar: %s", s3_key, e)
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                            f"El archivo quedó en {s3_key} pero no se pudo encolar; reintenta la carga.")

    log.info("Carga %s encolada: %s (%d registros)", carga_id, s3_key, registros)
    return CargaAceptada(estado="encolado", carga_id=carga_id, registros=registros,
                         s3_ubicacion=f"s3://{BUCKET_NAME}/{s3_key}",
                         mensaje="Archivo recibido. Aparecerá limpio en el tablero en menos de 5 minutos.")


# ----------------------------------------------------------------------------- rutas
@app.get("/", tags=["salud"], summary="Información del servicio")
def raiz():
    return {"servicio": "ingesta-api", "negocio": "Gamer House Colima", "docs": "/docs"}


@app.get("/health", tags=["salud"], summary="Prueba de vida (para el monitoreo)")
def health():
    return {"status": "online", "service": "ingesta-api", "bucket_configurado": bool(BUCKET_NAME),
            "cola_configurada": bool(QUEUE_URL)}


@app.post("/ventas/csv", tags=["ingesta"], status_code=status.HTTP_202_ACCEPTED, response_model=CargaAceptada,
          summary="Subir el corte de ventas en CSV",
          responses={400: {"description": "No es un CSV"}, 401: {"description": "Falta la llave X-API-Key o no es válida"},
                     413: {"description": "Archivo demasiado grande"}, 429: {"description": "Límite de peticiones superado"},
                     422: {"description": "CSV mal formado o sin columnas requeridas"},
                     503: {"description": "S3 o SQS no disponibles"}})
async def subir_csv(file: UploadFile = File(..., description="CSV con las columnas de ventas_gamer_house")):
    if not (file.filename or "").lower().endswith(".csv"):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "El archivo debe tener extensión .csv")
    contenido = await file.read(MAX_BYTES + 1)
    if len(contenido) > MAX_BYTES:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "El archivo supera 5 MB.")
    encabezado, filas = validar_csv(contenido)
    return filtrar_y_encolar(encabezado, filas, file.filename)


@app.post("/upload", include_in_schema=False, status_code=status.HTTP_202_ACCEPTED)
async def upload_compatibilidad(file: UploadFile = File(...)):
    """Ruta de E1, se conserva para no romper scripts anteriores."""
    return await subir_csv(file)


@app.post("/ventas", tags=["ingesta"], status_code=status.HTTP_202_ACCEPTED, response_model=CargaAceptada,
          summary="Registrar ventas en JSON (punto de venta o app)",
          responses={401: {"description": "Falta la llave X-API-Key o no es válida"},
                     422: {"description": "Algún campo no cumple el formato o todos los registros se rechazaron"},
                     429: {"description": "Límite de peticiones superado"},
                     503: {"description": "S3 o SQS no disponibles"}})
def registrar_ventas(lote: LoteVentas):
    filas = [(i, {k: ("" if v is None else v) for k, v in venta.model_dump(mode="json").items()})
             for i, venta in enumerate(lote.ventas, start=1)]
    nombre = f"api_{lote.ventas[0].fecha.isoformat()}_{len(lote.ventas)}ventas.csv"
    return filtrar_y_encolar(COLUMNAS_CSV, filas, nombre)
