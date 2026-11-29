"""E4: reglas de contenido de la ingesta (sin FastAPI ni AWS)."""
import sys
from datetime import date
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "services" / "ingesta"))
sys.path.insert(0, str(RAIZ / "services" / "worker"))
from limpieza import CATALOGO as CATALOGO_WORKER  # noqa: E402
from validacion import CATALOGO, motivos_rechazo, producto_oficial, separar  # noqa: E402

HOY = date(2026, 10, 2)
BASE = {"id_ticket": "GH-1", "fecha": "2026-10-01", "hora": "17:45", "producto": "Cambio Joystick Drift Control",
        "categoria": "Reparación", "unidades": "1", "precio_unitario": "280", "costo_unitario": "65",
        "calificacion_cliente": "5", "total": "280"}


def con(**cambios):
    return {**BASE, **cambios}


def test_catalogo_igual_al_del_worker():
    assert set(CATALOGO) == set(CATALOGO_WORKER)
    for p, (categoria, precio) in CATALOGO.items():
        assert CATALOGO_WORKER[p][0] == categoria and CATALOGO_WORKER[p][3] == precio


def test_registro_correcto_pasa():
    assert motivos_rechazo(BASE, HOY) == []


def test_lo_corregible_pasa():
    assert motivos_rechazo(con(producto="  cambio joystick   DRIFT control "), HOY) == []   # lo normaliza el worker
    assert motivos_rechazo(con(unidades=""), HOY) == []                                    # lo imputa el worker
    assert motivos_rechazo(con(total="300"), HOY) == []                                    # lo recalcula el worker
    assert producto_oficial("CABLE HDMI 2.1 / USB-C + MICA TEMPLADA") == "Cable HDMI 2.1 / USB-C + Mica Templada"


def test_cada_regla_detecta_lo_imposible():
    casos = {
        "R1": con(id_ticket="1234"), "R2": con(fecha="2030-01-01"), "R3": con(hora="03:15"),
        "R4": con(producto="Consola Inventada"), "R5": con(categoria="Consola"), "R6": con(unidades="999"),
        "R7": con(precio_unitario="10"), "R8": con(costo_unitario="-5"), "R9": con(calificacion_cliente="9"),
        "R10": con(total="-280"),
    }
    for regla, fila in casos.items():
        motivos = motivos_rechazo(fila, HOY)
        assert any(m.startswith(regla + " ") for m in motivos), (regla, motivos)


def test_unidades_negativas_cero_y_decimales_son_imposibles():
    for u in ("-1", "0", "1.5", "51", "abc"):
        assert any(m.startswith("R6") for m in motivos_rechazo(con(unidades=u), HOY)), u


def test_separar_divide_y_conserva_la_linea():
    aceptadas, rechazadas = separar([(2, BASE), (3, con(unidades="-3"))], HOY)
    assert len(aceptadas) == 1 and rechazadas[0]["linea"] == 3 and rechazadas[0]["id_ticket"] == "GH-1"


def test_historico_raw_solo_rechaza_los_imposibles_conocidos():
    import csv
    filas = [(i + 2, f) for i, f in enumerate(csv.DictReader(
        open(RAIZ / "data" / "raw" / "ventas_gamer_house_raw.csv", encoding="utf-8-sig")))] \
        if (RAIZ / "data" / "raw" / "ventas_gamer_house_raw.csv").exists() else []
    if not filas:
        return
    _, rechazadas = separar(filas, HOY)
    assert len(rechazadas) == 25                         # los 15 negativos y los 10 con 999 sembrados en E1
    assert all(r["motivos"] == ["R6 unidades imposibles (deben ser de 1 a 50)"] for r in rechazadas)
