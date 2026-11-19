"""
Lógica del servicio de modelos (sin FastAPI, para poder probarla sola en tests/test_servicio_modelos.py).

* Carga la versión vigente de cada modelo desde models/registro.json (carpeta local o s3://<bucket>/models/).
* Lee el histórico limpio (s3://<bucket>/clean/ o data/clean/) y lo refresca cada DATOS_TTL segundos,
  así el pronóstico siempre arranca desde el último día cargado por el worker, sin reentrenar.
"""
from __future__ import annotations

import io
import json
import logging
import os
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

from clasificador import CARACTERISTICAS, caracteristicas_futuras
from sarima import SARIMA
from series import DIAS_ESP, matriz_diseno, serie_diaria

log = logging.getLogger("modelos")
RAIZ = Path(__file__).resolve().parents[2]
DIAS_MIN, DIAS_MAX = 1, 30


class ErrorEntrada(ValueError):
    """Petición válida en forma pero imposible de atender (p. ej. fecha fuera del horizonte)."""


@dataclass
class Modelos:
    sarima: SARIMA
    meta_pronostico: dict
    clasificador: object
    meta_clasificador: dict


def _s3():
    import boto3
    return boto3.client("s3", region_name=os.getenv("AWS_DEFAULT_REGION", "us-east-1"))


def cargar_modelos(directorio: Path | None = None) -> Modelos:
    """Busca models/registro.json; si MODELOS_ORIGEN=s3 los descarga primero de s3://<bucket>/models/."""
    if os.getenv("MODELOS_ORIGEN", "local") == "s3":
        bucket = os.environ["S3_BUCKET_NAME"]
        directorio = Path(tempfile.mkdtemp(prefix="modelos_"))
        s3 = _s3()
        registro = json.loads(s3.get_object(Bucket=bucket, Key="models/registro.json")["Body"].read())
        (directorio / "registro.json").write_text(json.dumps(registro))
        for tipo in ("pronostico", "clasificador"):
            prefijo = f"models/{tipo}/{registro[tipo]}/"
            for obj in s3.list_objects_v2(Bucket=bucket, Prefix=prefijo).get("Contents", []):
                destino = directorio / obj["Key"][len("models/"):]
                destino.parent.mkdir(parents=True, exist_ok=True)
                s3.download_file(bucket, obj["Key"], str(destino))
    directorio = Path(directorio or os.getenv("MODELOS_DIR", RAIZ / "models"))
    registro = json.loads((directorio / "registro.json").read_text(encoding="utf-8"))
    dir_p = directorio / "pronostico" / registro["pronostico"]
    dir_c = directorio / "clasificador" / registro["clasificador"]
    leer = lambda p: json.loads(p.read_text(encoding="utf-8"))  # noqa: E731
    return Modelos(
        sarima=SARIMA.desde_dict(leer(dir_p / "modelo.json")),
        meta_pronostico=leer(dir_p / "metadata.json"),
        clasificador=joblib.load(dir_c / "modelo.joblib"),
        meta_clasificador=leer(dir_c / "metadata.json"),
    )


class FuenteDatos:
    """Serie diaria de ventas con caché; se refresca sola cada `ttl` segundos."""

    def __init__(self, ttl: int | None = None, cargador=None):
        self.ttl = int(os.getenv("DATOS_TTL", "300")) if ttl is None else ttl
        self._cargador = cargador or self._leer_clean
        self._serie, self._leida_en = None, 0.0
        self._candado = threading.Lock()

    @staticmethod
    def _leer_clean() -> pd.DataFrame:
        bucket = os.getenv("S3_BUCKET_NAME")
        llave = os.getenv("AWS_S3_CLEAN_KEY", "clean/ventas_gamer_house_clean.csv")
        if bucket and os.getenv("DATOS_ORIGEN", "s3") == "s3":
            obj = _s3().get_object(Bucket=bucket, Key=llave)
            return pd.read_csv(io.BytesIO(obj["Body"].read()))
        return pd.read_csv(os.getenv("DATOS_LOCAL", RAIZ / "data" / "clean" / "ventas_gamer_house_clean.csv"))

    def serie(self) -> pd.Series:
        with self._candado:
            if self._serie is None or time.monotonic() - self._leida_en > self.ttl:
                self._serie = serie_diaria(self._cargador())
                self._leida_en = time.monotonic()
                log.info("Datos refrescados: %d días hasta %s", len(self._serie), self._serie.index.max().date())
            return self._serie


class ServicioModelos:
    def __init__(self, modelos: Modelos, datos: FuenteDatos):
        self.m = modelos
        self.datos = datos
        self._cache: dict = {}

    # ------------------------------------------------------------------ pronóstico
    def _pronostico(self, dias: int, nivel: float) -> pd.DataFrame:
        y = self.datos.serie()
        clave = (y.index.max(), len(y), dias, nivel)
        if clave not in self._cache:  # misma petición con los mismos datos: respuesta en memoria
            cols = self.m.sarima.columnas
            inicio = pd.Timestamp(self.m.meta_pronostico.get("desde", y.index.min()))
            X = matriz_diseno(y.index, inicio)[cols]
            futuro = pd.date_range(y.index.max() + pd.Timedelta(days=1), periods=dias, freq="D")
            pr = self.m.sarima.pronosticar(y, X, matriz_diseno(futuro, inicio)[cols], nivel=nivel)
            self._cache = {k: v for k, v in self._cache.items() if k[:2] == clave[:2]}  # descarta datos viejos
            self._cache[clave] = pr
        return self._cache[clave]

    def pronostico(self, dias: int = 14, nivel: float = 0.95) -> dict:
        if not DIAS_MIN <= dias <= DIAS_MAX:
            raise ErrorEntrada(f"dias debe estar entre {DIAS_MIN} y {DIAS_MAX}")
        if not 0.5 <= nivel < 1:
            raise ErrorEntrada("nivel debe estar entre 0.5 y 0.99")
        pr = self._pronostico(dias, nivel)
        filas = [{"fecha": f.date().isoformat(), "dia_semana": DIAS_ESP[f.dayofweek],
                  "venta_esperada": round(float(r.pronostico), 2),
                  "limite_inferior": round(max(0.0, float(r.limite_inferior)), 2),  # no hay ventas negativas
                  "limite_superior": round(float(r.limite_superior), 2)}
                 for f, r in pr.iterrows()]
        redondear = lambda d: {k: round(v, 2) for k, v in d.items()}  # noqa: E731
        totales = {"horizonte": redondear(self.m.sarima.intervalo_suma(pr, nivel))}
        if dias >= 7:
            totales["proximos_7_dias"] = redondear(self.m.sarima.intervalo_suma(pr.iloc[:7], nivel))
        return {"modelo": self.m.sarima.orden, "version": self.m.meta_pronostico.get("version"),
                "nivel_confianza": nivel, "datos_hasta": self.datos.serie().index.max().date().isoformat(),
                "total_esperado": round(float(pr["pronostico"].sum()), 2), "totales": totales, "pronostico": filas}

    # ---------------------------------------------------------------- clasificación
    def clasificar(self, dias: int = 7, fecha: str | None = None) -> dict:
        y = self.datos.serie()
        if fecha:
            objetivo = pd.Timestamp(fecha)
            dias = (objetivo - y.index.max()).days
            if dias < 1:
                raise ErrorEntrada(f"La fecha debe ser posterior al último día con datos ({y.index.max().date()})")
        if not DIAS_MIN <= dias <= DIAS_MAX:
            raise ErrorEntrada(f"Solo se clasifican hasta {DIAS_MAX} días después del último dato")
        pr = self._pronostico(dias, 0.95)["pronostico"]
        X = caracteristicas_futuras(y, pr)[self.m.meta_clasificador.get("caracteristicas", CARACTERISTICAS)]
        proba = self.m.clasificador.predict_proba(X)[:, 1]
        umbral = float(self.m.meta_clasificador["umbral_decision"])
        filas = [{"fecha": f.date().isoformat(), "dia_semana": DIAS_ESP[f.dayofweek],
                  "probabilidad_alta": round(float(p), 3), "dia_alta_demanda": bool(p >= umbral),
                  "rezagos_pronosticados": int(i > 0)}
                 for i, (f, p) in enumerate(zip(X.index, proba))]
        if fecha:
            filas = filas[-1:]
        return {"modelo": self.m.meta_clasificador.get("modelo"), "version": self.m.meta_clasificador.get("version"),
                "umbral_decision": umbral,
                "venta_alta_si_supera_mxn": round(float(self.m.meta_clasificador["umbral_venta_alta_mxn"]), 2),
                "datos_hasta": y.index.max().date().isoformat(), "dias": filas}

    def info(self) -> dict:
        mp, mc = self.m.meta_pronostico, self.m.meta_clasificador
        return {
            "pronostico": {k: mp.get(k) for k in ("version", "modelo", "exogenas", "entrenado_en", "desde", "hasta")}
                          | {"validacion": mp.get("validacion_origenes_moviles")},
            "clasificador": {k: mc.get(k) for k in ("version", "modelo", "umbral_decision", "umbral_venta_alta_mxn",
                                                    "entrenado_en", "F1_validacion", "criterio")},
        }
