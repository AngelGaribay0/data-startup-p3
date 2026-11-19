"""Los metadatos publicados deben ser JSON estricto: un NaN hacía que GET /modelos respondiera 500 en ECS (E3)."""
import json
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent


def _rechazar(constante):
    raise ValueError(f"valor no JSON: {constante}")


def test_metadatos_publicados_son_json_estricto():
    rutas = list(RAIZ.glob("models/*/v*/metadata.json"))
    assert rutas, "no hay metadatos de modelos"
    for ruta in rutas:
        json.loads(ruta.read_text(encoding="utf-8"), parse_constant=_rechazar)
