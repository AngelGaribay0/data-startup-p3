"""Construye notebooks/E4_Validacion_LSTM_Markov.ipynb (se ejecuta después con nbclient)."""
import nbformat as nbf

nb = nbf.v4.new_notebook()
C = []
md = lambda s: C.append(nbf.v4.new_markdown_cell(s.strip()))
code = lambda s: C.append(nbf.v4.new_code_cell(s.strip()))

md(r"""
# E4 · Blindaje (analítica): validación honesta, red recurrente, cadena de Markov y defensa contra envenenamiento

**Gamer House Colima** · Ángel Eduardo Garibay Hernández (Cloud Lead) · Samanta Vanessa De La Cruz Ibañez (Data Lead)

| Sección | Rúbrica |
|---|---|
| 1. Validación temporal y **backtesting walk-forward** contra el modelo ingenuo estacional | Backtesting (35) |
| 2. **Red recurrente LSTM/GRU** comparada contra ARIMA con las mismas métricas | Modelo recurrente (25) |
| 3. Deriva del modelo: cuándo reentrenar | Teoría 3.x |
| 4. **Cadena de Markov** del inventario de refacciones, estimada con la demanda real | Cadena de Markov (25) |
| 5. **Validación de datos en la ingesta** y experimento de envenenamiento | Validación de datos (15) |

Todo el código vive en `services/modelos/` (`backtesting.py`, `recurrente.py`, `markov.py`) y
`services/ingesta/validacion.py`, con pruebas automáticas en `tests/`. Este notebook solo los usa.
""")

code(r"""
import sys, time, warnings
from pathlib import Path
warnings.filterwarnings("ignore")

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

RAIZ = Path.cwd().parent if Path.cwd().name == "notebooks" else Path.cwd()
for carpeta in ("services/modelos", "services/ingesta"):
    sys.path.insert(0, str(RAIZ / carpeta))

from series import serie_diaria, DIAS_ESP
from backtesting import (INGENUO, backtest, resumen, ingenuo_estacional, media_estacional, sarima_fijo,
                         origenes_walk_forward)
from recurrente import RedRecurrente, pronosticador_recurrente
import markov
import validacion
import torch

pd.set_option("display.width", 170)
pd.set_option("display.float_format", lambda x: f"{x:,.3f}")
plt.rcParams.update({"figure.dpi": 110, "axes.spines.top": False, "axes.spines.right": False})
AZUL, AMBAR, GRIS, VERDE, ROJO = "#4F46E5", "#F59E0B", "#94A3B8", "#16A34A", "#DC2626"

df = pd.read_csv(RAIZ / "data/clean/ventas_gamer_house_clean.csv", parse_dates=["fecha"])
y = serie_diaria(df)
print(f"{len(df):,} ventas limpias · serie diaria de {len(y)} días ({y.index.min():%d-%b-%Y} a {y.index.max():%d-%b-%Y})")
print(f"torch {torch.__version__} (CPU)")
""")

md(r"""
## 1. Validación honesta del pronóstico: backtesting walk-forward

**Por qué no se puede revolver el orden de una serie de tiempo.** Una validación cruzada normal (K-Fold con
barajeo) mezcla días de 2026 en el entrenamiento para "predecir" días de 2025: el modelo ve el futuro y el error
sale engañosamente bajo. En la vida real el dueño solo tiene el pasado.

**Walk-forward con ventana creciente:** en cada origen se entrena con todo lo anterior, se pronostican los
**7 días siguientes**, se mide el error y la ventana avanza 7 días. Se repite durante las **últimas 26 semanas**
(abr–sep 2026), con al menos un año de historia en cada origen. La prueba `test_el_pronosticador_nunca_ve_el_futuro`
comprueba que ningún modelo recibe datos posteriores al origen.
""")

code(r"""
H, SEMANAS = 7, 26
origenes = origenes_walk_forward(len(y), h=H, semanas=SEMANAS)
fig, ax = plt.subplots(figsize=(11, 3.2))
for k, o in enumerate(origenes[::3]):
    fila = len(origenes[::3]) - k
    ax.barh(fila, o, left=0, color="#C7D2FE", height=0.6)
    ax.barh(fila, H, left=o, color=AMBAR, height=0.6)
ax.set_yticks([]); ax.set_xlabel("día de la serie")
ax.set_title("Walk-forward: azul = entrenamiento (solo pasado) · ámbar = 7 días que se pronostican (se muestran 1 de cada 3 orígenes)")
plt.show()
print(f"{len(origenes)} orígenes: del {y.index[origenes[0]]:%d-%b-%Y} al {y.index[origenes[-1]]:%d-%b-%Y}; "
      f"entrenamiento mínimo {origenes[0]} días")
""")

md(r"""
**Modelos comparados con las mismas métricas:**

| Modelo | Idea |
|---|---|
| **Ingenuo estacional** | "El próximo lunes vendo lo mismo que el lunes pasado" (la referencia que exige la rúbrica) |
| Media de 4 semanas | Promedio de los últimos 4 días iguales (un ingenuo más estable) |
| **SARIMAX** (en producción) | SARIMA(0,0,0)(1,0,1)[7] + quincena, calor/vacaciones y aguinaldo; orden elegido en E3, coeficientes reestimados en cada origen |
| ARIMA(2,0,2) + constante | ARIMA clásico sin estacionalidad ni variables externas |
| **LSTM** y **GRU** | Redes recurrentes sencillas (sección 2), reentrenadas en cada origen |

**Métricas:** MAE y RMSE en pesos; **MASE** (MAE entre el error del ingenuo dentro del entrenamiento; < 1 = mejor
que repetir la semana pasada); **WAPE** (error total / venta total; no se usa MAPE porque hay días en $0) y sesgo.
""")

code(r"""
modelos = {
    INGENUO: ingenuo_estacional,
    "Media 4 semanas (mismo día)": media_estacional(4),
    "SARIMAX (producción)": sarima_fijo(0, 0, 1, 1, ["constante", "quincena", "calor_vacaciones", "aguinaldo_reyes"]),
    "ARIMA(2,0,2) + constante": sarima_fijo(2, 2, 0, 0, ["constante"]),
    "LSTM": pronosticador_recurrente("LSTM", semilla=0),
    "GRU": pronosticador_recurrente("GRU", semilla=0),
}
t0 = time.time()
detalle, puntos = backtest(y, modelos, h=H, semanas=SEMANAS)
print(f"Backtest: {len(origenes)} orígenes × {len(modelos)} modelos en {time.time() - t0:.0f} s")
tabla = resumen(detalle)
tabla
""")

code(r"""
fig, ejes = plt.subplots(1, 2, figsize=(13, 4.2), gridspec_kw={"width_ratios": [1.1, 1]})
orden = tabla["MAE"].sort_values(ascending=False)
colores = [GRIS if m in (INGENUO, "Media 4 semanas (mismo día)") else (AZUL if m.startswith("SARIMAX") else
           ("#A78BFA" if m in ("LSTM", "GRU") else "#64748B")) for m in orden.index]
ejes[0].barh(orden.index, orden.values, color=colores)
for i, v in enumerate(orden.values):
    ejes[0].text(v + 15, i, f"${v:,.0f}", va="center")
ejes[0].axvline(tabla.loc[INGENUO, "MAE"], color=ROJO, ls="--", lw=1)
ejes[0].set_title("Error absoluto medio por día (MAE, menor es mejor)")
ejes[0].set_xlim(0, orden.max() * 1.18)

semanal = detalle.pivot(index="origen", columns="modelo", values="MAE")
for m, c in [(INGENUO, GRIS), ("SARIMAX (producción)", AZUL), ("LSTM", "#A78BFA")]:
    ejes[1].plot(semanal.index, semanal[m], marker="o", ms=3, color=c, label=m)
ejes[1].set_title("MAE de cada semana pronosticada")
ejes[1].legend(frameon=False, fontsize=9)
ejes[1].tick_params(axis="x", rotation=30)
plt.tight_layout(); plt.show()
""")

code(r"""
sx, ing = tabla.loc["SARIMAX (producción)"], tabla.loc[INGENUO]
print(f"SARIMAX: MAE ${sx.MAE:,.0f} vs ingenuo ${ing.MAE:,.0f} → {sx.mejora_MAE_vs_ingenuo:.1%} menos error; "
      f"MASE {sx.MASE:.2f}; gana {sx.semanas_que_gana_al_ingenuo} semanas (prueba del signo p = {sx.p_valor_signo:.3f})")
real = puntos.pivot_table(index="fecha", columns="modelo", values="real", aggfunc="first").iloc[:, 0]
pron = puntos.pivot_table(index="fecha", columns="modelo", values="pronostico")
ultimas = real.index[-42:]
fig, ax = plt.subplots(figsize=(12, 3.6))
ax.plot(ultimas, real[ultimas], color="#0F172A", lw=1.6, label="Venta real")
ax.plot(ultimas, pron.loc[ultimas, "SARIMAX (producción)"], color=AZUL, lw=1.4, label="SARIMAX")
ax.plot(ultimas, pron.loc[ultimas, INGENUO], color=GRIS, lw=1.2, ls="--", label="Ingenuo estacional")
ax.set_title("Últimas 6 semanas del backtest: pronóstico hecho 1 a 7 días antes vs. lo que se vendió")
ax.legend(frameon=False, ncol=3); plt.show()
""")

md(r"""
### Conclusión del backtesting

* **El SARIMAX de producción sí supera al modelo ingenuo estacional** fuera de muestra: tiene alrededor de
  **20 % menos error absoluto**, un MASE cercano a 0.68 y gana en **18 de 26 semanas**. La prueba del signo
  (p ≈ 0.04) indica que no es suerte de unas cuantas semanas.
* Aun así el error es grande: un **WAPE cercano a 49 %**. Con 3 a 5 tickets diarios, la venta de un día tiene
  mucho ruido aleatorio que ningún modelo puede adivinar. El pronóstico sirve para **totales semanales y para
  detectar días fuertes**, no para atinarle al peso a un día suelto. Así se presenta en el panel: con rango
  probable, no como cifra exacta.
* El sesgo es ligeramente negativo (subestima unos $80 diarios), coherente con un negocio que crece. Es una
  señal para reentrenar seguido (sección 3).
""")

md(r"""
## 2. Modelo recurrente: LSTM y GRU contra ARIMA

**Qué resuelve una red recurrente.** Lee la serie día por día y guarda un **estado** (memoria) que resume lo
visto. Una RNN simple sufre el **desvanecimiento del gradiente**: al retropropagar el error por muchos pasos, el
gradiente se multiplica una y otra vez por números menores que 1 y la red "olvida" lo de hace varias semanas.
La **LSTM** agrega una celda de memoria con compuertas (olvido, entrada y salida) que deciden qué guardar y qué
borrar, así el gradiente fluye por la celda casi sin atenuarse. La **GRU** hace lo mismo con dos compuertas y
menos parámetros.

**Diseño (sencillo a propósito):** ventana de 28 días (venta estandarizada + día de la semana + quincena) → una
capa LSTM/GRU de 24 neuronas → se le pega el calendario de los 7 días a pronosticar → capa densa → 7 valores de
un golpe. Se entrena con Adam, recorte de gradiente y **paro temprano** con las últimas 8 semanas del historial
(en orden de tiempo, mínimo 20 épocas). Se reentrena en cada origen del backtest, igual que el ARIMA.

> **Hallazgo durante el desarrollo:** la primera versión validaba con solo 8 ventanas. La curva mostró que el
> error de validación era mínimo en la época 0, así que el paro temprano conservaba una red **casi sin
> entrenar**. Con 8 semanas de validación y un mínimo de 20 épocas la red sí aprende (gráfica de abajo) y su error
> bajó de $1,398 a ≈ $1,380. Revisar la curva de entrenamiento es parte de validar honestamente.
""")

code(r"""
red = RedRecurrente(tipo="LSTM", semilla=0).ajustar(y.iloc[:origenes[0]])
perdidas = np.array(red.historial_perdida)
parametros = sum(p.numel() for p in red.red.parameters())
fig, ax = plt.subplots(figsize=(9, 3.2))
ax.plot(perdidas[:, 0], color=AZUL, label="entrenamiento")
ax.plot(perdidas[:, 1], color=AMBAR, label="validación (últimas 8 semanas, en orden)")
ax.axvline(int(np.argmin(perdidas[:, 1])), color=GRIS, ls=":", label="mejor época (se conserva)")
ax.set_xlabel("época"); ax.set_ylabel("MSE (escala estandarizada)")
ax.set_title(f"Entrenamiento de la LSTM en el primer origen · {parametros:,} parámetros · paró en la época {red.epocas_usadas}")
ax.legend(frameon=False); plt.show()
""")

code(r"""
comparacion = tabla.loc[["SARIMAX (producción)", "GRU", "LSTM", "ARIMA(2,0,2) + constante", INGENUO],
                        ["MAE", "RMSE", "MASE", "WAPE", "sesgo", "semanas_que_gana_al_ingenuo"]]
# Robustez: la red depende de la semilla aleatoria; se repite la LSTM con 2 semillas más
t0 = time.time()
extra = {f"LSTM semilla {s}": pronosticador_recurrente("LSTM", semilla=s) for s in (1, 2)}
det_extra, _ = backtest(y, extra, h=H, semanas=SEMANAS)
maes = [tabla.loc["LSTM", "MAE"]] + list(det_extra.groupby("modelo")["MAE"].mean())
print(f"LSTM con 3 semillas: MAE {np.mean(maes):,.0f} ± {np.std(maes):,.0f} ({time.time() - t0:.0f} s)")
comparacion
""")

md(r"""
### Conclusión: LSTM/GRU contra ARIMA

* Con las mismas métricas y el mismo walk-forward, **la LSTM y la GRU le ganan al ARIMA(2,0,2) clásico**
  (entre 3 y 6 % menos MAE según el tipo de red y la semilla aleatoria) y al ingenuo, porque reciben el calendario (día de la semana, quincena) igual que el SARIMAX.
  El resultado es estable entre semillas aleatorias (ver el MAE ± desviación de arriba).
* **No le ganan al SARIMAX**, que además de ser más preciso es más barato (entrena en milisegundos, sin
  semilla aleatoria), da **intervalos de confianza** que la red no da y es explicable con sus coeficientes. Con
  ~600 días de una sola serie no hay datos suficientes para que la memoria larga de la LSTM rinda.
* **Decisión:** el SARIMAX se queda en producción. La LSTM tendría sentido con muchas tiendas o productos
  entrenando una sola red (más datos), o con variables externas abundantes.
""")

md(r"""
## 3. Deriva de datos y de modelo: ¿cuándo reentrenar?

La **deriva de datos** ocurre cuando cambia lo que entra (el negocio crece, cambian los precios). La **deriva
del modelo** ocurre cuando, por eso, el error sube con el tiempo. Se vigila el MASE semanal del backtest con una
media móvil de 4 semanas.
""")

code(r"""
mase_sem = detalle[detalle.modelo == "SARIMAX (producción)"].set_index("origen")["MASE"]
movil = mase_sem.rolling(4).mean()
crec = (y.iloc[-90:].mean() / y.iloc[-455:-365].mean() - 1)
fig, ax = plt.subplots(figsize=(11, 3.2))
ax.bar(mase_sem.index, mase_sem, width=5, color="#C7D2FE", label="MASE semanal")
ax.plot(movil.index, movil, color=AZUL, lw=2, label="media móvil 4 semanas")
ax.axhline(1, color=ROJO, ls="--", lw=1, label="MASE = 1 (igual que el ingenuo)")
ax.set_title("Vigilancia de deriva del SARIMAX en el backtest"); ax.legend(frameon=False, ncol=3)
plt.show()
print(f"Semanas con MASE > 1: {(mase_sem > 1).sum()} de {len(mase_sem)} · máximo de la media móvil: {movil.max():.2f}")
print(f"Crecimiento de la venta diaria promedio (últimos 90 días vs. mismo periodo del año anterior): {crec:+.1%}")
""")

md(r"""
**Regla de reentrenamiento adoptada:** reentrenar **cada mes** con todo el historial, y además de inmediato si la
media móvil de 4 semanas del MASE supera **1.0** (el modelo ya no le gana a repetir la semana pasada) o si la
venta promedio de 30 días se aleja más de 25 % de la del entrenamiento. En el backtest la media móvil nunca
cruzó 1 (máximo ≈ 0.86, solo 3 de 26 semanas sueltas con MASE > 1), pero la venta promedio creció ≈ 10 % contra el
mismo periodo del año anterior: sin reentrenar, el sesgo negativo crecería.
""")

md(r"""
## 4. Cadena de Markov: ciclo de vida del inventario de una refacción

**Por qué inventario y no clientes:** los tickets no traen un identificador de cliente, así que no se puede seguir
a una persona de "nuevo" a "perdido" sin inventar datos. El inventario **sí** se reconstruye con datos reales: la
**demanda diaria es la real** (unidades vendidas por día) y la política de surtido es la de la tienda.

Refacción analizada: **cambio de joystick (drift)**, la de más movimiento (≈ 7 por semana).
Política actual: *"cuando quedan 3 o menos, pido hasta tener 10; el proveedor tarda 2 días"*.

**Estados al cierre del día:** Suficiente (> 3 piezas) · Bajo (1 a 3) · Agotado (0).
**Propiedad de Markov:** el estado de mañana depende solo del de hoy (no de cómo se llegó a él). Es una
aproximación: también influye si hay un pedido en camino; por eso se valida fuera de muestra.
""")

code(r"""
PRODUCTO = "Cambio Joystick Drift Control"
demanda = markov.demanda_diaria(df, PRODUCTO)
sim = markov.simular_inventario(demanda, s=3, S=10, L=2)
P, conteos = markov.estimar_matriz(sim["estado"])
print(f"Demanda real: {demanda.sum()} piezas en {len(demanda)} días ({demanda.mean():.2f}/día). "
      f"Ventas perdidas por falta de pieza: {sim.perdidas.sum()} ({sim.perdidas.sum() / demanda.sum():.1%}).")
print("\nTransiciones observadas (hoy → mañana):")
display(conteos)
print("Matriz de transición estimada P (cada renglón suma 1):")
display(P.round(3))
""")

code(r"""
fig, ejes = plt.subplots(1, 2, figsize=(13, 3.8), gridspec_kw={"width_ratios": [1, 1.4]})
im = ejes[0].imshow(P.to_numpy(), cmap="Blues", vmin=0, vmax=1)
for i in range(3):
    for j in range(3):
        v = P.iat[i, j]
        ejes[0].text(j, i, f"{v:.2f}", ha="center", va="center", color="white" if v > 0.55 else "#0F172A", fontsize=12)
ejes[0].set_xticks(range(3), [f"mañana:\n{e}" for e in P.columns]); ejes[0].set_yticks(range(3), [f"hoy: {e}" for e in P.index])
ejes[0].set_title("Matriz de transición P")
hoy = sim["estado"].iloc[-1]
dist = markov.distribucion_n_pasos(P, hoy, 14)
for e, c in zip(markov.ESTADOS, [VERDE, AMBAR, ROJO]):
    ejes[1].plot(dist.index, dist[e], marker="o", ms=3, color=c, label=e)
ejes[1].set_title(f"Predicción a n días partiendo de hoy ({hoy}) · π_n = π_0 · P^n")
ejes[1].set_xlabel("días hacia adelante"); ejes[1].legend(frameon=False)
plt.tight_layout(); plt.show()
largo = markov.estacionaria(P)
print("Distribución a 1, 3 y 7 días:"); display(dist.loc[[1, 3, 7]].round(3))
print("Largo plazo (estacionaria):", (largo * 100).round(1).to_dict(), "% de los días")
print("Días esperados hasta agotarse:", markov.dias_esperados_hasta(P).round(1).to_dict())
""")

md(r"""
### Validación fuera de muestra y comparación de políticas

Se estima P con el **primer 80 %** de los días y se compara su predicción de largo plazo con lo que realmente pasó
en el **último 20 %**. Luego se usa la misma maquinaria para comparar políticas de surtido con la misma demanda.
""")

code(r"""
corte = int(len(sim) * 0.8)
P80, _ = markov.estimar_matriz(sim["estado"].iloc[:corte])
validacion_mk = pd.DataFrame({"predicho con el 80 %": markov.estacionaria(P80),
                              "observado en el 20 % final": sim["estado"].iloc[corte:].value_counts(normalize=True)
                              .reindex(markov.ESTADOS, fill_value=0)})
display((validacion_mk * 100).round(1).astype(str) + " %")

politicas = []
for s_, S_ in [(3, 10), (4, 12), (4, 14), (6, 16)]:
    sm = markov.simular_inventario(demanda, s=s_, S=S_, L=2)
    Pm, _ = markov.estimar_matriz(sm["estado"])
    politicas.append({"política": f"pedir hasta {S_} cuando quedan ≤ {s_}",
                      "días agotado (largo plazo)": markov.estacionaria(Pm)["Agotado"],
                      "ventas perdidas": int(sm.perdidas.sum()), "pedidos al proveedor": int((sm.pedido > 0).sum()),
                      "piezas en promedio en la tienda": sm.stock_cierre.mean()})
tabla_politicas = pd.DataFrame(politicas).set_index("política")
tabla_politicas["días agotado (largo plazo)"] = (tabla_politicas["días agotado (largo plazo)"] * 100).round(1).astype(str) + " %"
tabla_politicas.round(1)
""")

md(r"""
### Interpretación para el negocio

* Con la política actual el joystick está **agotado alrededor de 4 % de los días** y se perdieron **26 ventas**
  (≈ $7,300 en reparaciones que se fueron a otro lado). Desde "Bajo" hay **12.5 % de probabilidad de amanecer
  agotado al día siguiente**.
* La predicción a n pasos converge en **2 o 3 días**: lo que pase hoy deja de importar rápido, porque el pedido
  llega en 2 días.
* **Validación:** con el 80 % de los datos la cadena predice ≈ 4 % de días agotados y en el 20 % final se
  observaron ≈ 6 %. El modelo **subestima ligeramente** porque la demanda creció al final (otra vez deriva).
* **Recomendación:** pedir hasta **14** cuando queden **4** reduce los días agotados a ≈ 1 % y las ventas perdidas
  de 26 a 4, con unas 2.5 piezas más en promedio en la tienda (8 contra 5.5) y hasta **menos pedidos** al
  proveedor (58 contra 78). Es el mismo consejo que da el panel ("surte antes de la quincena"), ahora con números.
""")

md(r"""
## 5. Validación de datos en la ingesta: la misma defensa para analítica y seguridad

Hasta E3, la API guardaba todo y el worker "arreglaba" lo imposible (imputaba la mediana en lugar de un 999).
Eso es cómodo, pero es una puerta de **envenenamiento de datos**: quien tenga acceso a la API puede meter ventas
falsas que terminan entrenando el pronóstico. En E4, `services/ingesta/validacion.py` **rechaza** lo imposible
antes de que llegue a `raw/` (10 reglas, R1 a R10) y lo guarda aparte en `rechazados/` con su motivo.
""")

code(r"""
import csv
filas = [(i + 2, f) for i, f in enumerate(csv.DictReader(open(RAIZ / "data/raw/ventas_gamer_house_raw.csv", encoding="utf-8-sig")))]
aceptadas, rechazadas = validacion.separar(filas, hoy=pd.Timestamp("2026-10-01").date())
print(f"Bitácora histórica: {len(filas):,} registros → {len(aceptadas):,} aceptados, {len(rechazadas)} rechazados")
display(pd.Series([m for r in rechazadas for m in r["motivos"]]).value_counts().rename("registros").to_frame())

ataque = [
    {"id_ticket": "GH-90001", "fecha": "2026-09-30", "hora": "13:00", "producto": "Consola Seminueva Reacondicionada (PS4/Switch/Series S)",
     "categoria": "Consola", "unidades": "50", "precio_unitario": "99999", "costo_unitario": "1", "total": "4999950"},
    {"id_ticket": "GH-90002", "fecha": "2027-01-15", "hora": "12:00", "producto": "Cambio Joystick Drift Control",
     "categoria": "Reparación", "unidades": "1", "precio_unitario": "280", "costo_unitario": "65", "total": "280"},
    {"id_ticket": "GH-90003", "fecha": "2026-09-30", "hora": "03:30", "producto": "PlayStation 6 Pro (filtrada)",
     "categoria": "Consola", "unidades": "-20", "precio_unitario": "25000", "costo_unitario": "0", "total": "-500000"},
]
pd.DataFrame([{"id": r["id_ticket"], "motivos": "; ".join(validacion.motivos_rechazo(r, pd.Timestamp("2026-10-01").date()))}
              for r in ataque]).set_index("id")
""")

md(r"""
### Experimento de envenenamiento: ¿qué le pasa al pronóstico si los datos falsos entran?

Se simula a un atacante (o un error de captura masivo) que mete, durante las últimas 2 semanas, 3 ventas de
consola a **$99,999** cada día (registros que la regla R7 rechaza). Se entrena el SARIMAX con y sin esos datos y
se compara su pronóstico de la semana siguiente contra lo que realmente se vendió.
""")

code(r"""
o = len(y) - 7
entreno, real_sig = y.iloc[:o], y.iloc[o:]
envenenado = entreno.copy()
envenenado.iloc[-14:] += 3 * 99_999
sarimax = sarima_fijo(0, 0, 1, 1, ["constante", "quincena", "calor_vacaciones", "aguinaldo_reyes"])
limpio_p = sarimax(entreno, real_sig.index)
veneno_p = sarimax(envenenado, real_sig.index)
exp = pd.DataFrame({"venta real": real_sig.values, "pronóstico con validación": limpio_p,
                    "pronóstico envenenado": veneno_p}, index=real_sig.index.strftime("%a %d-%b"))
display(exp.round(0))
print(f"Total de la semana: real ${real_sig.sum():,.0f} · con validación ${limpio_p.sum():,.0f} · "
      f"envenenado ${veneno_p.sum():,.0f} ({veneno_p.sum() / real_sig.sum():.0f} veces lo real)")
""")

md(r"""
**Conclusión.** Sin validación, 14 días de datos falsos inflan el pronóstico semanal a ≈ **32 veces** lo que
realmente se vendió: el panel le diría al dueño que surta como si fuera diciembre y él compraría mercancía que no
va a vender. Con las reglas de la ingesta esos registros **nunca llegan al modelo**. Por eso esta validación es
a la vez un control de **calidad de datos** y un control de **seguridad**; se complementa con la llave de API
(solo clientes autorizados pueden enviar) y con el límite de peticiones (nadie puede inundar la ingesta).

## Resumen de E4 (analítica)

| Criterio | Resultado |
|---|---|
| Backtesting walk-forward | SARIMAX supera al ingenuo estacional: ≈ 20 % menos MAE, gana 18 de 26 semanas (p ≈ 0.04) |
| LSTM/GRU vs ARIMA | La red le gana al ARIMA clásico pero no al SARIMAX; el SARIMAX se queda en producción |
| Cadena de Markov | Matriz estimada con la demanda real; con la política actual hay ≈ 4 % de días agotados y la recomendada baja a ≈ 1 % |
| Validación en la ingesta | 10 reglas; rechaza los 25 registros imposibles del histórico y frena el envenenamiento |
""")

nb["cells"] = C
nb["metadata"]["kernelspec"] = {"name": "python3", "display_name": "Python 3", "language": "python"}
nb["metadata"]["language_info"] = {"name": "python"}
nbf.write(nb, "E4_Validacion_LSTM_Markov.ipynb")
print("notebook escrito")
