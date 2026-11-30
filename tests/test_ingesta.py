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


LLAVE = "llave-de-prueba-mostrador"


@pytest.fixture
def api(monkeypatch):
    import hashlib
    monkeypatch.setenv("S3_BUCKET_NAME", "bucket-prueba")
    monkeypatch.setenv("SQS_QUEUE_URL", "https://sqs.us-east-1.amazonaws.com/000000000000/cola-prueba")
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    monkeypatch.setenv("API_KEYS_SHA256", json.dumps({"mostrador": hashlib.sha256(LLAVE.encode()).hexdigest()}))
    monkeypatch.delenv("API_KEYS_SECRET_ARN", raising=False)
    monkeypatch.delenv("API_AUTH", raising=False)
    sys.path.insert(0, str(RAIZ / "services" / "ingesta"))
    import main
    main = importlib.reload(main)
    main.s3, main.sqs = FakeS3(), FakeSQS()
    return main, TestClient(main.app, headers={"X-API-Key": LLAVE})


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


# ------------------------------------------------------------------- E4: protección del API
def test_sin_llave_responde_401_y_no_guarda_nada(api):
    main, _ = api
    anonimo = TestClient(main.app)
    r = anonimo.post("/ventas/csv", files={"file": ("corte.csv", MUESTRA, "text/csv")})
    assert r.status_code == 401 and r.headers["www-authenticate"] == "ApiKey"
    assert not main.s3.objetos and not main.sqs.mensajes


def test_llave_incorrecta_responde_401(api):
    main, _ = api
    r = TestClient(main.app, headers={"X-API-Key": "no-es-la-llave"}).post(
        "/ventas/csv", files={"file": ("corte.csv", MUESTRA, "text/csv")})
    assert r.status_code == 401


def test_health_y_docs_son_publicos(api):
    main, _ = api
    anonimo = TestClient(main.app)
    assert anonimo.get("/health").status_code == 200
    assert anonimo.get("/openapi.json").status_code == 200


def test_limite_de_peticiones_por_cliente(api, monkeypatch):
    main, cliente = api
    monkeypatch.setattr(main.guardia, "por_cliente", type(main.guardia.por_cliente)(3))
    codigos = [cliente.post("/ventas/csv", files={"file": ("c.csv", MUESTRA, "text/csv")}).status_code
               for _ in range(4)]
    assert codigos == [202, 202, 202, 429]
    r = cliente.post("/ventas/csv", files={"file": ("c.csv", MUESTRA, "text/csv")})
    assert r.status_code == 429 and int(r.headers["retry-after"]) >= 1


def test_fuerza_bruta_de_llaves_se_bloquea_por_ip(api):
    main, _ = api
    atacante = TestClient(main.app, headers={"X-API-Key": "adivinando"})
    codigos = [atacante.post("/ventas", json={"ventas": []}).status_code for _ in range(12)]
    assert codigos[:10] == [401] * 10 and codigos[10:] == [429, 429]


def test_detras_del_balanceador_se_limita_la_ip_real_del_cliente(api, monkeypatch):
    """Hallazgo en vivo: detrás del ALB todos los clientes llegaban con la IP del balanceador."""
    main, _ = api
    monkeypatch.setattr(main.guardia, "detras_de_proxy", True)
    alb = "10.40.0.15"  # el ALB agrega la IP real al final de X-Forwarded-For
    atacante = TestClient(main.app, headers={"X-API-Key": "adivinando", "X-Forwarded-For": f"1.2.3.4, 201.0.0.7"})
    codigos = [atacante.post("/ventas", json={"ventas": []}).status_code for _ in range(11)]
    assert codigos[-1] == 429
    # Otro cliente detrás del mismo ALB no queda bloqueado por culpa del atacante
    otro = TestClient(main.app, headers={"X-API-Key": "otra", "X-Forwarded-For": "189.0.0.9"})
    assert otro.post("/ventas", json={"ventas": []}).status_code == 401
    # Sin DETRAS_DE_PROXY el encabezado se ignora (no se puede falsificar para evadir el límite)
    monkeypatch.setattr(main.guardia, "detras_de_proxy", False)
    assert main.guardia.ip_de(type("R", (), {"headers": {"x-forwarded-for": "9.9.9.9"},
                                             "client": type("C", (), {"host": alb})()})()) == alb


def test_sin_llaves_configuradas_falla_cerrada(api, monkeypatch):
    main, cliente = api
    monkeypatch.setattr(main.guardia, "_hashes", {})
    monkeypatch.setattr(main.guardia, "_cargado_en", 1e18)
    assert cliente.post("/ventas/csv", files={"file": ("c.csv", MUESTRA, "text/csv")}).status_code == 503


# ------------------------------------------------- E4: validación de contenido (envenenamiento)
ENCABEZADO = ("id_ticket,fecha,hora,producto,categoria,unidades,precio_unitario,costo_unitario,"
              "horas_taller,total\n")
BUENA = "GH-10001,2026-10-01,17:45,Cambio Joystick Drift Control,Reparación,1,280,65,0.8,280\n"


def test_registros_imposibles_se_rechazan_y_lo_valido_pasa(api):
    main, cliente = api
    csv_mixto = (ENCABEZADO + BUENA
                 + "GH-10002,2026-10-01,17:50,Cambio Joystick Drift Control,Reparación,999,280,65,0.8,279720\n"
                 + "GH-10003,2099-01-01,12:00,Cambio Joystick Drift Control,Reparación,1,280,65,0.8,280\n"
                 + "GH-10004,2026-10-01,13:00,PS6 Pro Ultra,Consola,1,99999,1,0,99999\n").encode()
    r = cliente.post("/ventas/csv", files={"file": ("mixto.csv", csv_mixto, "text/csv")})
    assert r.status_code == 202
    cuerpo = r.json()
    assert cuerpo["registros"] == 1 and cuerpo["rechazados"] == 3
    motivos = {m for x in cuerpo["motivos_rechazo"] for m in x["motivos"]}
    assert any(m.startswith("R6") for m in motivos) and any(m.startswith("R2") for m in motivos)
    assert any(m.startswith("R4") for m in motivos)
    raw = [k for k in main.s3.objetos if k.startswith("raw/")]
    rech = [k for k in main.s3.objetos if k.startswith("rechazados/")]
    assert len(raw) == 1 and len(rech) == 1
    assert main.s3.objetos[raw[0]].decode().count("\n") == 2          # encabezado + 1 registro válido
    assert "R6 unidades imposibles" in main.s3.objetos[rech[0]].decode()


def test_si_todo_es_imposible_no_se_encola_nada(api):
    main, cliente = api
    malo = (ENCABEZADO + "GH-10005,2026-10-01,03:00,Cambio Joystick Drift Control,Reparación,-4,280,65,0.8,-1120\n").encode()
    r = cliente.post("/ventas/csv", files={"file": ("malo.csv", malo, "text/csv")})
    assert r.status_code == 422 and r.json()["detail"]["rechazados"] == 1
    assert not [k for k in main.s3.objetos if k.startswith("raw/")] and not main.sqs.mensajes


def test_json_con_precio_absurdo_se_rechaza(api):
    main, cliente = api
    venta = {"id_ticket": "GH-09998", "fecha": "2026-10-01", "hora": "17:45",
             "producto": "Cable HDMI 2.1 / USB-C + Mica Templada", "categoria": "Accesorio", "unidades": 1,
             "precio_unitario": 50000, "costo_unitario": 55, "total": 50000}
    r = cliente.post("/ventas", json={"ventas": [venta]})
    assert r.status_code == 422
    assert "R7 precio fuera de rango para el producto" in r.json()["detail"]["motivos_rechazo"][0]["motivos"]


def test_detras_del_balanceador_con_prefijo(monkeypatch, api):
    main, _ = api
    monkeypatch.setenv("ROOT_PATH", "/ingesta")
    main = importlib.reload(main)
    main.s3, main.sqs = FakeS3(), FakeSQS()
    anonimo = TestClient(main.app)
    assert anonimo.get("/ingesta/health").status_code == 200          # público, también con prefijo
    assert anonimo.get("/health").status_code == 200                  # chequeo de salud directo del ALB
    assert anonimo.post("/ingesta/ventas/csv", files={"file": ("c.csv", MUESTRA, "text/csv")}).status_code == 401
    r = TestClient(main.app, headers={"X-API-Key": LLAVE}).post(
        "/ingesta/ventas/csv", files={"file": ("c.csv", MUESTRA, "text/csv")})
    assert r.status_code == 202
