"""
E4 · Máquina de estados finitos / cadena de Markov del inventario de una refacción.

Por qué inventario y no clientes: los tickets no traen un identificador de cliente, así que no se puede seguir
a una persona de "nuevo" a "frecuente" o "perdido" sin inventar datos. El inventario sí se reconstruye con
datos reales: la demanda diaria de la refacción sale de las ventas y la política de surtido es la de la tienda.

Política (s, S) con tiempo de entrega L: al cierre del día, si quedan s piezas o menos y no hay pedido en
camino, se pide lo necesario para llegar a S; el pedido llega L días después, antes de abrir. La demanda que
no se puede surtir se pierde (el cliente se va).

Estados al cierre del día:  Suficiente (> s) · Bajo (1..s) · Agotado (0)
La matriz de transición se ESTIMA contando las transiciones observadas día a día; no se inventa.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

ESTADOS = ["Suficiente", "Bajo", "Agotado"]


def demanda_diaria(df: pd.DataFrame, producto: str) -> pd.Series:
    """Unidades pedidas por día (los días sin venta cuentan como 0)."""
    idx = pd.date_range(df["fecha"].min(), df["fecha"].max(), freq="D")
    return (df[df["producto"] == producto].groupby("fecha")["unidades"].sum()
            .reindex(idx, fill_value=0).astype(int).rename("demanda"))


def estado(stock: int, s: int) -> str:
    return "Agotado" if stock <= 0 else ("Bajo" if stock <= s else "Suficiente")


def simular_inventario(demanda: pd.Series, s: int = 3, S: int = 10, L: int = 2, inicial: int | None = None) -> pd.DataFrame:
    """Reconstruye el inventario día a día con la demanda real y la política (s, S)."""
    stock = S if inicial is None else inicial
    llegadas: dict[int, int] = {}
    filas = []
    for i, (fecha, d) in enumerate(demanda.items()):
        stock += llegadas.pop(i, 0)                     # el pedido llega antes de abrir
        vendidas = min(stock, int(d))
        stock -= vendidas
        pedido = 0
        if stock <= s and not llegadas:                 # un solo pedido en camino a la vez
            pedido = S - stock
            llegadas[i + L] = pedido
        filas.append({"fecha": fecha, "demanda": int(d), "vendidas": vendidas, "perdidas": int(d) - vendidas,
                      "stock_cierre": stock, "pedido": pedido, "estado": estado(stock, s)})
    return pd.DataFrame(filas).set_index("fecha")


def estimar_matriz(estados: pd.Series, orden=ESTADOS) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Cuenta transiciones (hoy -> mañana) y normaliza por renglón. Devuelve (P, conteos)."""
    pares = pd.DataFrame({"hoy": estados.iloc[:-1].to_numpy(), "manana": estados.iloc[1:].to_numpy()})
    conteos = pd.crosstab(pares["hoy"], pares["manana"]).reindex(index=orden, columns=orden, fill_value=0)
    totales = conteos.sum(axis=1)
    P = conteos.div(totales.where(totales > 0, 1), axis=0)
    for e in orden:                                     # estado nunca visitado: se queda donde está
        if totales[e] == 0:
            P.loc[e, e] = 1.0
    return P, conteos


def distribucion_n_pasos(P: pd.DataFrame, inicial, n: int) -> pd.DataFrame:
    """pi_n = pi_0 · P^n para n = 0..n. `inicial` es un estado ('Bajo') o un vector de probabilidades."""
    if isinstance(inicial, str):
        pi = np.array([1.0 if e == inicial else 0.0 for e in P.index])
    else:
        pi = np.asarray(inicial, dtype=float)
    M = P.to_numpy()
    filas = [pi]
    for _ in range(n):
        pi = pi @ M
        filas.append(pi)
    return pd.DataFrame(filas, columns=P.columns).rename_axis("dias")


def estacionaria(P: pd.DataFrame) -> pd.Series:
    """Distribución de largo plazo: pi = pi · P, con suma 1."""
    vals, vecs = np.linalg.eig(P.to_numpy().T)
    v = np.real(vecs[:, np.argmin(np.abs(vals - 1))])
    return pd.Series(v / v.sum(), index=P.index, name="largo_plazo")


def dias_esperados_hasta(P: pd.DataFrame, destino: str = "Agotado") -> pd.Series:
    """Tiempo medio de primera llegada a `destino` desde cada otro estado (matriz fundamental)."""
    otros = [e for e in P.index if e != destino]
    Q = P.loc[otros, otros].to_numpy()
    t = np.linalg.solve(np.eye(len(otros)) - Q, np.ones(len(otros)))
    return pd.Series(t, index=otros, name=f"dias_hasta_{destino.lower()}")
