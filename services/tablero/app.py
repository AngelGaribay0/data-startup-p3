"""
E1 · Dashboard Empresarial: Gamer House Colima
Lee los datos depurados desde AWS S3 (zona clean/) con credenciales fuera del código (archivo .env /
variables de entorno) e incluye respaldo automático local (data/clean/) para pruebas sin conexión.

Cumple con los criterios de la Rúbrica E1 (Cómputo en la Nube + Analítica de Datos):
- Reporte auditable de limpieza de los 5 tipos de error (leído de clean/reporte_limpieza.json).
- 4 KPIs: Ventas del periodo, Ticket promedio, Producto estrella y Variación vs semana anterior.
- 6 visualizaciones; CADA TÍTULO SE CALCULA CON LOS DATOS FILTRADOS y responde una pregunta con un hallazgo:
  1. Líneas (tendencia de ventas semanales y picos estacionales)
  2. Histograma (distribución del ticket con Regla de Sturges)
  3. Mapa de calor (ingreso promedio por día de la semana y hora)
  4. Dispersión (horas de taller vs ganancia neta por ticket)
  5. Análisis espectral con FFT (ciclos de 7 y 15 días)
  6. Barras horizontales (ganancia neta acumulada por producto/servicio)
- Tablero v3 (E3): pronóstico de 7 a 30 días con banda de confianza y alerta de días de alta demanda,
  calculados por la API de modelos en la nube (MODELOS_API_URL: /pronostico y /clasificar).
- Tablero v2 (E2): línea de tendencia de la regresión por mínimos cuadrados y descomposición de la serie
  (tendencia + estacionalidad semanal + residuo), calculadas con services/modelos/series.py.
- 3 recomendaciones de negocio escritas para el dueño de Gamer House Colima.

Ejecutar desde la raíz del repositorio:  streamlit run services/tablero/app.py
"""
import io
import json
import os
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import requests
import seaborn as sns
import streamlit as st

RAIZ = Path(__file__).resolve().parents[2]
import sys  # noqa: E402
sys.path.insert(0, str(RAIZ / "services" / "modelos"))
from series import ajustar_regresion, descomposicion_clasica  # noqa: E402

try:  # Carga .env de la raíz del repositorio (excluido en .gitignore)
    from dotenv import load_dotenv
    load_dotenv(RAIZ / ".env")
except ImportError:
    pass

st.set_page_config(
    page_title="Gamer House Colima · Tablero de Decisiones",
    page_icon="🎮",
    layout="wide",
)

DIAS_ESP = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]
REFACCIONES_QUINCENA = {  # producto -> (singular, plural)
    "Cambio Joystick Drift Control": ("joystick para drift", "joysticks para drift"),
    "Reemplazo Puerto HDMI Consola": ("puerto HDMI", "puertos HDMI"),
    "Cambio Centro de Carga USB-C Switch": ("centro de carga USB-C de Switch", "centros de carga USB-C de Switch"),
}


def plural_dia(i: int) -> str:
    nombre = DIAS_ESP[i].lower()
    return nombre + "s" if nombre.endswith("o") else nombre


def mxn(valor: float) -> str:
    return f"-${abs(valor):,.0f}" if valor < 0 else f"${valor:,.0f}"


def mxn_signo(valor: float) -> str:
    return ("+" if valor >= 0 else "") + mxn(valor)


# ==============================================================================
# 1. CARGA DESDE AWS S3 (ZONA clean/) SIN CREDENCIALES EN EL CÓDIGO
# ==============================================================================
@st.cache_data(ttl=60)  # 1 minuto: un CSV nuevo aparece en el tablero en menos de 5 minutos
def cargar_datos_clean():
    """
    Lee s3://<bucket>/clean/ventas_gamer_house_clean.csv usando las variables de entorno
    (AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY, AWS_DEFAULT_REGION, S3_BUCKET_NAME).
    Si no hay bucket configurado o falla la conexión, usa la copia local de data/clean/.
    Devuelve (DataFrame, origen, reporte_de_limpieza | None).
    """
    bucket = os.getenv("S3_BUCKET_NAME") or os.getenv("AWS_S3_BUCKET", "")
    s3_key = os.getenv("AWS_S3_CLEAN_KEY", "clean/ventas_gamer_house_clean.csv")
    reporte_key = s3_key.rsplit("/", 1)[0] + "/reporte_limpieza.json"

    if bucket:
        try:
            import boto3
            s3 = boto3.client(
                "s3",
                region_name=os.getenv("AWS_DEFAULT_REGION") or os.getenv("AWS_REGION", "us-east-1"),
            )
            obj = s3.get_object(Bucket=bucket, Key=s3_key)
            df = pd.read_csv(io.BytesIO(obj["Body"].read()), parse_dates=["fecha"])
            reporte = None
            try:
                reporte = json.loads(s3.get_object(Bucket=bucket, Key=reporte_key)["Body"].read())
            except Exception:
                pass
            return df, f"AWS S3 (s3://{bucket}/{s3_key})", reporte
        except Exception as e:
            st.warning(f"No se pudo leer de S3 ({e}). Usando copia local de clean/.")

    for ruta in (RAIZ / "data" / "clean" / "ventas_gamer_house_clean.csv",
                 Path("ventas_gamer_house_clean.csv")):
        if ruta.exists():
            df = pd.read_csv(ruta, parse_dates=["fecha"])
            ruta_rep = ruta.with_name("reporte_limpieza.json")
            reporte = json.loads(ruta_rep.read_text(encoding="utf-8")) if ruta_rep.exists() else None
            return df, "Local (respaldo de desarrollo: data/clean/)", reporte

    st.error("No se encontró ventas_gamer_house_clean.csv. Ejecuta primero: python generar_ventas.py")
    st.stop()


df, origen_datos, reporte_limpieza = cargar_datos_clean()

# ==============================================================================
# BARRA LATERAL: FILTROS Y AUDITORÍA DE LIMPIEZA
# ==============================================================================
st.sidebar.title("🎮 Gamer House Colima")
st.sidebar.caption(f"📡 **Origen de datos:** `{origen_datos}`")

min_fecha, max_fecha = df["fecha"].min().date(), df["fecha"].max().date()
rango_fechas = st.sidebar.date_input(
    "Periodo de análisis:", value=(min_fecha, max_fecha), min_value=min_fecha, max_value=max_fecha
)
categorias_disp = sorted(df["categoria"].unique())
cats_sel = st.sidebar.multiselect("Categorías del negocio:", options=categorias_disp, default=categorias_disp)

df_f = df[df["categoria"].isin(cats_sel)].copy()
if isinstance(rango_fechas, (list, tuple)) and len(rango_fechas) == 2:
    f_ini, f_fin = pd.to_datetime(rango_fechas[0]), pd.to_datetime(rango_fechas[1])
    df_f = df_f[(df_f["fecha"] >= f_ini) & (df_f["fecha"] <= f_fin)]

if df_f.empty:
    st.warning("No hay datos para los filtros seleccionados.")
    st.stop()

st.sidebar.markdown("---")
st.sidebar.subheader("🧹 Auditoría de Limpieza (`raw/` → `clean/`)")
# Formato del worker: {"ultima_carga": {...}, "acumulado": {...}}; también acepta el formato plano de E1
_rep = reporte_limpieza or {}
r = {"registros_raw": 0, "registros_clean": len(df), "duplicados_eliminados": 0, "nulos_imputados": 0,
     "negativos_corregidos": 0, "atipicos_corregidos": 0, "formato_normalizado": 0, "totales_inconsistentes": 0,
     **_rep.get("acumulado", _rep if "ultima_carga" not in _rep else {})}
st.sidebar.markdown(f"""
**Historial acumulado**
* **Registros en `raw/`:** `{r['registros_raw']:,}`
* **Registros limpios en `clean/`:** `{r['registros_clean']:,}`
* **1. Duplicados eliminados:** `{r['duplicados_eliminados']}` filas
* **2. Faltantes (`NaN`) imputados:** `{r['nulos_imputados']}` registros
* **3. Errores lógicos (`< 0`) corregidos:** `{r['negativos_corregidos']}` registros
* **4. Atípicos (`999`) corregidos:** `{r['atipicos_corregidos']}` registros
* **5. Formato de texto normalizado:** `{r['formato_normalizado']}` registros
* **Totales mal multiplicados recalculados:** `{r['totales_inconsistentes']}` registros
""")
if "ultima_carga" in _rep:
    u = _rep["ultima_carga"]
    corregidos = sum(int(u.get(k, 0)) for k in ("duplicados_eliminados", "nulos_imputados", "negativos_corregidos",
                                                "atipicos_corregidos", "formato_normalizado", "totales_inconsistentes"))
    st.sidebar.caption(f"🕒 **Última carga:** `{u.get('archivo', '—')}` · {u.get('registros_clean', 0)} ventas, "
                       f"{corregidos} errores corregidos · {str(u.get('procesado_en', ''))[:16].replace('T', ' ')} UTC")

# ==============================================================================
# ENCABEZADO Y 4 INDICADORES CLAVE (KPIs)
# ==============================================================================
st.title("🎮 Gamer House Colima — Tablero de Decisiones de Negocio")
st.markdown("**Resumen ejecutivo en 30 segundos:** ventas de videojuegos, consolas seminuevas, "
            "accesorios y taller de reparación.")

ventas_periodo = df_f["total"].sum()
df_activos = df_f[df_f["unidades"] > 0]
ticket_promedio = df_activos["total"].mean() if len(df_activos) else 0.0

ventas_por_prod = df_f.groupby("producto")["total"].sum().sort_values(ascending=False)
producto_estrella, monto_estrella = ventas_por_prod.index[0], ventas_por_prod.iloc[0]

fecha_max_f = df_f["fecha"].max()
ult_sem = df_f[df_f["fecha"] > fecha_max_f - pd.Timedelta(days=7)]["total"].sum()
prev_sem = df_f[(df_f["fecha"] > fecha_max_f - pd.Timedelta(days=14)) &
                (df_f["fecha"] <= fecha_max_f - pd.Timedelta(days=7))]["total"].sum()
variacion_sem_pct = (ult_sem - prev_sem) / prev_sem * 100 if prev_sem > 0 else 0.0

col1, col2, col3, col4 = st.columns(4)
col1.metric("💰 Ventas del Periodo", f"{mxn(ventas_periodo)} MXN")
col2.metric("🧾 Ticket Promedio por Venta", f"{mxn(ticket_promedio)} MXN")
col3.metric("⭐ Producto / Servicio Estrella",
            producto_estrella if len(producto_estrella) <= 30 else producto_estrella[:28] + "…",
            f"{mxn(monto_estrella)} MXN")
col4.metric("📈 Última Semana vs. Anterior", f"{mxn(ult_sem)} MXN", f"{variacion_sem_pct:+.1f}%")

st.markdown("---")

# ==============================================================================
# TABLERO v3 (E3): PRONÓSTICO Y ALERTA DE DÍAS FUERTES DESDE LA API DE MODELOS
# ==============================================================================
MODELOS_API_URL = os.getenv("MODELOS_API_URL", "http://localhost:8001").rstrip("/")


@st.cache_data(ttl=120, show_spinner=False)
def consultar_modelos(ruta: str, params: tuple):
    r = requests.get(f"{MODELOS_API_URL}{ruta}", params=dict(params), timeout=15)
    r.raise_for_status()
    return r.json()


st.header("🔮 ¿Cuánto voy a vender y qué días necesito más refacciones?")
horizonte = st.slider("Días a pronosticar", min_value=7, max_value=30, value=14, step=1)
try:
    pron = consultar_modelos("/pronostico", (("dias", horizonte),))
    clas = consultar_modelos("/clasificar", (("dias", min(horizonte, 14)),))
except requests.RequestException as e:
    st.warning(f"La API de modelos no respondió ({MODELOS_API_URL}): {e}. El resto del tablero sigue funcionando.")
else:
    tabla_p = pd.DataFrame(pron["pronostico"])
    tabla_p["fecha"] = pd.to_datetime(tabla_p["fecha"])
    dias_fuertes = [d for d in clas["dias"] if d["dia_alta_demanda"]]
    k1, k2, k3 = st.columns(3)
    semana, todo = pron["totales"]["proximos_7_dias"], pron["totales"]["horizonte"]
    k1.metric("Venta esperada próximos 7 días", f"{mxn(semana['total'])} MXN",
              f"rango 95%: {mxn(semana['limite_inferior'])} – {mxn(semana['limite_superior'])}", delta_color="off")
    k2.metric(f"Venta esperada {horizonte} días", f"{mxn(todo['total'])} MXN",
              f"rango 95%: {mxn(todo['limite_inferior'])} – {mxn(todo['limite_superior'])}", delta_color="off")
    k3.metric("Días de alta demanda (próx. 14)", f"{len(dias_fuertes)}",
              ", ".join(f"{d['dia_semana'][:3]} {d['fecha'][8:]}" for d in dias_fuertes[:5]) or "ninguno", delta_color="off")

    c_p, c_c = st.columns([2, 1])
    with c_p:
        dia_top = tabla_p.loc[tabla_p["venta_esperada"].idxmax()]
        st.subheader(f"El día más fuerte será el {dia_top['fecha'].strftime('%d/%m')} ({dia_top['dia_semana'].lower()}): "
                     f"≈{mxn(dia_top['venta_esperada'])} MXN")
        # El pronóstico es de TODO el negocio: la historia se dibuja sin los filtros de la barra lateral
        historia = df.groupby("fecha")["total"].sum().iloc[-42:]
        fig_p, ax_p = plt.subplots(figsize=(10, 4))
        ax_p.plot(historia.index, historia.values, color="#94a3b8", lw=1.2, label="Venta real (últimas 6 semanas)")
        ax_p.plot(tabla_p["fecha"], tabla_p["venta_esperada"], color="#1d4ed8", lw=2.4, marker="o", ms=3,
                  label="Pronóstico")
        ax_p.fill_between(tabla_p["fecha"], tabla_p["limite_inferior"], tabla_p["limite_superior"], color="#1d4ed8",
                          alpha=0.15, label=f"Banda de confianza {pron['nivel_confianza']:.0%}")
        for d in dias_fuertes:
            ax_p.axvline(pd.Timestamp(d["fecha"]), color="#dc2626", alpha=0.25, lw=6)
        ax_p.set_title(f"Pronóstico {pron['modelo']} (v{str(pron['version']).lstrip('v')}) · franjas rojas = alerta de día fuerte",
                       fontweight="bold", fontsize=10)
        ax_p.yaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: mxn(v)))
        ax_p.legend(fontsize=8, loc="upper left")
        plt.tight_layout()
        st.pyplot(fig_p)
    with c_c:
        st.subheader("Alerta para surtir y reforzar turno")
        alerta = pd.DataFrame(clas["dias"])[["fecha", "dia_semana", "probabilidad_alta", "dia_alta_demanda"]]
        alerta["¿Día fuerte?"] = np.where(alerta["dia_alta_demanda"], "🔴 Sí", "—")
        alerta["Probabilidad"] = (alerta["probabilidad_alta"] * 100).round(0).astype(int).astype(str) + "%"
        st.dataframe(alerta[["fecha", "dia_semana", "Probabilidad", "¿Día fuerte?"]].rename(
            columns={"fecha": "Fecha", "dia_semana": "Día"}), hide_index=True, use_container_width=True)
        st.caption(f"Día fuerte = venta mayor a {mxn(clas['venta_alta_si_supera_mxn'])} MXN. Modelo: {clas['modelo']} "
                   f"({clas['version']}). Datos hasta {pron['datos_hasta']}. Fuente: {MODELOS_API_URL}")

st.markdown("---")

# ==============================================================================
# CÁLCULOS QUE ALIMENTAN LOS TÍTULOS (cada título es un hallazgo con los datos filtrados)
# ==============================================================================
# Serie diaria completa: los días sin ventas cuentan como $0 (necesario para la FFT y los promedios)
serie_diaria = df_f.groupby("fecha")["total"].sum().reindex(
    pd.date_range(df_f["fecha"].min(), df_f["fecha"].max(), freq="D"), fill_value=0.0)
serie_semanal = df_f.set_index("fecha").resample("W")["total"].sum()
n_sem = len(serie_semanal)
k = max(1, min(8, (n_sem - 2) // 2))
if n_sem >= 6:  # se excluyen semanas incompletas en los extremos
    inicio, fin = serie_semanal.iloc[1:1 + k].mean(), serie_semanal.iloc[-1 - k:-1].mean()
    crecimiento = (fin / inicio - 1) * 100 if inicio > 0 else 0.0
else:
    crecimiento = 0.0
ventas_mes = df_f.groupby(df_f["fecha"].dt.month)["total"].sum() / df_f.groupby(df_f["fecha"].dt.month)["fecha"].nunique()
meses_nombre = {1: "enero", 2: "febrero", 3: "marzo", 4: "abril", 5: "mayo", 6: "junio", 7: "julio",
                8: "agosto", 9: "septiembre", 10: "octubre", 11: "noviembre", 12: "diciembre"}
top_meses = [meses_nombre[m] for m in ventas_mes.sort_values(ascending=False).index[:3]]

por_dia = serie_diaria.groupby(serie_diaria.index.dayofweek).mean()
dia_top, dia_low = por_dia.idxmax(), por_dia.idxmin()
pct_top_vs_low = (por_dia[dia_top] / por_dia[dia_low] - 1) * 100
pct_low_vs_top = (1 - por_dia[dia_low] / por_dia[dia_top]) * 100

es_quincena = serie_diaria.index.day.isin([15, 16, 30, 31, 1])
efecto_quincena = ((serie_diaria[es_quincena].mean() / serie_diaria[~es_quincena].mean() - 1) * 100
                   if es_quincena.any() and (~es_quincena).any() else 0.0)

plt.style.use("seaborn-v0_8-whitegrid")
plt.rcParams["text.parse_math"] = False  # los "$" de los montos no son fórmulas
c1, c2 = st.columns(2)

# --- 1. Líneas -----------------------------------------------------------------
with c1:
    tendencia_txt = f"crecen {crecimiento:.0f}%" if crecimiento >= 0 else f"caen {abs(crecimiento):.0f}%"
    st.subheader(f"1. ¿Vamos creciendo? {'Sí' if crecimiento >= 0 else 'No'}: las ventas semanales {tendencia_txt} y los mejores meses son "
                 f"{', '.join(top_meses[:-1])} y {top_meses[-1]}")
    media_movil = serie_semanal.rolling(4, min_periods=1).mean()
    fig1, ax1 = plt.subplots(figsize=(7.5, 4.2))
    ax1.plot(serie_semanal.index, serie_semanal.values, color="#94a3b8", alpha=0.7, linewidth=1.3, label="Venta semanal")
    ax1.plot(media_movil.index, media_movil.values, color="#1d4ed8", linewidth=2.4, label="Tendencia (media móvil 4 sem.)")
    ax1.set_title(f"Ventas semanales {tendencia_txt} entre el inicio y el final del periodo", fontweight="bold", fontsize=10.5)
    ax1.set_xlabel("Fecha")
    ax1.set_ylabel("Ingresos semanales ($ MXN)")
    ax1.yaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: mxn(v)))
    ax1.legend()
    plt.tight_layout()
    st.pyplot(fig1)

# --- 2. Histograma (Sturges) ------------------------------------------------------
with c2:
    datos_hist = df_activos["total"].dropna()
    n_obs = len(datos_hist)
    k_sturges = int(1 + np.ceil(np.log2(max(1, n_obs))))
    p75, mediana, sesgo = datos_hist.quantile(0.75), datos_hist.median(), datos_hist.skew()
    st.subheader(f"2. ¿De cuánto es una venta típica? El 75% de las ventas son menores a {mxn(p75)} MXN")
    fig2, ax2 = plt.subplots(figsize=(7.5, 4.2))
    sns.histplot(datos_hist, bins=k_sturges, kde=True, color="#059669", ax=ax2)
    ax2.axvline(datos_hist.mean(), color="#dc2626", linestyle="--", linewidth=1.8, label=f"Media: {mxn(datos_hist.mean())}")
    ax2.axvline(mediana, color="#1e3a8a", linestyle="-.", linewidth=1.8, label=f"Mediana: {mxn(mediana)}")
    ax2.set_title(f"Ticket mediano de {mxn(mediana)} MXN con sesgo positivo ({sesgo:.2f}); "
                  f"{k_sturges} bins por Regla de Sturges", fontweight="bold", fontsize=10)
    ax2.set_xlabel("Monto por venta / orden de reparación ($ MXN)")
    ax2.set_ylabel("Número de ventas")
    ax2.legend()
    plt.tight_layout()
    st.pyplot(fig2)

c3, c4 = st.columns(2)

# --- 3. Mapa de calor ------------------------------------------------------------
with c3:
    st.subheader(f"3. ¿Cuál es mi mejor día? Los {plural_dia(dia_top)} venden {pct_top_vs_low:.0f}% más "
                 f"que los {plural_dia(dia_low)}")
    # Ingreso promedio por día de la semana y hora = venta total en esa celda / nº de esos días en el periodo
    n_dias_semana = pd.Series(serie_diaria.index.dayofweek).value_counts()
    df_f["dia_semana"] = df_f["fecha"].dt.dayofweek
    df_f["hora_num"] = pd.to_datetime(df_f["hora"], format="%H:%M").dt.hour
    tabla_calor = df_f.pivot_table(index="dia_semana", columns="hora_num", values="total", aggfunc="sum", fill_value=0)
    tabla_calor = tabla_calor.div(n_dias_semana.reindex(tabla_calor.index), axis=0)
    tabla_calor.index = [DIAS_ESP[d] for d in tabla_calor.index]
    tabla_calor.columns = [f"{h}h" for h in tabla_calor.columns]
    dia_pico, hora_pico = tabla_calor.stack().idxmax()
    h0 = int(hora_pico[:-1])
    titulo3 = f"La hora pico es el {dia_pico.lower()} de {h0}:00 a {h0 + 1}:00 (≈{mxn(tabla_calor.loc[dia_pico, hora_pico])} MXN)"
    fig3, ax3 = plt.subplots(figsize=(7.5, 4.2))
    sns.heatmap(tabla_calor, annot=True, fmt=".0f", cmap="YlOrRd", linewidths=0.6, ax=ax3, annot_kws={"size": 7},
                cbar_kws={"label": "Ingreso promedio ($ MXN)"})
    ax3.set_title(titulo3, fontweight="bold", fontsize=10)
    ax3.set_xlabel("Hora del día")
    ax3.set_ylabel("")
    plt.tight_layout()
    st.pyplot(fig3)

# --- 4. Dispersión -------------------------------------------------------------
with c4:
    rep = df_f[(df_f["categoria"] == "Reparación") & (df_f["horas_taller"] > 0)]
    if len(rep):
        gan_hora = rep["ganancia_neta_mxn"].sum() / rep["horas_taller"].sum()
        rango = rep[(rep["horas_taller"] >= 1.5) & (rep["horas_taller"] <= 3)]["ganancia_neta_mxn"]
        st.subheader(f"4. ¿Cuánto me deja una hora de taller? En promedio {mxn(gan_hora)} MXN netos por hora")
        titulo4 = (f"Reparaciones de 1.5 a 3 h dejan entre {mxn(rango.quantile(0.1))} y {mxn(rango.quantile(0.9))} MXN netos"
                   if len(rango) else "Horas de taller vs ganancia neta por categoría")
    else:
        st.subheader("4. ¿Qué relación hay entre las horas de trabajo y la ganancia neta?")
        titulo4 = "Horas de taller vs ganancia neta por categoría"
    # Muchos tickets comparten exactamente las mismas horas y ganancia: se agrupan y el tamaño = nº de tickets
    burbujas = (df_activos.groupby(["categoria", "horas_taller", "ganancia_neta_mxn"])
                .size().rename("tickets").reset_index())
    fig4, ax4 = plt.subplots(figsize=(7.5, 4.2))
    sns.scatterplot(data=burbujas, x="horas_taller", y="ganancia_neta_mxn", hue="categoria", size="tickets",
                    sizes=(25, 450), alpha=0.65, ax=ax4)
    ax4.set_title(titulo4, fontweight="bold", fontsize=10)
    ax4.set_xlabel("Horas de taller del ticket")
    ax4.set_ylabel("Ganancia neta ($ MXN)")
    ax4.legend(fontsize=7, loc="upper left", bbox_to_anchor=(1.01, 1), borderaxespad=0)
    plt.tight_layout()
    st.pyplot(fig4)

c5, c6 = st.columns(2)

# --- 5. FFT ----------------------------------------------------------------------
with c5:
    señal = serie_diaria.values - serie_diaria.values.mean()
    n_dias = len(señal)
    fft_freqs = np.fft.rfftfreq(n_dias, d=1.0)
    potencia = np.abs(np.fft.rfft(señal)) ** 2 / n_dias

    def pico(t_min, t_max):
        m = (fft_freqs > 0) & (1 / np.where(fft_freqs > 0, fft_freqs, np.inf) >= t_min) & \
            (1 / np.where(fft_freqs > 0, fft_freqs, np.inf) <= t_max)
        if not m.any():
            return None, None
        i = np.flatnonzero(m)[np.argmax(potencia[m])]
        return fft_freqs[i], 1 / fft_freqs[i]

    f_sem, t_sem = pico(6, 8)
    f_qui, t_qui = pico(13, 17)
    if n_dias >= 60 and t_sem and t_qui:
        st.subheader(f"5. ¿Hay ciclos en mis ventas? La FFT encuentra uno cada {t_sem:.1f} días (semana) "
                     f"y otro cada {t_qui:.1f} días (quincena)")
    else:
        st.subheader("5. Análisis espectral (FFT): elige un periodo de al menos 60 días para detectar ciclos")
    mask_f = (fft_freqs >= 1 / 45.0) & (fft_freqs <= 0.45)
    fig5, ax5 = plt.subplots(figsize=(7.5, 4.2))
    ax5.plot(1.0 / fft_freqs[mask_f], potencia[mask_f], color="#7c3aed", linewidth=2.0)
    if t_sem:
        ax5.axvline(t_sem, color="#dc2626", linestyle="--", linewidth=1.6, label=f"Ciclo semanal (~{t_sem:.2f} días)")
    if t_qui:
        ax5.axvline(t_qui, color="#d97706", linestyle="--", linewidth=1.6, label=f"Ciclo quincenal (~{t_qui:.2f} días)")
    ax5.set_title("El periodograma marca picos de venta cada semana y cada quincena", fontweight="bold", fontsize=10)
    ax5.set_xlabel("Periodo en días (1 / frecuencia)")
    ax5.set_ylabel("Potencia espectral")
    ax5.set_xlim(2, 35)
    ax5.legend()
    plt.tight_layout()
    st.pyplot(fig5)

# --- 6. Barras -------------------------------------------------------------------
with c6:
    ganancia_prod = df_f.groupby("producto")["ganancia_neta_mxn"].sum().sort_values(ascending=True)
    top2 = ganancia_prod.index[::-1][:2].tolist()
    st.subheader(f"6. ¿Qué me deja más dinero? Lideran la ganancia neta: {' y '.join(top2)}")
    fig6, ax6 = plt.subplots(figsize=(7.5, 4.2))
    colores = ["#0284c7" if p in top2 else "#94a3b8" for p in ganancia_prod.index]
    ganancia_prod.plot(kind="barh", color=colores, ax=ax6)
    ax6.set_title(f"{top2[0]} deja {mxn(ganancia_prod.iloc[-1])} MXN netos en el periodo",
                  fontweight="bold", fontsize=9.8)
    ax6.set_xlabel("Ganancia neta acumulada ($ MXN)")
    ax6.xaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: mxn(v)))
    ax6.set_ylabel("")
    plt.tight_layout()
    st.pyplot(fig6)

st.markdown("---")

# ==============================================================================
# TABLERO v2 (E2): TENDENCIA DE LA REGRESIÓN Y DESCOMPOSICIÓN DE LA SERIE
# ==============================================================================
st.header("📈 ¿Hacia dónde van mis ventas? Tendencia y patrón semanal")
if len(serie_diaria) < 60:
    st.info("Elige un periodo de al menos 60 días para calcular la tendencia y la descomposición.")
else:
    modelo = ajustar_regresion(serie_diaria)
    coef = modelo.coeficientes()
    ajuste = modelo.predecir(serie_diaria.index)
    tendencia_reg = modelo.tendencia(serie_diaria.index)
    cambio_mes = coef["t_dias"] * 30
    descomp = descomposicion_clasica(serie_diaria, 7)
    efecto_dia = descomp.efecto_por_posicion()

    c7, c8 = st.columns(2)
    with c7:
        sube = "sube" if cambio_mes >= 0 else "baja"
        st.subheader(f"7. La regresión dice que tu venta diaria {sube} ≈{mxn(abs(cambio_mes))} MXN cada mes")
        semana_real = serie_diaria.resample("W").sum()
        semana_ajuste = ajuste.resample("W").sum()
        semana_tend = tendencia_reg.resample("W").sum()
        completas = serie_diaria.resample("W").count() == 7
        fig7, ax7 = plt.subplots(figsize=(7.5, 4.2))
        ax7.plot(semana_real[completas], color="#94a3b8", lw=1.2, label="Venta semanal real")
        ax7.plot(semana_ajuste[completas], color="#059669", lw=1.2, alpha=0.8, label="Ajuste de la regresión")
        ax7.plot(semana_tend[completas], color="#1d4ed8", lw=2.6, label="Línea de tendencia (mínimos cuadrados)")
        ax7.set_title(f"Venta semanal con tendencia de {mxn(semana_tend[completas].iloc[0])} a "
                      f"{mxn(semana_tend[completas].iloc[-1])} MXN", fontweight="bold", fontsize=10)
        ax7.yaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: mxn(v)))
        ax7.set_ylabel("$ MXN por semana")
        ax7.legend(fontsize=8)
        plt.tight_layout()
        st.pyplot(fig7)

    with c8:
        dia_mas, dia_menos = efecto_dia.idxmax(), efecto_dia.idxmin()
        st.subheader(f"8. El patrón semanal: el {dia_mas.lower()} suma {mxn(efecto_dia.max())} y el "
                     f"{dia_menos.lower()} resta {mxn(abs(efecto_dia.min()))} frente a un día promedio")
        fig8, ax8 = plt.subplots(3, 1, figsize=(7.5, 5.6), gridspec_kw={"height_ratios": [1.2, 1, 1]})
        ax8[0].plot(descomp.observado, color="#cbd5e1", lw=0.6, label="Observado")
        ax8[0].plot(descomp.tendencia, color="#1d4ed8", lw=1.6, label="Tendencia (media móvil 7 días)")
        ax8[0].set_title("Descomposición: observado = tendencia + estacionalidad + residuo", fontweight="bold", fontsize=10)
        ax8[0].legend(fontsize=7, loc="upper left")
        colores8 = ["#059669" if v >= 0 else "#dc2626" for v in efecto_dia]
        ax8[1].bar(efecto_dia.index.str[:3], efecto_dia.values, color=colores8)
        ax8[1].axhline(0, color="black", lw=0.8)
        ax8[1].set_ylabel("Estacional $", fontsize=8)
        ax8[2].plot(descomp.residuo, color="#dc2626", lw=0.6)
        ax8[2].axhline(0, color="black", lw=0.8)
        ax8[2].set_ylabel("Residuo $", fontsize=8)
        for a in ax8:
            a.tick_params(labelsize=7)
        plt.tight_layout()
        st.pyplot(fig8)

    st.markdown("**¿Cuánto pesa cada factor en tu venta diaria?** (regresión por mínimos cuadrados, frente a un lunes normal)")
    factores = pd.DataFrame({
        "Factor": ["Día de quincena (15, 16, 30, 31 y 1)", "Sábado", "Viernes", "Martes",
                   "Aguinaldo y Reyes (10 dic – 6 ene)", "Calor y vacaciones (may, jul, ago)", "Cada mes que pasa"],
        "Efecto en la venta del día": [mxn_signo(v) for v in (
            coef["quincena"], coef["sábado"], coef["viernes"], coef["martes"],
            coef["aguinaldo_reyes"], coef["calor_vacaciones"], cambio_mes)],
    })
    st.dataframe(factores, hide_index=True, use_container_width=True)

st.markdown("---")

# ==============================================================================
# INTERPRETACIÓN DEL ANÁLISIS ESPECTRAL Y 3 RECOMENDACIONES PARA EL DUEÑO
# ==============================================================================
col_fft, col_rec = st.columns(2)

with col_fft:
    st.subheader("🔬 ¿Qué significa el Análisis Espectral (FFT) para Gamer House Colima?")
    if t_sem and t_qui:
        st.markdown(f"""
Al aplicar la **Transformada Rápida de Fourier (FFT)** sobre {n_dias} días de ventas, pasamos del tiempo
al dominio de la frecuencia (Periodo = 1 / f):

1. **Pico semanal (f = {f_sem:.4f} ciclos/día → T = {t_sem:.2f} días):** confirma el **ciclo de fin de semana**.
   Viernes y sábado concentran a los gamers que quieren su control listo o un juego para el fin de semana.
2. **Pico quincenal (f = {f_qui:.4f} ciclos/día → T = {t_qui:.2f} días):** demuestra el **efecto quincena**
   (días 15, 16, 30, 31 y 1): esos días se vende **{efecto_quincena:.0f}% más** que el resto, porque los
   clientes cobran y liquidan reparaciones caras (puertos HDMI) o compran consolas seminuevas.
""")
    else:
        st.info("Selecciona un periodo más largo para interpretar los ciclos.")

with col_rec:
    st.subheader("💡 Tres Recomendaciones de Negocio para el Dueño")
    dias_q = df_f[df_f["fecha"].dt.day.isin([15, 16, 30, 31, 1])]
    n_fechas_q = max(1, dias_q["fecha"].nunique())
    surtido = []
    for prod, nombre in REFACCIONES_QUINCENA.items():
        por_dia_q = dias_q.loc[dias_q["producto"] == prod, "unidades"].sum() / n_fechas_q
        if por_dia_q > 0:
            piezas = int(np.ceil(por_dia_q * 3))
            surtido.append(f"{piezas} {nombre[0] if piezas == 1 else nombre[1]}")
    rec1 = ("**Resurte refacciones el miércoles antes de cada quincena:** ten en cajón al menos "
            + (", ".join(surtido[:-1]) + " y " + surtido[-1] if len(surtido) > 1 else surtido[0]) + " antes de los días 14 y 29, para cubrir los 3 días de pago sin "
            "rechazar reparaciones urgentes.") if surtido else \
        "**Resurte refacciones el miércoles antes de cada quincena** (días 14 y 29)."
    rec2 = (f"**Promoción de \"{DIAS_ESP[dia_low]} de Mantenimiento\":** el {DIAS_ESP[dia_low].lower()} es el día más "
            f"flojo ({pct_low_vs_top:.0f}% menos ingreso que el {DIAS_ESP[dia_top].lower()}). Un 10% de descuento en "
            "limpieza y cambio de pasta térmica ese día empareja la carga del técnico.")
    precios = df.groupby("producto")[["precio_unitario", "costo_unitario"]].first()
    margen = (1 - precios["costo_unitario"] / precios["precio_unitario"]).to_dict()
    sw, ps, con = ("Videojuego Seminuevo Switch (First Party)", "Videojuego Seminuevo PS4/Xbox (Tier A)",
                   "Consola Seminueva Reacondicionada (PS4/Switch/Series S)")
    costo = precios["costo_unitario"]
    vitrina = df.groupby("producto")["dias_en_vitrina"].median()
    rec3 = ("**Prioriza la toma a cuenta de juegos de Switch First Party:** se venden en una mediana de "
            f"{vitrina[sw]:.0f} días y dejan {margen[sw]:.0%} de margen con {mxn(costo[sw])} de inversión por pieza. "
            f"Una consola seminueva inmoviliza {mxn(costo[con])} durante {vitrina[con]:.0f} días para dejar "
            f"{margen[con]:.0%}; los juegos PS4/Xbox Tier A dejan {margen[ps]:.0%} pero tardan {vitrina[ps]:.0f} días.")
    st.markdown(f"1. {rec1}\n2. {rec2}\n3. {rec3}")
