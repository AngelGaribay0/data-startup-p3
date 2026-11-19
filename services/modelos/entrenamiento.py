"""
Entrenamiento y evaluación de los modelos de E3 (lo usan entrenar.py y el notebook de E3).

* Pronóstico: selección del orden SARIMA por AIC y validación con orígenes móviles (sin revolver el tiempo).
* Clasificador: Naive Bayes, KNN, árbol y SVM con validación cruzada temporal (TimeSeriesSplit);
  el umbral de decisión se calibra con probabilidades fuera de muestra para maximizar F1.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from clasificador import CARACTERISTICAS, construir_caracteristicas, etiquetas
from sarima import SARIMA, buscar_orden
from series import matriz_diseno, metricas

EXOGENAS = ["constante", "quincena", "calor_vacaciones", "aguinaldo_reyes"]
HORIZONTE_VALIDACION = 14
VENTANA_VALIDACION = 182  # últimos 6 meses: 13 orígenes de 14 días


# =============================================================================== pronóstico
def seleccionar_sarima(y: pd.Series, columnas=EXOGENAS, **rangos) -> tuple[SARIMA, pd.DataFrame]:
    X = matriz_diseno(y.index)
    tabla = buscar_orden(y, X, columnas, **rangos)
    r = tabla.iloc[0]
    modelo = SARIMA(int(r.p), int(r.q), int(r.P), int(r.Q), 7, list(columnas)).ajustar(y, X)
    return modelo, tabla


def validar_pronostico(y: pd.Series, candidatos: dict, h=HORIZONTE_VALIDACION, ventana=VENTANA_VALIDACION) -> pd.DataFrame:
    """
    Orígenes móviles: se entrena con todo lo anterior al origen, se pronostican h días y se avanza h días.
    candidatos = {nombre: (p, q, P, Q, columnas)}. Incluye el modelo ingenuo estacional como referencia.
    """
    X = matriz_diseno(y.index)
    origenes = list(range(len(y) - ventana, len(y) - h + 1, h))
    filas = []
    for o in origenes:
        yt, Xt, yv, Xv = y.iloc[:o], X.iloc[:o], y.iloc[o:o + h], X.iloc[o:o + h]
        for nombre, (p, q, P, Q, cols) in candidatos.items():
            m = SARIMA(p, q, P, Q, 7, list(cols)).ajustar(yt, Xt)
            pr = m.pronosticar(yt, Xt, Xv)
            met = metricas(yv, pr["pronostico"])
            met["cobertura_95"] = float(((yv >= pr["limite_inferior"]) & (yv <= pr["limite_superior"])).mean())
            filas.append({"modelo": nombre, "origen": yv.index[0], **met})
        ingenuo = np.tile(yt.iloc[-7:].to_numpy(), h // 7 + 1)[:h]
        filas.append({"modelo": "Ingenuo estacional (semana pasada)", "origen": yv.index[0],
                      **metricas(yv, ingenuo), "cobertura_95": np.nan})
    detalle = pd.DataFrame(filas)
    resumen = detalle.groupby("modelo")[["RMSE", "MAE", "cobertura_95"]].mean().sort_values("RMSE")
    resumen["origenes"] = len(origenes)
    return resumen


# ============================================================================ clasificador
def modelos_candidatos(random_state: int = 0) -> dict:
    from sklearn.naive_bayes import GaussianNB
    from sklearn.neighbors import KNeighborsClassifier
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    from sklearn.svm import SVC
    from sklearn.tree import DecisionTreeClassifier
    return {
        "Naive Bayes": (make_pipeline(StandardScaler(), GaussianNB()),
                        {"gaussiannb__var_smoothing": [1e-9, 1e-6, 1e-3]}),
        "KNN": (make_pipeline(StandardScaler(), KNeighborsClassifier()),
                {"kneighborsclassifier__n_neighbors": [5, 11, 21, 41],
                 "kneighborsclassifier__weights": ["uniform", "distance"]}),
        "Árbol de decisión": (DecisionTreeClassifier(class_weight="balanced", random_state=random_state),
                              {"max_depth": [2, 3, 4, 5, 8], "min_samples_leaf": [5, 10, 20]}),
        "SVM (RBF)": (make_pipeline(StandardScaler(),
                                    SVC(class_weight="balanced", probability=True, random_state=random_state)),
                      {"svc__C": [0.1, 1, 10], "svc__gamma": ["scale", 0.01]}),
    }


def datos_clasificacion(y: pd.Series, dias_prueba: int = 120):
    X = construir_caracteristicas(y).iloc[28:]  # los primeros 28 días no tienen media_28
    ys = y.loc[X.index]
    Xe, Xp, ye_, yp_ = X.iloc[:-dias_prueba], X.iloc[-dias_prueba:], ys.iloc[:-dias_prueba], ys.iloc[-dias_prueba:]
    umbral = float(ye_.quantile(0.75))  # percentil 75 solo del entrenamiento
    return Xe, Xp, etiquetas(ye_, umbral), etiquetas(yp_, umbral), umbral


def umbral_por_f1(estimador, X: pd.DataFrame, y: pd.Series, n_splits: int = 5) -> tuple[float, float]:
    """
    Umbral de probabilidad que maximiza F1 con predicciones fuera de muestra (validación temporal).
    Devuelve (umbral, F1 fuera de muestra con ese umbral). Solo usa datos de entrenamiento.
    """
    from sklearn.base import clone
    from sklearn.metrics import f1_score
    from sklearn.model_selection import TimeSeriesSplit
    probas, reales = [], []
    for tr, va in TimeSeriesSplit(n_splits).split(X):
        m = clone(estimador).fit(X.iloc[tr], y.iloc[tr])
        probas.extend(m.predict_proba(X.iloc[va])[:, 1])
        reales.extend(y.iloc[va])
    probas, reales = np.array(probas), np.array(reales)
    candidatos = np.round(np.linspace(0.05, 0.95, 91), 2)
    f1s = [f1_score(reales, (probas >= t).astype(int), zero_division=0) for t in candidatos]
    i = int(np.argmax(f1s))
    return float(candidatos[i]), float(f1s[i])


def metricas_clase(y_real, y_pred) -> dict:
    from sklearn.metrics import accuracy_score, confusion_matrix, f1_score, precision_score, recall_score
    tn, fp, fn, tp = confusion_matrix(y_real, y_pred, labels=[0, 1]).ravel()
    return {"exactitud": accuracy_score(y_real, y_pred),
            "precision": precision_score(y_real, y_pred, zero_division=0),
            "recall": recall_score(y_real, y_pred, zero_division=0),
            "F1": f1_score(y_real, y_pred, zero_division=0),
            "VN": int(tn), "FP": int(fp), "FN": int(fn), "VP": int(tp)}


def comparar_clasificadores(y: pd.Series, dias_prueba: int = 120):
    """
    Ajusta los 4 modelos con GridSearch temporal y calibra su umbral (solo con entrenamiento).
    Las métricas del conjunto de prueba (últimos días) son solo para reportar: NO se usan para elegir.
    """
    import warnings
    warnings.filterwarnings("ignore", category=FutureWarning)  # aviso de sklearn ≥1.9 sobre SVC(probability)
    from sklearn.model_selection import GridSearchCV, TimeSeriesSplit
    Xe, Xp, ye, yp, umbral_venta = datos_clasificacion(y, dias_prueba)
    filas, ajustados = [], {}
    for nombre, (est, malla) in modelos_candidatos().items():
        gs = GridSearchCV(est, malla, cv=TimeSeriesSplit(5), scoring="f1").fit(Xe, ye)
        mejor = gs.best_estimator_
        t, f1_oof = umbral_por_f1(mejor, Xe, ye)
        proba = mejor.predict_proba(Xp)[:, 1]
        filas.append({"modelo": nombre, "umbral": 0.5, "F1_validacion": gs.best_score_,
                      **metricas_clase(yp, (proba >= 0.5).astype(int))})
        filas.append({"modelo": nombre, "umbral": t, "F1_validacion": f1_oof,
                      **metricas_clase(yp, (proba >= t).astype(int))})
        ajustados[nombre] = {"estimador": mejor, "umbral_decision": t, "parametros": gs.best_params_,
                             "F1_validacion": f1_oof}
    # Referencia sin aprendizaje: la regla que usaría el dueño ("sábado o quincena = día fuerte")
    regla = lambda X: ((X["sabado"] == 1) | (X["quincena"] == 1)).astype(int)  # noqa: E731
    filas.append({"modelo": "Regla del negocio: sábado o quincena", "umbral": np.nan,
                  "F1_validacion": metricas_clase(ye, regla(Xe))["F1"], **metricas_clase(yp, regla(Xp))})
    tabla = pd.DataFrame(filas)
    return tabla, ajustados, {"umbral_venta_alta": umbral_venta, "dias_prueba": dias_prueba,
                              "tasa_alta_prueba": float(yp.mean())}


def entrenar_final(y: pd.Series, estimador, parametros: dict):
    """Reentrena el modelo elegido con TODOS los días (el umbral de venta se recalcula con todo el histórico)."""
    from sklearn.base import clone
    X = construir_caracteristicas(y).iloc[28:]
    umbral_venta = float(y.loc[X.index].quantile(0.75))
    modelo = clone(estimador).set_params(**parametros).fit(X, etiquetas(y.loc[X.index], umbral_venta))
    return modelo, umbral_venta, CARACTERISTICAS


def mejor_por_validacion(ajustados: dict) -> str:
    """El ganador se elige por el F1 fuera de muestra del ENTRENAMIENTO, nunca por el de prueba."""
    return max(ajustados, key=lambda n: ajustados[n]["F1_validacion"])
