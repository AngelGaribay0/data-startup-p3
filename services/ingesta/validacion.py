"""
E4 · Validación de CONTENIDO en la ingesta: defensa contra el envenenamiento de datos.

Antes de E4 la API solo revisaba la forma del CSV y el worker "arreglaba" los valores imposibles (imputaba la
mediana en lugar de un 999). Eso es cómodo, pero también es una puerta: quien tenga acceso a la API puede
meter registros falsos (precios absurdos, fechas futuras, productos inventados) que terminan entrenando el
pronóstico. Ahora la API RECHAZA lo imposible antes de que llegue a raw/ y al modelo:

  R1 id_ticket con formato GH-12345           R6 unidades vacías (el worker las imputa) o enteras de 1 a 50
  R2 fecha real, no futura, no antes de 2024  R7 precio entre la mitad y el doble del precio de catálogo
  R3 hora dentro del horario (09:00 a 22:00)  R8 costo entre 0 y el precio de catálogo
  R4 producto del catálogo (se aceptan        R9 calificación vacía o de 1 a 5
     diferencias de mayúsculas y espacios)    R10 total numérico y no negativo
  R5 categoría igual a la del catálogo

Lo corregible (nombres con mayúsculas o espacios de más, totales mal multiplicados, unidades vacías) sigue
pasando y lo arregla el worker. Los rechazos se guardan aparte en rechazados/ con su motivo para revisarlos.
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta

# Precio y categoría oficiales (la prueba test_validacion_ingesta verifica que coincidan con el del worker)
CATALOGO = {
    "Cambio Joystick Drift Control": ("Reparación", 280.0),
    "Mantenimiento + Pasta Termica Consola": ("Reparación", 350.0),
    "Mantenimiento + Metal Liquido PS5": ("Reparación", 580.0),
    "Reemplazo Puerto HDMI Consola": ("Reparación", 850.0),
    "Cambio Centro de Carga USB-C Switch": ("Reparación", 520.0),
    "Videojuego Seminuevo Switch (First Party)": ("Videojuego", 750.0),
    "Videojuego Seminuevo PS4/Xbox (Tier A)": ("Videojuego", 420.0),
    "Videojuego Estreno Fisico Sellado": ("Videojuego", 1180.0),
    "Control Reacondicionado Original PS4/Xbox": ("Accesorio", 680.0),
    "Cable HDMI 2.1 / USB-C + Mica Templada": ("Accesorio", 180.0),
    "Diadema Gamer Economica con Microfono": ("Accesorio", 380.0),
    "Consola Seminueva Reacondicionada (PS4/Switch/Series S)": ("Consola", 3350.0),
}
_NOMBRES = {" ".join(p.split()).casefold(): p for p in CATALOGO}
FECHA_MINIMA = date(2024, 1, 1)
HORA_APERTURA, HORA_CIERRE = "09:00", "22:00"
UNIDADES_MAX = 50
_ID = re.compile(r"^[A-Z]{2}-\d{1,10}$")
_HORA = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


def producto_oficial(nombre) -> str | None:
    return _NOMBRES.get(" ".join(str(nombre or "").split()).casefold())


def _numero(valor):
    if valor is None or str(valor).strip() == "":
        return None
    try:
        x = float(str(valor).strip())
    except ValueError:
        return "error"
    return x if x == x and abs(x) != float("inf") else "error"


def motivos_rechazo(fila: dict, hoy: date | None = None) -> list[str]:
    """Lista de reglas que incumple el registro; vacía si es aceptable."""
    hoy = hoy or date.today()
    m = []
    if not _ID.match(str(fila.get("id_ticket") or "").strip()):
        m.append("R1 id_ticket con formato inválido")
    try:
        f = datetime.strptime(str(fila.get("fecha") or "").strip()[:10], "%Y-%m-%d").date()
        if f > hoy + timedelta(days=1):
            m.append("R2 fecha en el futuro")
        elif f < FECHA_MINIMA:
            m.append("R2 fecha anterior a 2024")
    except ValueError:
        m.append("R2 fecha inválida")
    hora = str(fila.get("hora") or "").strip()
    if not _HORA.match(hora):
        m.append("R3 hora inválida")
    elif not (HORA_APERTURA <= hora <= HORA_CIERRE):
        m.append("R3 hora fuera del horario de la tienda")
    oficial = producto_oficial(fila.get("producto"))
    if oficial is None:
        m.append("R4 producto que no está en el catálogo")
    else:
        categoria, precio_catalogo = CATALOGO[oficial]
        if str(fila.get("categoria") or "").strip() != categoria:
            m.append("R5 categoría distinta a la del catálogo")
    u = _numero(fila.get("unidades"))
    if u == "error" or (u is not None and (u != int(u) or not 1 <= u <= UNIDADES_MAX)):
        m.append(f"R6 unidades imposibles (deben ser de 1 a {UNIDADES_MAX})")
    p = _numero(fila.get("precio_unitario"))
    if p is None or p == "error":
        m.append("R7 precio faltante o inválido")
    elif oficial and not (0.5 * precio_catalogo <= p <= 2 * precio_catalogo):
        m.append("R7 precio fuera de rango para el producto")
    c = _numero(fila.get("costo_unitario"))
    if c == "error" or (c is not None and (c < 0 or (oficial and c > CATALOGO[oficial][1]))):
        m.append("R8 costo imposible")
    cal = _numero(fila.get("calificacion_cliente"))
    if cal == "error" or (cal is not None and not 1 <= cal <= 5):
        m.append("R9 calificación fuera de 1 a 5")
    t = _numero(fila.get("total"))
    if t is None or t == "error" or t < 0:
        m.append("R10 total faltante, inválido o negativo")
    return m


def separar(filas, hoy: date | None = None) -> tuple[list[dict], list[dict]]:
    """Devuelve (aceptadas, rechazadas). Cada rechazo lleva su línea, id_ticket y motivos."""
    aceptadas, rechazadas = [], []
    for linea, fila in filas:
        motivos = motivos_rechazo(fila, hoy)
        if motivos:
            rechazadas.append({"linea": linea, "id_ticket": fila.get("id_ticket"), "motivos": motivos, "fila": fila})
        else:
            aceptadas.append(fila)
    return aceptadas, rechazadas
