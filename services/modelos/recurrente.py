"""
E4 · Red recurrente sencilla (LSTM o GRU) para la venta diaria, en PyTorch (CPU).

Entrada: los últimos `ventana` días. En cada paso entra la venta estandarizada, el día de la semana (one-hot)
y si es quincena. Al estado final de la red se le pega el calendario de los h días a pronosticar y una capa
lineal da los h valores de un golpe (pronóstico directo multi-salida, sin realimentar errores).

Entrenamiento honesto: la red solo ve el historial que se le pasa a `ajustar`. Las últimas 56 ventanas de ese
historial (8 semanas, en orden de tiempo) se apartan para el paro temprano; nunca se revuelve el tiempo entre
entrenamiento y validación. Con solo 8 ventanas de validación (primera versión) el paro temprano elegía la
época 0, una red casi sin entrenar; por eso ahora la validación es de 8 semanas y hay un mínimo de 20 épocas.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from series import DIAS_QUINCENA


def calendario(fechas: pd.DatetimeIndex) -> np.ndarray:
    """Día de la semana (one-hot, 7) + quincena (1) = 8 columnas."""
    fechas = pd.DatetimeIndex(fechas)
    dow = np.eye(7)[fechas.dayofweek]
    quin = fechas.day.isin(DIAS_QUINCENA).astype(float)[:, None]
    return np.hstack([dow, quin]).astype(np.float32)


class RedRecurrente:
    def __init__(self, tipo: str = "LSTM", ventana: int = 28, h: int = 7, oculto: int = 24, epocas: int = 400,
                 paciencia: int = 40, lr: float = 1e-2, ventanas_validacion: int = 56, semilla: int = 0,
                 epocas_minimas: int = 20):
        if tipo not in ("LSTM", "GRU"):
            raise ValueError("tipo debe ser 'LSTM' o 'GRU'")
        self.tipo, self.ventana, self.h, self.oculto = tipo, ventana, h, oculto
        self.epocas, self.paciencia, self.lr = epocas, paciencia, lr
        self.ventanas_validacion, self.semilla = ventanas_validacion, semilla
        self.epocas_minimas = epocas_minimas
        self.red = None
        self.historial_perdida: list[tuple[float, float]] = []

    # -------------------------------------------------------------------- datos
    def _secuencia(self, y_std: np.ndarray, fechas: pd.DatetimeIndex) -> np.ndarray:
        return np.hstack([y_std[:, None], calendario(fechas)]).astype(np.float32)

    def _ventanas(self, y: pd.Series):
        y_std = ((y.to_numpy(float) - self.media) / self.desv).astype(np.float32)
        seq = self._secuencia(y_std, y.index)
        cal = calendario(y.index)
        X, F, Y = [], [], []
        for t in range(self.ventana, len(y) - self.h + 1):
            X.append(seq[t - self.ventana:t])
            F.append(cal[t:t + self.h].ravel())
            Y.append(y_std[t:t + self.h])
        return np.stack(X), np.stack(F), np.stack(Y)

    # -------------------------------------------------------------------- red
    def _construir(self):
        import torch
        from torch import nn

        tipo, oculto, h = self.tipo, self.oculto, self.h

        class Red(nn.Module):
            def __init__(self):
                super().__init__()
                capa = nn.LSTM if tipo == "LSTM" else nn.GRU
                self.rnn = capa(input_size=9, hidden_size=oculto, batch_first=True)
                self.salida = nn.Sequential(nn.Linear(oculto + 8 * h, 32), nn.ReLU(), nn.Linear(32, h))

            def forward(self, x, futuro):
                _, estado = self.rnn(x)
                ultimo = (estado[0] if isinstance(estado, tuple) else estado)[-1]
                return self.salida(torch.cat([ultimo, futuro], dim=1))

        return Red()

    def ajustar(self, y: pd.Series) -> "RedRecurrente":
        import torch

        torch.manual_seed(self.semilla)
        np.random.seed(self.semilla)
        torch.set_num_threads(max(1, torch.get_num_threads()))
        y = y.asfreq("D").fillna(0.0)
        self.media, self.desv = float(y.mean()), float(y.std() or 1.0)
        X, F, Y = (torch.tensor(a) for a in self._ventanas(y))
        nv = self.ventanas_validacion
        Xe, Fe, Ye, Xv, Fv, Yv = X[:-nv], F[:-nv], Y[:-nv], X[-nv:], F[-nv:], Y[-nv:]

        self.red = self._construir()
        opt = torch.optim.Adam(self.red.parameters(), lr=self.lr, weight_decay=1e-4)
        perdida = torch.nn.MSELoss()
        mejor, mejor_estado, sin_mejora = np.inf, None, 0
        self.historial_perdida = []
        for _ in range(self.epocas):
            self.red.train()
            opt.zero_grad()
            pe = perdida(self.red(Xe, Fe), Ye)
            pe.backward()
            torch.nn.utils.clip_grad_norm_(self.red.parameters(), 1.0)  # evita gradientes que explotan
            opt.step()
            self.red.eval()
            with torch.no_grad():
                pv = float(perdida(self.red(Xv, Fv), Yv))
            self.historial_perdida.append((float(pe), pv))
            if len(self.historial_perdida) <= self.epocas_minimas:
                continue                                  # no se elige un modelo casi sin entrenar
            if pv < mejor - 1e-5:
                mejor, sin_mejora = pv, 0
                mejor_estado = {k: v.clone() for k, v in self.red.state_dict().items()}
            else:
                sin_mejora += 1
                if sin_mejora >= self.paciencia:
                    break
        if mejor_estado is not None:
            self.red.load_state_dict(mejor_estado)
        self.epocas_usadas = len(self.historial_perdida)
        return self

    def pronosticar(self, y: pd.Series, fechas: pd.DatetimeIndex) -> np.ndarray:
        import torch

        if self.red is None:
            raise RuntimeError("Primero llama a ajustar()")
        y = y.asfreq("D").fillna(0.0)
        y_std = ((y.to_numpy(float) - self.media) / self.desv).astype(np.float32)
        x = torch.tensor(self._secuencia(y_std, y.index)[-self.ventana:][None])
        fut = calendario(fechas)
        if len(fut) < self.h:  # el pronóstico siempre es de h días; se recorta al final
            extra = pd.date_range(pd.DatetimeIndex(fechas)[-1] + pd.Timedelta(days=1), periods=self.h - len(fut))
            fut = np.vstack([fut, calendario(extra)])
        f = torch.tensor(fut[:self.h].ravel()[None])
        self.red.eval()
        with torch.no_grad():
            pred = self.red(x, f).numpy()[0]
        return (pred * self.desv + self.media)[:len(fechas)]


def pronosticador_recurrente(tipo: str = "LSTM", **kwargs):
    """Adaptador para backtesting.backtest: reentrena la red en cada origen con el historial disponible."""
    def pronosticar(y: pd.Series, fechas: pd.DatetimeIndex) -> np.ndarray:
        return RedRecurrente(tipo=tipo, h=len(fechas), **kwargs).ajustar(y).pronosticar(y, fechas)
    return pronosticar
