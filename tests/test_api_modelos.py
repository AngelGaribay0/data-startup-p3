"""Pruebas HTTP de la API de modelos (requieren fastapi y httpx; usan models/ y data/clean/ locales)."""
import os
import sys
from pathlib import Path

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")
pytest.importorskip("sklearn")
from fastapi.testclient import TestClient  # noqa: E402

RAIZ = Path(__file__).resolve().parent.parent
pytestmark = pytest.mark.skipif(not (RAIZ / "models" / "registro.json").exists(), reason="falta models/")


@pytest.fixture(scope="module")
def cliente():
    os.environ.update({"MODELOS_ORIGEN": "local", "DATOS_ORIGEN": "local",
                       "DATOS_LOCAL": str(RAIZ / "data" / "clean" / "ventas_gamer_house_clean.csv")})
    sys.path.insert(0, str(RAIZ / "services" / "modelos"))
    import hashlib
    import json
    os.environ["API_KEYS_SHA256"] = json.dumps({"tablero": hashlib.sha256(b"llave-tablero").hexdigest()})
    import app as app_modelos
    with TestClient(app_modelos.app, headers={"X-API-Key": "llave-tablero"}) as c:
        yield c


def test_health(cliente):
    assert cliente.get("/health").json()["status"] == "online"


def test_pronostico(cliente):
    r = cliente.get("/pronostico", params={"dias": 7})
    assert r.status_code == 200 and len(r.json()["pronostico"]) == 7


def test_pronostico_rechaza_horizonte_largo(cliente):
    assert cliente.get("/pronostico", params={"dias": 90}).status_code == 422


def test_clasificar(cliente):
    r = cliente.get("/clasificar", params={"fecha": "2026-10-03"})
    assert r.status_code == 200 and r.json()["dias"][0]["fecha"] == "2026-10-03"
    assert cliente.get("/clasificar", params={"fecha": "2020-01-01"}).status_code == 422


def test_modelos(cliente):
    assert "pronostico" in cliente.get("/modelos").json()



def test_e4_sin_llave_no_entrega_pronosticos(cliente):
    anonimo = TestClient(cliente.app)
    assert anonimo.get("/pronostico", params={"dias": 7}).status_code == 401
    assert anonimo.get("/health").status_code == 200
