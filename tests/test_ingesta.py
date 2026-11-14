"""Pruebas de la API de ingesta con S3 y SQS falsos (no tocan AWS). Requieren fastapi, httpx y boto3."""
import importlib
import json
import sys
from pathlib import Path

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")
pytest.importorskip("boto3")
from botocore.exceptions import ClientError  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

RAIZ = Path(__file__).resolve().parent.parent
MUESTRA = (RAIZ / "data" / "sample" / "muestra_gamer_house_100.csv").read_bytes()


class FakeS3:
    def __init__(self, falla=False):
        self.objetos, self.falla = {}, falla

    def put_object(self, Bucket, Key, Body, **kwargs):
        if self.falla:
            raise ClientError({"Error": {"Code": "AccessDenied", "Message": "denegado"}}, "PutObject")
        self.objetos[Key] = Body


class FakeSQS:
    def __init__(self):
        self.mensajes = []

    def send_message(self, QueueUrl, MessageBody):
        self.mensajes.append(json.loads(MessageBody))


@pytest.fixture
def api(monkeypatch):
    monkeypatch.setenv("S3_BUCKET_NAME", "bucket-prueba")
    monkeypatch.setenv("SQS_QUEUE_URL", "https://sqs.us-east-1.amazonaws.com/000000000000/cola-prueba")
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    sys.path.insert(0, str(RAIZ / "services" / "ingesta"))
    import main
    main = importlib.reload(main)
    main.s3, main.sqs = FakeS3(), FakeSQS()
    return main, TestClient(main.app)


def test_health(api):
    _, cliente = api
    r = cliente.get("/health")
    assert r.status_code == 200 and r.json()["status"] == "online"


def test_csv_valido_se_guarda_en_raw_y_se_encola(api):
    main, cliente = api
    r = cliente.post("/ventas/csv", files={"file": ("corte.csv", MUESTRA, "text/csv")})
    assert r.status_code == 202
    cuerpo = r.json()
    assert cuerpo["registros"] == 100 and cuerpo["estado"] == "encolado"
    (llave,) = main.s3.objetos
    assert llave.startswith("raw/")
    assert main.sqs.mensajes[0]["s3_key"] == llave and main.sqs.mensajes[0]["carga_id"] == cuerpo["carga_id"]


def test_rechaza_archivo_que_no_es_csv(api):
    _, cliente = api
    r = cliente.post("/ventas/csv", files={"file": ("ventas.xlsx", b"abc", "application/octet-stream")})
    assert r.status_code == 400


def test_rechaza_csv_sin_columnas_requeridas(api):
    main, cliente = api
    r = cliente.post("/ventas/csv", files={"file": ("corte.csv", b"fecha,producto\n2026-10-01,x\n", "text/csv")})
    assert r.status_code == 422 and "Faltan columnas" in r.json()["detail"]
    assert not main.s3.objetos and not main.sqs.mensajes  # nada llega a la nube


def test_json_valido(api):
    main, cliente = api
    venta = {"id_ticket": "GH-09999", "fecha": "2026-10-01", "hora": "17:45",
             "producto": "Cambio Joystick Drift Control", "categoria": "Reparación", "unidades": 1,
             "precio_unitario": 280, "costo_unitario": 65, "horas_taller": 0.8, "total": 280}
    r = cliente.post("/ventas", json={"ventas": [venta]})
    assert r.status_code == 202 and r.json()["registros"] == 1
    csv_guardado = next(iter(main.s3.objetos.values())).decode()
    assert csv_guardado.splitlines()[1].startswith("GH-09999,2026-10-01,17:45")


def test_json_invalido_devuelve_422(api):
    _, cliente = api
    venta = {"id_ticket": "123", "fecha": "2026-10-01", "hora": "25:99", "producto": "x",
             "categoria": "Reparación", "precio_unitario": -1, "costo_unitario": 0, "total": 0}
    r = cliente.post("/ventas", json={"ventas": [venta]})
    assert r.status_code == 422


def test_falla_de_s3_devuelve_503(api):
    main, cliente = api
    main.s3 = FakeS3(falla=True)
    r = cliente.post("/ventas/csv", files={"file": ("corte.csv", MUESTRA, "text/csv")})
    assert r.status_code == 503 and not main.sqs.mensajes


def test_openapi_documenta_las_rutas(api):
    _, cliente = api
    rutas = cliente.get("/openapi.json").json()["paths"]
    assert "/ventas/csv" in rutas and "/ventas" in rutas and "/health" in rutas
