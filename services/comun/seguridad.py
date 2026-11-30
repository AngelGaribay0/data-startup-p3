"""
E4 · Protección de las APIs: autenticación por llave y límite de peticiones por cliente.

Autenticación
  * Cada cliente (mostrador, tablero, app…) tiene su llave y la manda en el encabezado `X-API-Key`.
  * El servidor NO guarda las llaves: guarda su hash SHA-256 en AWS Secrets Manager (JSON
    {"cliente": "<sha256 hex>"}) y compara en tiempo constante. Si alguien lee el secreto del servidor, no
    obtiene las llaves.
  * Origen de los hashes, en este orden: API_KEYS_SECRET_ARN (Secrets Manager) o API_KEYS_SHA256 (JSON, para
    pruebas locales). Sin hashes configurados la API se niega a atender (falla cerrada), salvo que se apague a
    propósito con API_AUTH=off (solo desarrollo).

Límite de peticiones (token bucket en memoria)
  * LIMITE_POR_MINUTO peticiones por cliente autenticado (por defecto 60); al pasarse responde 429 con Retry-After.
  * Los intentos con llave inválida también se limitan por IP (10 por minuto), contra fuerza bruta.
  * El conteo vive en cada proceso: con N tareas el tope global es N veces el límite. Por eso cada contenedor
    corre con un solo worker de uvicorn; el balanceador reparte entre tareas.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import threading
import time

from fastapi import HTTPException, Request, Security, status
from fastapi.security import APIKeyHeader

log = logging.getLogger("seguridad")
ENCABEZADO = "X-API-Key"
RUTAS_PUBLICAS = {"/", "/health", "/docs", "/redoc", "/openapi.json", "/docs/oauth2-redirect"}
_esquema = APIKeyHeader(name=ENCABEZADO, auto_error=False, description="Llave de cliente asignada por Gamer House")


def hash_llave(llave: str) -> str:
    return hashlib.sha256(llave.encode("utf-8")).hexdigest()


class Limitador:
    """Token bucket: `capacidad` fichas que se rellenan a `capacidad` por minuto."""

    def __init__(self, capacidad: int):
        self.capacidad = max(1, int(capacidad))
        self.tasa = self.capacidad / 60.0
        self._cubetas: dict[str, tuple[float, float]] = {}
        self._candado = threading.Lock()

    def permitir(self, clave: str, ahora: float | None = None) -> tuple[bool, int]:
        ahora = time.monotonic() if ahora is None else ahora
        with self._candado:
            fichas, antes = self._cubetas.get(clave, (float(self.capacidad), ahora))
            fichas = min(self.capacidad, fichas + (ahora - antes) * self.tasa)
            if fichas >= 1:
                self._cubetas[clave] = (fichas - 1, ahora)
                return True, 0
            self._cubetas[clave] = (fichas, ahora)
            return False, max(1, int((1 - fichas) / self.tasa + 0.999))


class Guardia:
    def __init__(self):
        self.activa = os.getenv("API_AUTH", "on").lower() not in ("off", "0", "false", "no")
        self.por_cliente = Limitador(int(os.getenv("LIMITE_POR_MINUTO", "60")))
        self.fallidos = Limitador(int(os.getenv("LIMITE_FALLIDOS_POR_MINUTO", "10")))
        # Detrás del balanceador request.client es la IP del ALB, no la del cliente. El ALB AÑADE la IP real al
        # final de X-Forwarded-For; solo se confía en ese encabezado si DETRAS_DE_PROXY=1 (las tareas solo aceptan
        # tráfico del ALB). Sin proxy no se usa: un atacante podría falsificarlo para evadir el límite.
        self.detras_de_proxy = os.getenv("DETRAS_DE_PROXY", "0").lower() in ("1", "on", "true", "si", "sí")
        self._hashes: dict[str, str] | None = None
        self._cargado_en = 0.0

    def ip_de(self, request: Request) -> str:
        if self.detras_de_proxy:
            reenviada = request.headers.get("x-forwarded-for", "")
            if reenviada.strip():
                return reenviada.split(",")[-1].strip()    # la última la escribe el ALB; las anteriores, el cliente
        return request.client.host if request.client else "desconocida"

    # ------------------------------------------------------------------ llaves
    def hashes(self) -> dict[str, str]:
        if self._hashes is not None and time.monotonic() - self._cargado_en < 300:  # se relee cada 5 min (rotación)
            return self._hashes
        arn, local = os.getenv("API_KEYS_SECRET_ARN"), os.getenv("API_KEYS_SHA256")
        datos: dict = {}
        if arn:
            import boto3
            sm = boto3.client("secretsmanager", region_name=os.getenv("AWS_DEFAULT_REGION", "us-east-1"))
            datos = json.loads(sm.get_secret_value(SecretId=arn)["SecretString"])
        elif local:
            datos = json.loads(local)
        self._hashes = {str(k): str(v).lower() for k, v in datos.items()}
        self._cargado_en = time.monotonic()
        return self._hashes

    def cliente_de(self, llave: str) -> str | None:
        h = hash_llave(llave)
        encontrado = None
        for cliente, esperado in self.hashes().items():
            if hmac.compare_digest(h, esperado):        # tiempo constante: no filtra cuánto coincidió
                encontrado = cliente
        return encontrado

    # ------------------------------------------------------------------ dependencia
    def __call__(self, request: Request, llave: str | None = Security(_esquema)) -> str | None:
        ruta = request.url.path
        prefijo = request.scope.get("root_path") or ""
        if prefijo and ruta.startswith(prefijo):          # detrás del balanceador: /ingesta/health -> /health
            ruta = ruta[len(prefijo):] or "/"
        if ruta in RUTAS_PUBLICAS or not self.activa:
            return None
        ip = self.ip_de(request)
        try:
            hashes = self.hashes()
        except Exception as e:                           # sin acceso al secreto: falla cerrada
            log.error("No se pudieron leer las llaves: %s", e)
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Autenticación no disponible.")
        if not hashes:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "La API no tiene llaves configuradas.")
        cliente = self.cliente_de(llave) if llave else None
        if cliente is None:
            ok, espera = self.fallidos.permitir(f"ip:{ip}")
            if not ok:
                raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Demasiados intentos fallidos.",
                                    headers={"Retry-After": str(espera)})
            log.warning("Llave inválida o ausente desde %s en %s", ip, request.url.path)
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, f"Falta una llave válida en el encabezado {ENCABEZADO}.",
                                headers={"WWW-Authenticate": "ApiKey"})
        ok, espera = self.por_cliente.permitir(f"cliente:{cliente}")
        if not ok:
            log.warning("Cliente %s superó el límite de peticiones", cliente)
            raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                                f"Límite de {self.por_cliente.capacidad} peticiones por minuto superado.",
                                headers={"Retry-After": str(espera)})
        request.state.cliente = cliente
        return cliente
