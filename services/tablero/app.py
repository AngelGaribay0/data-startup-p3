"""
Panel del negocio · Gamer House Colima

Tablero para el dueño de la tienda: gráficas simples, en lenguaje cotidiano y con una acción sugerida en cada
sección. Los análisis técnicos de las entregas (FFT, histograma con regla de Sturges, regresión, descomposición,
auditoría de limpieza y detalle del modelo de pronóstico) siguen disponibles en la pestaña "Análisis técnico".

Datos:  lee clean/ventas_gamer_house_clean.csv de AWS S3 (credenciales fuera del código: .env o rol de IAM)
        y, si no hay bucket configurado, usa la copia local data/clean/.
Modelos: consulta la API de modelos (MODELOS_API_URL: /pronostico y /clasificar).

Ejecutar desde la raíz del repositorio:  streamlit run services/tablero/app.py
"""
import io
import json
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import requests
import streamlit as st

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ / "services" / "modelos"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import tecnico  # noqa: E402

try:  # .env de la raíz del repositorio (excluido de Git)
    from dotenv import load_dotenv
    load_dotenv(RAIZ / ".env")
except ImportError:
    pass

st.set_page_config(page_title="Gamer House Colima · Panel del negocio", page_icon="🎮", layout="wide",
                   initial_sidebar_state="auto")

# ==============================================================================
# IDENTIDAD VISUAL
# ==============================================================================
MARCA = "#4f46e5"        # índigo: color principal
MARCA_OSCURO = "#312e81"
ACENTO = "#f59e0b"       # ámbar: alertas y días fuertes
POSITIVO = "#16a34a"
NEGATIVO = "#dc2626"
NEUTRO = "#cbd5e1"
TEXTO = "#0f172a"
TEXTO_SUAVE = "#64748b"
COLORES_CATEGORIA = {"Reparación": "#4f46e5", "Videojuego": "#06b6d4", "Consola": "#f59e0b", "Accesorio": "#a855f7"}

st.markdown(f"""
<style>
  #MainMenu, footer, [data-testid="stToolbar"], [data-testid="stDecoration"] {{ visibility: hidden; height: 0; }}
  header[data-testid="stHeader"] {{ background: transparent; height: 0; }}
  .block-container {{ padding-top: 2.2rem; padding-bottom: 3rem; max-width: 1320px; }}
  h1, h2, h3, h4 {{ color: {TEXTO}; letter-spacing: -0.01em; }}

  .encabezado {{ background: linear-gradient(120deg, {MARCA_OSCURO} 0%, {MARCA} 60%, #7c3aed 100%);
                 border-radius: 18px; padding: 26px 32px; color: white; margin-bottom: 22px;
                 box-shadow: 0 10px 30px rgba(79,70,229,.25); }}
  .encabezado h1 {{ color: white; font-size: 1.95rem; margin: 0; padding: 0; font-weight: 800; }}
  .encabezado p {{ color: #e0e7ff; margin: 6px 0 0 0; font-size: 1rem; }}
  .encabezado .chip {{ display: inline-block; background: rgba(255,255,255,.16); border-radius: 999px;
                       padding: 3px 12px; margin: 12px 8px 0 0; font-size: .82rem; color: #fff; }}

  .tarjeta {{ background: white; border: 1px solid #e5e7eb; border-radius: 16px; padding: 18px 20px;
              box-shadow: 0 1px 3px rgba(15,23,42,.06); height: 100%; min-height: 200px; }}
  .tarjeta .icono {{ font-size: 1.35rem; }}
  .tarjeta .etiqueta {{ color: {TEXTO_SUAVE}; font-size: .86rem; font-weight: 600; margin-top: 4px; }}
  .tarjeta .valor {{ color: {TEXTO}; font-size: 1.75rem; font-weight: 800; line-height: 1.2; margin-top: 2px; }}
  .tarjeta .valor.chico {{ font-size: 1.15rem; line-height: 1.35; }}
  .tarjeta .nota {{ color: {TEXTO_SUAVE}; font-size: .84rem; margin-top: 6px; }}
  .sube {{ color: {POSITIVO}; font-weight: 700; }}
  .baja {{ color: {NEGATIVO}; font-weight: 700; }}

  .mensaje {{ background: #eef2ff; border-left: 5px solid {MARCA}; border-radius: 12px; padding: 16px 20px;
              color: {TEXTO}; font-size: 1.02rem; margin: 4px 0 14px 0; }}
  .mensaje.alerta {{ background: #fffbeb; border-left-color: {ACENTO}; }}
  .mensaje b {{ color: {MARCA_OSCURO}; }}
  .mensaje.alerta b {{ color: #92400e; }}

  .hallazgo {{ background: white; border: 1px solid #e5e7eb; border-radius: 14px; padding: 16px 18px; height: 100%;
               min-height: 150px; }}
  .hallazgo .titulo {{ font-weight: 700; color: {TEXTO}; margin: 6px 0 4px 0; }}
  .hallazgo .texto {{ color: #334155; font-size: .93rem; }}

  .dia-fuerte {{ background: white; border: 1px solid #fde68a; border-radius: 14px; padding: 12px 14px;
                 text-align: center; }}
  .dia-fuerte .dia {{ font-weight: 800; color: #92400e; font-size: 1.05rem; }}
  .dia-fuerte .monto {{ color: {TEXTO}; font-size: .95rem; }}

  .reco {{ background: white; border: 1px solid #e5e7eb; border-radius: 16px; padding: 20px 22px;
           border-top: 5px solid {MARCA}; height: 100%; min-height: 330px; }}
  .reco .num {{ display: inline-block; background: {MARCA}; color: white; border-radius: 999px; width: 30px;
                height: 30px; line-height: 30px; text-align: center; font-weight: 800; }}
  .reco .titulo {{ font-weight: 800; font-size: 1.08rem; color: {TEXTO}; margin: 10px 0 6px 0; }}
  .reco .texto {{ color: #334155; font-size: .95rem; }}
  .reco .porque {{ color: {TEXTO_SUAVE}; font-size: .86rem; margin-top: 10px; border-top: 1px dashed #e5e7eb;
                   padding-top: 8px; }}

  .seccion {{ font-size: 1.22rem; font-weight: 800; color: {TEXTO}; margin: 6px 0 2px 0; }}
  .subseccion {{ color: {TEXTO_SUAVE}; font-size: .95rem; margin-bottom: 6px; }}

  [data-testid="stTabs"] button p {{ font-size: 1rem; font-weight: 600; }}
  [data-testid="stSidebar"] {{ background: #f8fafc; border-right: 1px solid #e5e7eb; }}
  .marca-lateral {{ font-weight: 800; font-size: 1.2rem; color: {MARCA_OSCURO}; }}
  .pie {{ color: {TEXTO_SUAVE}; font-size: .8rem; text-align: center; margin-top: 28px; }}
</style>
""", unsafe_allow_html=True)

DIAS = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]
DIAS_CORTOS = ["Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom"]
MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]
MESES_LARGOS = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre",
                "octubre", "noviembre", "diciembre"]
DIAS_QUINCENA = [15, 16, 30, 31, 1]

NOMBRE_CORTO = {  # nombres del catálogo, como los diría el dueño
    "Cambio Joystick Drift Control": "Cambio de joystick (drift)",
    "Mantenimiento + Pasta Termica Consola": "Mantenimiento de consola",
    "Mantenimiento + Metal Liquido PS5": "Mantenimiento PS5 (metal líquido)",
    "Reemplazo Puerto HDMI Consola": "Cambio de puerto HDMI",
    "Cambio Centro de Carga USB-C Switch": "Centro de carga de Switch",
    "Videojuego Seminuevo Switch (First Party)": "Juegos seminuevos de Switch",
    "Videojuego Seminuevo PS4/Xbox (Tier A)": "Juegos seminuevos PS4/Xbox",
    "Videojuego Estreno Fisico Sellado": "Juegos de estreno",
    "Control Reacondicionado Original PS4/Xbox": "Controles reacondicionados",
    "Cable HDMI 2.1 / USB-C + Mica Templada": "Cables y micas",
    "Diadema Gamer Economica con Microfono": "Diademas gamer",
    "Consola Seminueva Reacondicionada (PS4/Switch/Series S)": "Consolas seminuevas",
}
REFACCIONES_QUINCENA = {  # producto -> (singular, plural)
    "Cambio Joystick Drift Control": ("joystick para drift", "joysticks para drift"),
    "Reemplazo Puerto HDMI Consola": ("puerto HDMI", "puertos HDMI"),
    "Cambio Centro de Carga USB-C Switch": ("centro de carga USB-C", "centros de carga USB-C"),
}


def mxn(valor: float) -> str:
    return f"-${abs(valor):,.0f}" if valor < 0 else f"${valor:,.0f}"


def mxn_corto(valor: float) -> str:
    if abs(valor) >= 1_000_000:
        return f"${valor / 1_000_000:.2f} M"
    if abs(valor) >= 10_000:
        return f"${valor / 1_000:.0f} mil"
    return mxn(valor)


def fecha_larga(f) -> str:
    f = pd.Timestamp(f)
    return f"{f.day} de {MESES_LARGOS[f.month - 1]} de {f.year}"


def fecha_corta(f) -> str:
    f = pd.Timestamp(f)
    return f"{DIAS_CORTOS[f.dayofweek]} {f.day} {MESES[f.month - 1]}"


def variacion_html(pct: float | None, texto: str) -> str:
    if pct is None or not np.isfinite(pct):
        return ""
    clase, flecha = ("sube", "▲") if pct >= 0 else ("baja", "▼")
    return f'<span class="{clase}">{flecha} {abs(pct):.0f}%</span> {texto}'


def tarjeta(icono: str, etiqueta: str, valor: str, nota: str = "", chico: bool = False) -> str:
    return (f'<div class="tarjeta"><div class="icono">{icono}</div><div class="etiqueta">{etiqueta}</div>'
            f'<div class="valor{" chico" if chico else ""}">{valor}</div><div class="nota">{nota}</div></div>')


def estilo_grafica(fig: go.Figure, alto: int = 360, leyenda: bool = False) -> go.Figure:
    fig.update_layout(
        height=alto, margin=dict(l=8, r=8, t=12, b=8), plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
        font=dict(family="Inter, Segoe UI, system-ui, sans-serif", size=13, color=TEXTO),
        hoverlabel=dict(bgcolor="white", font_size=13, bordercolor="#e5e7eb"),
        showlegend=leyenda, legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0),
        separators=".,",
    )
    fig.update_xaxes(showgrid=False, linecolor="#e5e7eb", tickfont=dict(color=TEXTO_SUAVE))
    fig.update_yaxes(showgrid=True, gridcolor="#f1f5f9", zeroline=False, tickfont=dict(color=TEXTO_SUAVE))
    return fig


def mostrar(fig: go.Figure) -> None:
    st.plotly_chart(fig, config={"displayModeBar": False, "locale": "es"})


def seccion(titulo: str, subtitulo: str = "") -> None:
    st.markdown(f'<div class="seccion">{titulo}</div>' +
                (f'<div class="subseccion">{subtitulo}</div>' if subtitulo else ""), unsafe_allow_html=True)


# ==============================================================================
# DATOS: AWS S3 (zona clean/) CON RESPALDO LOCAL
# ==============================================================================
@st.cache_data(ttl=60)  # un CSV nuevo aparece en el tablero en menos de 5 minutos
def cargar_datos_clean():
    """Devuelve (DataFrame, origen, reporte_de_limpieza | None)."""
    bucket = os.getenv("S3_BUCKET_NAME") or os.getenv("AWS_S3_BUCKET", "")
    s3_key = os.getenv("AWS_S3_CLEAN_KEY", "clean/ventas_gamer_house_clean.csv")
    reporte_key = s3_key.rsplit("/", 1)[0] + "/reporte_limpieza.json"
    if bucket:
        try:
            import boto3
            s3 = boto3.client("s3", region_name=os.getenv("AWS_DEFAULT_REGION") or os.getenv("AWS_REGION", "us-east-1"))
            obj = s3.get_object(Bucket=bucket, Key=s3_key)
            df = pd.read_csv(io.BytesIO(obj["Body"].read()), parse_dates=["fecha"])
            reporte = None
            try:
                reporte = json.loads(s3.get_object(Bucket=bucket, Key=reporte_key)["Body"].read())
            except Exception:
                pass
            return df, f"AWS S3 (s3://{bucket}/{s3_key})", reporte
        except Exception as e:
            st.warning(f"No se pudo leer de S3 ({e}). Se usa la copia local.")
    for ruta in (RAIZ / "data" / "clean" / "ventas_gamer_house_clean.csv", Path("ventas_gamer_house_clean.csv")):
        if ruta.exists():
            df = pd.read_csv(ruta, parse_dates=["fecha"])
            ruta_rep = ruta.with_name("reporte_limpieza.json")
            reporte = json.loads(ruta_rep.read_text(encoding="utf-8")) if ruta_rep.exists() else None
            return df, "Copia local (data/clean/)", reporte
    st.error("No se encontraron los datos de ventas. Ejecuta primero: python generar_ventas.py")
    st.stop()


MODELOS_API_URL = os.getenv("MODELOS_API_URL", "http://localhost:8001").rstrip("/")


@st.cache_resource(ttl=300)
def llave_modelos() -> str:
    """Llave del tablero para la API de modelos: Secrets Manager en la nube o variable en local (E4)."""
    arn = os.getenv("MODELOS_API_KEY_SECRET_ARN")
    if arn:
        import boto3
        sm = boto3.client("secretsmanager", region_name=os.getenv("AWS_DEFAULT_REGION", "us-east-1"))
        return sm.get_secret_value(SecretId=arn)["SecretString"]
    return os.getenv("MODELOS_API_KEY", "")


@st.cache_resource
def verificacion_tls():
    """E4: el tablero habla con la API de modelos por HTTPS. Si el ALB usa un certificado propio (sin dominio),
    MODELOS_CA_PEM trae ese certificado público y se confía solo en él; si no, se usan las CA del sistema."""
    pem = os.getenv("MODELOS_CA_PEM", "").strip()
    if not pem:
        return True
    import tempfile
    archivo = Path(tempfile.gettempdir()) / "ca_modelos.pem"
    archivo.write_text(pem + "\n", encoding="utf-8")
    return str(archivo)


@st.cache_data(ttl=120, show_spinner=False)
def consultar_modelos(ruta: str, params: tuple):
    r = requests.get(f"{MODELOS_API_URL}{ruta}", params=dict(params), timeout=15,
                     headers={"X-API-Key": llave_modelos()}, verify=verificacion_tls())
    r.raise_for_status()
    return r.json()


df, origen_datos, reporte_limpieza = cargar_datos_clean()
df["nombre"] = df["producto"].map(NOMBRE_CORTO).fillna(df["producto"])
fecha_min, fecha_max = df["fecha"].min().date(), df["fecha"].max().date()

# ==============================================================================
# BARRA LATERAL: SOLO FILTROS, EN LENGUAJE SIMPLE
# ==============================================================================
with st.sidebar:
    st.markdown('<div class="marca-lateral">🎮 Gamer House Colima</div>', unsafe_allow_html=True)
    st.caption("Videojuegos · consolas · accesorios · taller")
    st.markdown("---")
    periodos = {
        "Último mes": 30, "Últimos 3 meses": 91, "Últimos 6 meses": 182, "Último año": 365,
        "Todo el historial": None, "Elegir fechas…": "otro",
    }
    eleccion = st.selectbox("📅 ¿Qué periodo quieres ver?", list(periodos), index=3)
    if periodos[eleccion] == "otro":
        rango = st.date_input("Del … al …", value=(fecha_max.replace(day=1), fecha_max),
                              min_value=fecha_min, max_value=fecha_max, format="DD/MM/YYYY")
        f_ini, f_fin = (rango if isinstance(rango, (list, tuple)) and len(rango) == 2 else (fecha_min, fecha_max))
    elif periodos[eleccion] is None:
        f_ini, f_fin = fecha_min, fecha_max
    else:
        f_fin = fecha_max
        f_ini = max(fecha_min, (pd.Timestamp(fecha_max) - pd.Timedelta(days=periodos[eleccion] - 1)).date())

    categorias = sorted(df["categoria"].unique())
    cats = st.multiselect("🏷️ ¿Qué áreas del negocio?", categorias, default=categorias,
                          placeholder="Elige una o más áreas")
    st.markdown("---")
    st.caption(f"Datos actualizados al **{fecha_larga(fecha_max)}**")

f_ini, f_fin = pd.Timestamp(f_ini), pd.Timestamp(f_fin)
dias_periodo = (f_fin - f_ini).days + 1
base = df[df["categoria"].isin(cats)] if cats else df.iloc[0:0]
df_f = base[(base["fecha"] >= f_ini) & (base["fecha"] <= f_fin)].copy()
prev_ini, prev_fin = f_ini - pd.Timedelta(days=dias_periodo), f_ini - pd.Timedelta(days=1)
df_prev = base[(base["fecha"] >= prev_ini) & (base["fecha"] <= prev_fin)]
hay_periodo_anterior = prev_ini >= pd.Timestamp(fecha_min)

# ==============================================================================
# ENCABEZADO
# ==============================================================================
areas_txt = "todas las áreas" if len(cats) == len(categorias) else ", ".join(cats) or "ninguna área"
st.markdown(f"""
<div class="encabezado">
  <h1>🎮 Panel del negocio</h1>
  <p>Cómo van las ventas de Gamer House Colima y qué conviene hacer esta semana.</p>
  <span class="chip">📅 {f_ini.day} {MESES[f_ini.month - 1]} {f_ini.year} – {f_fin.day} {MESES[f_fin.month - 1]} {f_fin.year}</span>
  <span class="chip">🏷️ {areas_txt}</span>
  <span class="chip">🔄 Actualizado al {fecha_larga(fecha_max)}</span>
</div>
""", unsafe_allow_html=True)

if df_f.empty:
    st.info("No hay ventas con estos filtros. Elige otro periodo o agrega áreas del negocio en el panel de la izquierda.")
    st.stop()

# ==============================================================================
# INDICADORES PRINCIPALES (los 4 KPIs del tablero)
# ==============================================================================
ventas = df_f["total"].sum()
ganancia = df_f["ganancia_neta_mxn"].sum()
ventas_prev = df_prev["total"].sum()
var_periodo = (ventas / ventas_prev - 1) * 100 if hay_periodo_anterior and ventas_prev > 0 else None
activos = df_f[df_f["unidades"] > 0]
ticket = activos["total"].mean() if len(activos) else 0.0
clientes = df_f["id_ticket"].nunique()
por_producto = df_f.groupby("nombre")["total"].sum().sort_values(ascending=False)
estrella, monto_estrella = por_producto.index[0], por_producto.iloc[0]
ult_sem = df_f[df_f["fecha"] > f_fin - pd.Timedelta(days=7)]["total"].sum()
sem_ant = base[(base["fecha"] > f_fin - pd.Timedelta(days=14)) & (base["fecha"] <= f_fin - pd.Timedelta(days=7))]["total"].sum()
var_sem = (ult_sem / sem_ant - 1) * 100 if sem_ant > 0 else None

k1, k2, k3, k4 = st.columns(4)
k1.markdown(tarjeta("💰", "Vendiste en el periodo", mxn(ventas),
                    variacion_html(var_periodo, "vs. el periodo anterior") if var_periodo is not None
                    else f"Te quedaron <b>{mxn(ganancia)}</b> de ganancia"), unsafe_allow_html=True)
k2.markdown(tarjeta("🧾", "Cada cliente gasta en promedio", mxn(ticket),
                    f"{clientes:,} ventas y reparaciones atendidas"), unsafe_allow_html=True)
k3.markdown(tarjeta("⭐", "Lo que más vendes", estrella,
                    f"{mxn(monto_estrella)} en el periodo ({monto_estrella / ventas:.0%} del total)", chico=True),
            unsafe_allow_html=True)
k4.markdown(tarjeta("📈", "Últimos 7 días", mxn(ult_sem),
                    variacion_html(var_sem, "vs. la semana anterior") if var_sem is not None else "Sin semana anterior"),
            unsafe_allow_html=True)
st.write("")

# ==============================================================================
# PESTAÑAS
# ==============================================================================
t_resumen, t_futuro, t_productos, t_horarios, t_reco, t_tecnico = st.tabs(
    ["📊 Resumen", "🔮 Próximos días", "🛒 Productos", "🕐 Días y horarios", "💡 Recomendaciones", "🔬 Análisis técnico"])

# Serie diaria del periodo (los días sin ventas cuentan como $0)
serie_dia = df_f.groupby("fecha")["total"].sum().reindex(pd.date_range(f_ini, f_fin, freq="D"), fill_value=0.0)
prom_dia_semana = serie_dia.groupby(serie_dia.index.dayofweek).mean()
dia_top, dia_flojo = int(prom_dia_semana.idxmax()), int(prom_dia_semana.idxmin())
es_q = serie_dia.index.day.isin(DIAS_QUINCENA)
prom_q, prom_normal = serie_dia[es_q].mean(), serie_dia[~es_q].mean()
efecto_q = (prom_q / prom_normal - 1) * 100 if es_q.any() and (~es_q).any() and prom_normal > 0 else 0.0
ganancia_prod = df_f.groupby("nombre")["ganancia_neta_mxn"].sum().sort_values()

# ------------------------------------------------------------------------------
# 1. RESUMEN
# ------------------------------------------------------------------------------
with t_resumen:
    c_izq, c_der = st.columns([1.75, 1], gap="large")
    with c_izq:
        mensual = df_f.set_index("fecha")["total"].resample("MS").sum()
        completos = [(m >= f_ini) and (m + pd.offsets.MonthEnd(0) <= f_fin) for m in mensual.index]
        if len(mensual) >= 2:
            seccion("¿Cómo van tus ventas mes a mes?",
                    "Cada barra es lo que vendiste en el mes. Las barras claras son meses que el periodo incluye solo en parte.")
            mejor_mes = mensual[completos].idxmax() if any(completos) else mensual.idxmax()
            colores = [MARCA if (c and m == mejor_mes) else ("#a5b4fc" if c else "#e0e7ff")
                       for m, c in zip(mensual.index, completos)]
            etiquetas = [f"{MESES[m.month - 1]} {str(m.year)[2:]}" for m in mensual.index]
            fig = go.Figure(go.Bar(
                x=etiquetas, y=mensual.values, marker_color=colores, marker_line_width=0,
                text=[mxn_corto(v) for v in mensual.values], textposition="outside", cliponaxis=False,
                textfont=dict(size=11, color=TEXTO_SUAVE),
                hovertemplate="<b>%{x}</b><br>Ventas: $%{y:,.0f}<extra></extra>"))
            fig.update_yaxes(tickprefix="$", tickformat=",.0f")
            mostrar(estilo_grafica(fig, 380))
            st.caption(f"⭐ Tu mejor mes fue **{MESES_LARGOS[mejor_mes.month - 1]} de {mejor_mes.year}** "
                       f"con {mxn(mensual[mejor_mes])} en ventas.")
        else:
            seccion("¿Cómo van tus ventas día a día?", "Elige un periodo de varios meses para ver la evolución mensual.")
            fig = go.Figure(go.Bar(x=serie_dia.index, y=serie_dia.values, marker_color=MARCA,
                                   hovertemplate="%{x|%d/%m}<br>$%{y:,.0f}<extra></extra>"))
            fig.update_yaxes(tickprefix="$", tickformat=",.0f")
            mostrar(estilo_grafica(fig, 380))

    with c_der:
        seccion("¿De dónde viene tu dinero?", "Parte de las ventas que aporta cada área del negocio.")
        por_cat = df_f.groupby("categoria")["total"].sum().sort_values(ascending=False)
        fig = go.Figure(go.Pie(
            labels=por_cat.index, values=por_cat.values, hole=0.62, sort=False,
            marker=dict(colors=[COLORES_CATEGORIA.get(c, NEUTRO) for c in por_cat.index], line=dict(color="white", width=2)),
            textinfo="percent", textfont=dict(size=13, color="white"),
            hovertemplate="<b>%{label}</b><br>$%{value:,.0f} (%{percent})<extra></extra>"))
        fig.update_layout(annotations=[dict(text=f"<b>{mxn_corto(ventas)}</b><br><span style='font-size:12px'>en ventas</span>",
                                            showarrow=False, font=dict(size=18, color=TEXTO))])
        estilo_grafica(fig, 380, leyenda=True)
        fig.update_layout(legend=dict(orientation="h", y=-0.16, x=0.5, xanchor="center"), margin=dict(b=40))
        mostrar(fig)

    seccion("Lo que dicen tus números")
    h1, h2, h3 = st.columns(3)
    h1.markdown(f'<div class="hallazgo">📅<div class="titulo">Tu mejor día es el {DIAS[dia_top].lower()}</div>'
                f'<div class="texto">Un {DIAS[dia_top].lower()} vendes en promedio <b>{mxn(prom_dia_semana[dia_top])}</b>, '
                f'{prom_dia_semana[dia_top] / max(prom_dia_semana[dia_flojo], 1):.1f} veces lo de un {DIAS[dia_flojo].lower()}, '
                f'tu día más tranquilo.</div></div>', unsafe_allow_html=True)
    h2.markdown(f'<div class="hallazgo">💵<div class="titulo">La quincena se nota</div>'
                f'<div class="texto">Los días de pago (15, 16, 30, 31 y 1) vendes <b>{efecto_q:.0f}% más</b> que un día '
                f'normal: {mxn(prom_q)} contra {mxn(prom_normal)}.</div></div>', unsafe_allow_html=True)
    h3.markdown(f'<div class="hallazgo">🏆<div class="titulo">Lo que más te deja: {ganancia_prod.index[-1]}</div>'
                f'<div class="texto">Te dejó <b>{mxn(ganancia_prod.iloc[-1])}</b> de ganancia en el periodo, '
                f'{ganancia_prod.iloc[-1] / max(ganancia, 1):.0%} de todo lo que ganaste.</div></div>', unsafe_allow_html=True)

# ------------------------------------------------------------------------------
# 2. PRÓXIMOS DÍAS (API de modelos)
# ------------------------------------------------------------------------------
with t_futuro:
    seccion("¿Cuánto vas a vender en los próximos días?",
            "Estimación hecha con tu historial de ventas. Los días en ámbar serán de mucho movimiento.")
    horizonte = st.segmented_control("Ver los próximos", options=[7, 14, 30], default=14,
                                     format_func=lambda d: f"{d} días", key="horizonte") or 14
    try:
        pron = consultar_modelos("/pronostico", (("dias", horizonte),))
        clas = consultar_modelos("/clasificar", (("dias", min(horizonte, 30)),))
    except requests.RequestException:
        pron = clas = None
        st.info("🔌 El pronóstico no está disponible en este momento (el servicio de pronósticos no responde). "
                "El resto del panel funciona con normalidad.")
    if pron:
        tabla = pd.DataFrame(pron["pronostico"])
        tabla["fecha"] = pd.to_datetime(tabla["fecha"])
        fuertes = {d["fecha"]: d for d in clas["dias"] if d["dia_alta_demanda"]}
        tabla["fuerte"] = tabla["fecha"].dt.strftime("%Y-%m-%d").isin(fuertes)
        semana = pron["totales"]["proximos_7_dias"]
        todo = pron["totales"]["horizonte"]
        st.markdown(
            f'<div class="mensaje">En los próximos <b>7 días</b> esperas vender alrededor de <b>{mxn(semana["total"])}</b> '
            f'(lo más probable es que quede entre {mxn(max(semana["limite_inferior"], 0))} y {mxn(semana["limite_superior"])}).'
            + (f' En los próximos <b>{horizonte} días</b>, cerca de <b>{mxn(todo["total"])}</b>.' if horizonte > 7 else "")
            + '</div>', unsafe_allow_html=True)

        fig = go.Figure(go.Bar(
            x=[fecha_corta(f) for f in tabla["fecha"]], y=tabla["venta_esperada"],
            marker_color=[ACENTO if f else "#a5b4fc" for f in tabla["fuerte"]], marker_line_width=0,
            text=[mxn_corto(v) for v in tabla["venta_esperada"]], textposition="outside", cliponaxis=False,
            textfont=dict(size=11, color=TEXTO_SUAVE),
            customdata=np.stack([tabla["limite_inferior"].clip(lower=0), tabla["limite_superior"],
                                 np.where(tabla["fuerte"], "Día de mucho movimiento", "Día normal")], axis=1),
            showlegend=False,
            hovertemplate="<b>%{x}</b><br>Venta esperada: $%{y:,.0f}<br>Rango probable: $%{customdata[0]:,.0f} – "
                          "$%{customdata[1]:,.0f}<br>%{customdata[2]}<extra></extra>"))
        fig.add_trace(go.Bar(x=[None], y=[None], marker_color=ACENTO, name="Día de mucho movimiento"))
        fig.add_trace(go.Bar(x=[None], y=[None], marker_color="#a5b4fc", name="Día normal"))
        fig.update_yaxes(tickprefix="$", tickformat=",.0f")
        fig.update_xaxes(tickangle=-45 if horizonte > 14 else 0)
        mostrar(estilo_grafica(fig, 380, leyenda=True))

        if fuertes:
            seccion("📣 Prepárate para estos días",
                    "Ten refacciones y mercancía listas y, si puedes, refuerza el turno del taller.")
            lista = sorted(fuertes.values(), key=lambda d: d["fecha"])[:6]
            cols = st.columns(len(lista))
            for col, d in zip(cols, lista):
                fila = tabla[tabla["fecha"] == pd.Timestamp(d["fecha"])]
                esperado = f"≈ {mxn(fila['venta_esperada'].iloc[0])}" if len(fila) else ""
                col.markdown(f'<div class="dia-fuerte"><div class="dia">{fecha_corta(d["fecha"])}</div>'
                             f'<div class="monto">{esperado}</div></div>', unsafe_allow_html=True)
        else:
            st.markdown('<div class="mensaje">No se esperan días de mucho movimiento en este periodo.</div>',
                        unsafe_allow_html=True)
        st.caption(f"Estimación basada en las ventas hasta el {fecha_larga(pron['datos_hasta'])}. "
                   "Un día de mucho movimiento es uno en que se espera vender más de "
                   f"{mxn(clas['venta_alta_si_supera_mxn'])}.")

# ------------------------------------------------------------------------------
# 3. PRODUCTOS
# ------------------------------------------------------------------------------
with t_productos:
    c1, c2 = st.columns([1.35, 1], gap="large")
    with c1:
        seccion("¿Qué te deja más dinero?", "Ganancia (venta menos costo) de cada producto o servicio en el periodo.")
        top = ganancia_prod.index[-3:]
        fig = go.Figure(go.Bar(
            y=ganancia_prod.index, x=ganancia_prod.values, orientation="h",
            marker_color=[MARCA if p in top else "#c7d2fe" for p in ganancia_prod.index], marker_line_width=0,
            text=[mxn_corto(v) for v in ganancia_prod.values], textposition="outside", cliponaxis=False,
            textfont=dict(size=11, color=TEXTO_SUAVE),
            hovertemplate="<b>%{y}</b><br>Ganancia: $%{x:,.0f}<extra></extra>"))
        fig.update_xaxes(tickprefix="$", tickformat=",.0f", showgrid=True, gridcolor="#f1f5f9",
                         range=[0, ganancia_prod.max() * 1.18])
        fig.update_yaxes(showgrid=False)
        mostrar(estilo_grafica(fig, 430))
    with c2:
        seccion("¿Qué se vende más rápido?", "Días que pasa en vitrina un artículo antes de venderse (mitad de los casos).")
        vitrina = (df_f[df_f["categoria"] != "Reparación"].groupby("nombre")["dias_en_vitrina"].median()
                   .sort_values(ascending=False))
        if len(vitrina):
            rapidos = vitrina.index[-3:]
            fig = go.Figure(go.Bar(
                y=vitrina.index, x=vitrina.values, orientation="h", marker_line_width=0,
                marker_color=[POSITIVO if p in rapidos else "#d1d5db" for p in vitrina.index],
                text=[f"{v:.0f} días" for v in vitrina.values], textposition="outside", cliponaxis=False,
                textfont=dict(size=11, color=TEXTO_SUAVE),
                hovertemplate="<b>%{y}</b><br>Se vende en unos %{x:.0f} días<extra></extra>"))
            fig.update_yaxes(showgrid=False)
            fig.update_xaxes(showgrid=True, gridcolor="#f1f5f9", ticksuffix=" d", range=[0, vitrina.max() * 1.2])
            mostrar(estilo_grafica(fig, 430))
            st.caption("🟢 En verde, lo que menos tiempo se queda en la tienda: tu dinero regresa más rápido.")
        else:
            st.info("Este periodo solo tiene reparaciones.")

    seccion("Detalle por producto")
    detalle = (df_f.groupby(["nombre", "categoria"])
               .agg(ventas=("id_ticket", "count"), piezas=("unidades", "sum"), vendido=("total", "sum"),
                    ganancia=("ganancia_neta_mxn", "sum"))
               .reset_index().sort_values("ganancia", ascending=False))
    detalle["margen"] = (detalle["ganancia"] / detalle["vendido"] * 100).round(0)
    st.dataframe(
        detalle, hide_index=True,
        column_config={
            "nombre": st.column_config.TextColumn("Producto o servicio"),
            "categoria": st.column_config.TextColumn("Área"),
            "ventas": st.column_config.NumberColumn("Ventas", format="%d"),
            "piezas": st.column_config.NumberColumn("Piezas", format="%d"),
            "vendido": st.column_config.NumberColumn("Vendido", format="$%,.0f"),
            "ganancia": st.column_config.ProgressColumn("Ganancia", format="$%,.0f", min_value=0,
                                                        max_value=float(max(detalle["ganancia"].max(), 1))),
            "margen": st.column_config.NumberColumn("Te queda de cada $100", format="$%d",
                                                     help="Ganancia por cada $100 vendidos"),
        })

# ------------------------------------------------------------------------------
# 4. DÍAS Y HORARIOS
# ------------------------------------------------------------------------------
with t_horarios:
    c1, c2 = st.columns(2, gap="large")
    with c1:
        seccion("¿Qué día de la semana vendes más?", "Venta promedio de cada día de la semana.")
        colores = [MARCA if i == dia_top else (ACENTO if i == dia_flojo else "#c7d2fe") for i in range(7)]
        fig = go.Figure(go.Bar(
            x=DIAS, y=[prom_dia_semana.get(i, 0) for i in range(7)], marker_color=colores, marker_line_width=0,
            text=[mxn_corto(prom_dia_semana.get(i, 0)) for i in range(7)], textposition="outside", cliponaxis=False,
            textfont=dict(size=11, color=TEXTO_SUAVE),
            hovertemplate="<b>%{x}</b><br>Venta promedio: $%{y:,.0f}<extra></extra>"))
        fig.update_yaxes(tickprefix="$", tickformat=",.0f")
        mostrar(estilo_grafica(fig, 360))
        st.caption(f"🟣 Más fuerte: {DIAS[dia_top].lower()} · 🟠 Más tranquilo: {DIAS[dia_flojo].lower()}")
    with c2:
        seccion("¿A qué hora llegan más clientes?", "De cada 100 clientes, cuántos llegan en cada hora del día.")
        horas = pd.to_datetime(df_f["hora"], format="%H:%M").dt.hour
        por_hora = (horas.value_counts(normalize=True) * 100).reindex(range(11, 21), fill_value=0)
        pico = por_hora[por_hora >= por_hora.max() * 0.85].index  # horas cercanas al máximo
        fig = go.Figure(go.Bar(
            x=[f"{h}:00" for h in por_hora.index], y=por_hora.values, marker_line_width=0,
            marker_color=[MARCA if h in pico else "#c7d2fe" for h in por_hora.index],
            text=[f"{v:.0f}" for v in por_hora.values], textposition="outside", cliponaxis=False,
            textfont=dict(size=11, color=TEXTO_SUAVE),
            hovertemplate="<b>%{x}</b><br>%{y:.0f} de cada 100 clientes<extra></extra>"))
        fig.update_yaxes(title=None, ticksuffix=" ")
        mostrar(estilo_grafica(fig, 360))
        h_ini, h_fin = min(pico), max(pico) + 1
        st.caption(f"🟣 Las horas con más clientes van de las {h_ini}:00 a las {h_fin}:00.")

    seccion("¿Cuánto cambia la venta en quincena?",
            "Promedio de venta en los días de pago (15, 16, 30, 31 y 1) contra el resto de los días.")
    q1, q2, q3 = st.columns([1, 1, 1.4])
    q1.markdown(tarjeta("💵", "Día de quincena", mxn(prom_q), "venta promedio"), unsafe_allow_html=True)
    q2.markdown(tarjeta("📆", "Día normal", mxn(prom_normal), "venta promedio"), unsafe_allow_html=True)
    q3.markdown(f'<div class="mensaje alerta" style="height:100%">En quincena vendes <b>{efecto_q:.0f}% más</b>. '
                'Es el mejor momento para tener refacciones de reparaciones caras y consolas seminuevas en exhibición.</div>',
                unsafe_allow_html=True)

# ------------------------------------------------------------------------------
# 5. RECOMENDACIONES
# ------------------------------------------------------------------------------
with t_reco:
    seccion("Tres cosas que puedes hacer esta semana", "Calculadas con tus propias ventas del periodo seleccionado.")
    dias_q = df_f[df_f["fecha"].dt.day.isin(DIAS_QUINCENA)]
    n_fechas_q = max(1, dias_q["fecha"].nunique())
    surtido = []
    for prod, nombre in REFACCIONES_QUINCENA.items():
        por_dia_q = dias_q.loc[dias_q["producto"] == prod, "unidades"].sum() / n_fechas_q
        if por_dia_q > 0:
            piezas = int(np.ceil(por_dia_q * 3))
            surtido.append(f"{piezas} {nombre[0] if piezas == 1 else nombre[1]}")
    lista_surtido = (", ".join(surtido[:-1]) + " y " + surtido[-1]) if len(surtido) > 1 else (surtido[0] if surtido else "")
    precios = df.groupby("producto")[["precio_unitario", "costo_unitario"]].first()
    margen = (1 - precios["costo_unitario"] / precios["precio_unitario"]).to_dict()
    vitrina_med = df.groupby("producto")["dias_en_vitrina"].median()
    sw, con = "Videojuego Seminuevo Switch (First Party)", "Consola Seminueva Reacondicionada (PS4/Switch/Series S)"

    recomendaciones = [
        ("📦", "Surte refacciones antes de cada quincena",
         (f"El miércoles antes de los días 14 y 29 ten listos al menos <b>{lista_surtido}</b>." if surtido else
          "El miércoles antes de los días 14 y 29 revisa que tengas refacciones para las reparaciones más comunes."),
         f"En quincena vendes {efecto_q:.0f}% más y llegan las reparaciones caras: sin piezas, se pierde la venta."),
        ("🧼", f"Promoción \"{DIAS[dia_flojo]} de mantenimiento\"",
         f"Ofrece 10% de descuento en limpieza y cambio de pasta térmica los {DIAS[dia_flojo].lower()}s.",
         f"Es tu día más tranquilo ({mxn(prom_dia_semana[dia_flojo])} promedio contra {mxn(prom_dia_semana[dia_top])} "
         f"del {DIAS[dia_top].lower()}): el técnico tiene tiempo libre y la promoción reparte mejor el trabajo."),
        ("🎮", "Compra más juegos seminuevos de Switch",
         f"Al recibir juegos a cuenta, da prioridad a los de Switch: se venden en unos <b>{vitrina_med[sw]:.0f} días</b> "
         f"y te queda {margen[sw]:.0%} de cada venta.",
         f"Una consola seminueva tarda unos {vitrina_med[con]:.0f} días en venderse y tiene "
         f"{mxn(precios.loc[con, 'costo_unitario'])} detenidos mientras tanto."),
    ]
    cols = st.columns(3, gap="medium")
    for i, (col, (icono, titulo, texto, porque)) in enumerate(zip(cols, recomendaciones), start=1):
        col.markdown(f'<div class="reco"><span class="num">{i}</span> <span style="font-size:1.4rem">{icono}</span>'
                     f'<div class="titulo">{titulo}</div><div class="texto">{texto}</div>'
                     f'<div class="porque"><b>¿Por qué?</b> {porque}</div></div>', unsafe_allow_html=True)

# ------------------------------------------------------------------------------
# 6. ANÁLISIS TÉCNICO (entregas E1–E3, para el equipo de datos)
# ------------------------------------------------------------------------------
with t_tecnico:
    st.caption("Sección para el equipo de datos y la evaluación académica. Usa los mismos filtros del panel lateral.")
    with st.expander("🧹 Auditoría de limpieza de datos (raw/ → clean/)", expanded=False):
        _rep = reporte_limpieza or {}
        r = {"registros_raw": 0, "registros_clean": len(df), "duplicados_eliminados": 0, "nulos_imputados": 0,
             "negativos_corregidos": 0, "atipicos_corregidos": 0, "formato_normalizado": 0, "totales_inconsistentes": 0,
             **_rep.get("acumulado", _rep if "ultima_carga" not in _rep else {})}
        a1, a2 = st.columns(2)
        a1.markdown(f"""
* **Origen de datos:** `{origen_datos}`
* **Registros en `raw/`:** {r['registros_raw']:,}
* **Registros limpios en `clean/`:** {r['registros_clean']:,}
* **Duplicados eliminados:** {r['duplicados_eliminados']}
""")
        a2.markdown(f"""
* **Faltantes (NaN) imputados:** {r['nulos_imputados']}
* **Negativos corregidos:** {r['negativos_corregidos']} · **Atípicos (999):** {r['atipicos_corregidos']}
* **Formato de texto normalizado:** {r['formato_normalizado']}
* **Totales mal multiplicados recalculados:** {r['totales_inconsistentes']}
""")
        if "ultima_carga" in _rep:
            u = _rep["ultima_carga"]
            st.caption(f"Última carga: `{u.get('archivo', '—')}` · {u.get('registros_clean', 0)} ventas · "
                       f"{str(u.get('procesado_en', ''))[:16].replace('T', ' ')} UTC")

    with st.expander("🔮 Detalle del pronóstico y del clasificador (API de modelos)", expanded=False):
        try:
            p_det = consultar_modelos("/pronostico", (("dias", 14),))
            c_det = consultar_modelos("/clasificar", (("dias", 14),))
            st.markdown(f"**Pronóstico:** {p_det['modelo']} (versión {p_det['version']}), banda de confianza "
                        f"{p_det['nivel_confianza']:.0%}. **Clasificador:** {c_det['modelo']} (versión {c_det['version']}), "
                        f"umbral de decisión {c_det['umbral_decision']}. Fuente: `{MODELOS_API_URL}`")
            det = pd.DataFrame(p_det["pronostico"]).merge(
                pd.DataFrame(c_det["dias"])[["fecha", "probabilidad_alta", "dia_alta_demanda"]], on="fecha", how="left")
            st.dataframe(det, hide_index=True)
        except requests.RequestException as e:
            st.warning(f"La API de modelos no respondió ({MODELOS_API_URL}): {e}")

    with st.expander("📊 Análisis exploratorio (E1): las 6 visualizaciones", expanded=False):
        serie_tec, ciclos = tecnico.graficas_exploratorias(df_f)
    with st.expander("📈 Regresión por mínimos cuadrados y descomposición de la serie (E2)", expanded=False):
        tecnico.regresion_y_descomposicion(serie_tec)
    with st.expander("🔬 Interpretación del análisis espectral (FFT)", expanded=False):
        tecnico.interpretacion_fft(ciclos)

st.markdown(f'<div class="pie">Gamer House Colima · Panel del negocio · Datos al {fecha_larga(fecha_max)} · '
            f'Hecho por el equipo de datos del proyecto</div>', unsafe_allow_html=True)
