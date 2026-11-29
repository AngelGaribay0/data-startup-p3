"""
API de modelos · Gamer House Colima (E3, protegida en E4)

Todas las rutas, salvo /health y /docs, piden la llave del cliente en X-API-Key y tienen límite de
peticiones por minuto (services/comun/seguridad.py). En la nube solo el tablero tiene una llave.

    GET /pronostico?dias=14&nivel=0.95   venta esperada por día con banda de confianza (SARIMAX)
    GET /clasificar?dias=7               probabilidad de día de alta demanda (o ?fecha=AAAA-MM-DD)
    GET /modelos                         versión, métricas de validación y fecha de entrenamiento
    GET /health                          prueba de vida (balanceador, Kubernetes, prueba de carga)
    GET /docs                            documentación OpenAPI

Ejecutar desde services/modelos:  uvicorn app:app --host 0.0.0.0 --port 8001
"""
from __future__ import annotations

import logging
import os
import sys
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Query, status

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "comun"))  # en el contenedor va junto a app.py
from seguridad import Guardia  # noqa: E402

try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).resolve().parents[2] / ".env")
except ImportError:
    pass

from servicio import ErrorEntrada, FuenteDatos, ServicioModelos, cargar_modelos

logging.basicConfig(level=logging.INFO, format="%(asctime)s [modelos] %(levelname)s %(message)s")
estado: dict = {}


@asynccontextmanager
async def ciclo_de_vida(app: FastAPI):
    estado["servicio"] = ServicioModelos(cargar_modelos(), FuenteDatos())
    estado["servicio"].datos.serie()  # calienta la caché antes de recibir tráfico
    yield
    estado.clear()


app = FastAPI(
    title="Gamer House Colima · API de Modelos",
    description="Pronóstico de venta diaria (SARIMAX con banda de confianza) y clasificación de días de alta demanda.",
    version="1.1.0",
    root_path=os.getenv("ROOT_PATH", ""),  # E4: detrás del ALB vive en /ingesta o /modelos
    lifespan=ciclo_de_vida,
    dependencies=[Depends(Guardia())],
)


def servicio() -> ServicioModelos:
    if "servicio" not in estado:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Modelos cargando")
    return estado["servicio"]


@app.get("/health", tags=["salud"])
def health():
    s = estado.get("servicio")
    return {"status": "online" if s else "cargando", "service": "modelos-api"}


@app.get("/modelos", tags=["modelos"], summary="Versiones y métricas de los modelos vigentes")
def modelos():
    return servicio().info()


@app.get("/pronostico", tags=["modelos"], summary="Pronóstico de venta diaria con intervalo de confianza")
def pronostico(dias: int = Query(14, ge=1, le=30, description="Horizonte en días (1 a 30)"),
               nivel: float = Query(0.95, ge=0.5, le=0.99, description="Nivel de confianza de la banda")):
    try:
        return servicio().pronostico(dias, nivel)
    except ErrorEntrada as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(e))


@app.get("/clasificar", tags=["modelos"], summary="¿Será un día de alta demanda?")
def clasificar(dias: int = Query(7, ge=1, le=30, description="Días a clasificar después del último dato"),
               fecha: str | None = Query(None, pattern=r"^\d{4}-\d{2}-\d{2}$", description="Un día específico")):
    try:
        return servicio().clasificar(dias, fecha)
    except ErrorEntrada as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(e))
