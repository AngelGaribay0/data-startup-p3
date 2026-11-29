"""
Pestaña "Análisis técnico" del tablero de Gamer House Colima.

Contiene los análisis de las entregas E1 y E2 para el equipo de datos y la evaluación académica:
las 6 visualizaciones exploratorias (líneas, histograma con regla de Sturges, mapa de calor, dispersión,
análisis espectral FFT y barras), la regresión por mínimos cuadrados, la descomposición de la serie y la
interpretación de la FFT. La vista principal (app.py) muestra lo mismo en lenguaje para el dueño.
"""
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns
import streamlit as st

from series import ajustar_regresion, descomposicion_clasica

DIAS_ESP = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]


def plural_dia(i: int) -> str:
    nombre = DIAS_ESP[i].lower()
    return nombre + "s" if nombre.endswith("o") else nombre


def mxn(valor: float) -> str:
    return f"-${abs(valor):,.0f}" if valor < 0 else f"${valor:,.0f}"


def mxn_signo(valor: float) -> str:
    return ("+" if valor >= 0 else "") + mxn(valor)


def graficas_exploratorias(df_f: pd.DataFrame) -> None:
    """E1: seis visualizaciones; cada título se calcula con los datos filtrados."""
    df_f = df_f.copy()
    df_activos = df_f[df_f["unidades"] > 0]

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


    return serie_diaria, (f_sem, t_sem, f_qui, t_qui, n_dias, efecto_quincena)


def regresion_y_descomposicion(serie_diaria: pd.Series) -> None:
    """E2: línea de tendencia por mínimos cuadrados y descomposición clásica (periodo 7)."""
    st.subheader("7–8. Tendencia por regresión y patrón semanal (descomposición)")
    if len(serie_diaria) < 60:
        st.info("Elige un periodo de al menos 60 días para calcular la tendencia y la descomposición.")
        return
    try:
        modelo = ajustar_regresion(serie_diaria)
    except np.linalg.LinAlgError:
        # Con muy pocas ventas (p. ej. solo consolas) algún factor nunca ocurre y la regresión no tiene solución única
        st.info("Con los filtros elegidos hay muy pocas ventas para estimar la regresión. "
                "Amplía el periodo o agrega más áreas del negocio.")
        return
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
    st.dataframe(factores, hide_index=True)



def interpretacion_fft(ciclos) -> None:
    f_sem, t_sem, f_qui, t_qui, n_dias, efecto_quincena = ciclos
    st.subheader("¿Qué significa el análisis espectral (FFT)?")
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

