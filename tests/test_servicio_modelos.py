import os
import sys
from pathlib import Path

import pandas as pd
import pytest

pytest.importorskip("scipy")
pytest.importorskip("sklearn")
RAIZ = Path(__file__).resolve().parent.parent
sys.path.append(str(RAIZ / "services" / "modelos"))
from servicio import ErrorEntrada, FuenteDatos, ServicioModelos, cargar_modelos  # noqa: E402

CLEAN = RAIZ / "data" / "clean" / "ventas_gamer_house_clean.csv"
pytestmark = pytest.mark.skipif(not (RAIZ / "models" / "registro.json").exists() or not CLEAN.exists(),
                                reason="faltan models/ o data/clean/ (python generar_ventas.py y entrenar.py)")


@pytest.fixture(scope="module")
def svc():
    os.environ["MODELOS_ORIGEN"] = "local"
    return ServicioModelos(cargar_modelos(RAIZ / "models"), FuenteDatos(cargador=lambda: pd.read_csv(CLEAN)))


def test_pronostico_14_dias_con_banda(svc):
    r = svc.pronostico(14)
    assert len(r["pronostico"]) == 14
    primero = r["pronostico"][0]
    assert primero["fecha"] == "2026-10-01"
    for d in r["pronostico"]:
        assert 0 <= d["limite_inferior"] <= d["venta_esperada"] <= d["limite_superior"]
    assert abs(r["total_esperado"] - sum(d["venta_esperada"] for d in r["pronostico"])) < 1


def test_el_sabado_y_la_quincena_se_pronostican_mas_altos(svc):
    dias = {d["fecha"]: d["venta_esperada"] for d in svc.pronostico(30)["pronostico"]}
    assert dias["2026-10-15"] > dias["2026-10-14"]  # quincena
    assert dias["2026-10-03"] > dias["2026-10-06"]  # sábado vs martes


def test_horizonte_fuera_de_rango(svc):
    with pytest.raises(ErrorEntrada):
        svc.pronostico(45)


def test_clasificar_siete_dias(svc):
    r = svc.clasificar(7)
    assert len(r["dias"]) == 7
    assert all(0 <= d["probabilidad_alta"] <= 1 for d in r["dias"])
    assert r["dias"][0]["rezagos_pronosticados"] == 0 and r["dias"][1]["rezagos_pronosticados"] == 1


def test_clasificar_una_fecha(svc):
    r = svc.clasificar(fecha="2026-10-15")
    assert len(r["dias"]) == 1 and r["dias"][0]["fecha"] == "2026-10-15"
    with pytest.raises(ErrorEntrada):
        svc.clasificar(fecha="2026-09-01")  # anterior al último dato


def test_info_expone_versiones(svc):
    info = svc.info()
    assert info["pronostico"]["version"] and info["clasificador"]["version"]
