# E1 · Dashboard Empresarial y Almacenamiento en la Nube — Gamer House Colima

**Asignaturas:** Analítica de Datos (IAD-2403) & Cómputo en la Nube (IAD-2408)  
**Integrantes:** Garibay Hernández Ángel Eduardo (Cloud Lead) | De La Cruz Ibañez Samanta Vanessa (Data Lead)  
**Cliente:** Gamer House Colima — taller de reparación de consolas/controles y compra-venta de videojuegos  
**Código:** `services/tablero/app.py` · **Notebook de soporte:** `notebooks/Avance1_Proyecto_Integrador_EDA.ipynb`

---

## 1. Arquitectura de Almacenamiento en AWS S3

El almacenamiento sigue el patrón de **Data Lake** con dos zonas en el bucket `gamer-house-colima-datalake`:

| Zona | Objeto | Contenido |
| :--- | :--- | :--- |
| `raw/` | `raw/ventas_gamer_house_raw.csv` | Bitácora tal como llega del mostrador: 2,899 tickets con sus errores de captura. |
| `clean/` | `clean/ventas_gamer_house_clean.csv` | Datos depurados: 2,869 ventas y órdenes de reparación (un renglón por ticket, con folio, fecha y hora). **Fuente única del dashboard.** |
| `clean/` | `clean/reporte_limpieza.json` | Conteo de cada error corregido; el dashboard lo muestra en la barra lateral. |

**Cómo se llenan:** `python generar_ventas.py --subir` genera ambos archivos y los sube. En operación normal, la API de ingesta (`services/ingesta/main.py`) deja el CSV en `raw/`, publica un evento en SQS y el worker (`services/worker/worker.py`) escribe `clean/`.

**Seguridad y credenciales:**
* Las credenciales programáticas (`AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`) y el nombre del bucket (`S3_BUCKET_NAME`) viven en `.env`, excluido del repositorio en `.gitignore`. El código nunca contiene llaves.
* Cada integrante opera con su propio usuario IAM; la cuenta raíz tiene MFA y no se usa.
* Alerta de presupuesto activa en AWS Budgets (`Zero-Spend Budget`, evidencia en `docs/captura_alerta.png`).

---

## 2. Reporte Cuantitativo de Limpieza (Analítica)

La limpieza vive en un solo módulo (`services/worker/limpieza.py`) que usan el worker, el notebook y las pruebas (`tests/test_limpieza.py`, 6 pruebas):

| Tipo de error detectado | Registros | Técnica de corrección |
| :--- | :---: | :--- |
| **1. Duplicados exactos** | 30 | `drop_duplicates()`: el mismo ticket (mismo folio) capturado dos veces al pasar la libreta. |
| **2. Faltantes (`NaN`) en `unidades`** | 40 | Mediana de unidades del mismo producto (robusta al sesgo positivo). |
| **3. Errores lógicos (`unidades < 0`)** | 15 | Valor absoluto: error de signo, la venta sí ocurrió. |
| **4. Atípicos (`999`)** | 10 | 50 o más piezas en un solo ticket es imposible para el local; se reemplazan por la mediana válida del producto. |
| **5. Formato de texto en `producto`** | 25 | Coincidencia sin mayúsculas ni espacios contra el catálogo oficial (no `str.title()`, que rompería *PS5*, *HDMI* y *USB-C*). |
| **Totales mal multiplicados** | 39 | Recalcular `total = unidades × precio_unitario`, `horas_taller` y `ganancia_neta_mxn`. |

**Resultado:** 2,899 → **2,869 tickets**, sin nulos, sin negativos y con `total` coherente en el 100% de las filas.

**Escala del negocio (para que el dueño se reconozca en los datos):** ~4.5 ventas al día, ticket mediano de $520 MXN y entre $57 mil y $108 mil MXN de venta al mes (≈$84 mil en promedio). El 44% de los tickets son reparaciones, 30% videojuegos, 24% accesorios y 2% consolas.

---

## 3. Indicadores Clave (KPIs) — periodo completo

| KPI | Valor |
| :--- | :--- |
| Ventas del periodo (ene 2025 – sep 2026) | **$1,756,830 MXN** |
| Ticket promedio por venta | **$612 MXN** |
| Producto / servicio estrella por ingresos | **Videojuego Seminuevo Switch (First Party)** — $293,250 MXN |
| Última semana vs. anterior (24–30 sep vs 17–23 sep 2026) | **$32,260 MXN, +36.9%** |

Todos los KPIs se recalculan al cambiar el periodo o las categorías en la barra lateral.

---

## 4. Las Seis Visualizaciones (cada título responde una pregunta)

Los títulos del tablero **se calculan con los datos filtrados**, así que siempre dicen el hallazgo real. Con el periodo completo:

| # | Tipo | Pregunta → hallazgo |
| :---: | :--- | :--- |
| 1 | Líneas | ¿Vamos creciendo? **Sí: las ventas semanales crecen 40% y los mejores meses son agosto, diciembre y mayo.** |
| 2 | Histograma (Sturges, 13 bins) | ¿De cuánto es una venta típica? **El 75% de las ventas son menores a $750 MXN** (mediana $520, sesgo +3.47 por las consolas). |
| 3 | Mapa de calor (día × hora) | ¿Cuál es mi mejor día? **Los sábados venden 126% más que los martes**; la hora pico es el viernes de 17:00 a 18:00. |
| 4 | Dispersión | ¿Cuánto me deja una hora de taller? **$189 MXN netos por hora**; reparaciones de 1.5 a 3 h dejan entre $275 y $525. |
| 5 | Periodograma FFT | ¿Hay ciclos en mis ventas? **Uno cada 7.0 días (semana) y otro cada 15.2 días (quincena).** |
| 6 | Barras horizontales | ¿Qué me deja más dinero? **Lideran la ganancia neta los juegos seminuevos PS4/Xbox Tier A y Switch First Party.** |

---

## 5. Análisis Espectral con FFT

Se sumaron los tickets de cada día (los 15 días sin ventas cuentan como $0) y se aplicó `np.fft.rfft` a la serie de 638 días centrada en su media; el periodograma es $P(f) = |X(f)|^2 / N$ y el periodo $T = 1/f$:

| Pico | Frecuencia | Periodo | Significado para el negocio |
| :--- | :---: | :---: | :--- |
| 1 (dominante) | 0.1426 ciclos/día | **7.01 días** | Ciclo semanal: viernes y sábado concentran reparaciones urgentes y venta de juegos para el fin de semana. |
| 2 | 0.0658 ciclos/día | **15.19 días** | **Efecto quincena**: los días 15, 16, 30, 31 y 1 se vende **60% más**, porque los clientes esperan a cobrar para pagar reparaciones caras y consolas. El periodo no es 15 exacto porque el promedio entre pagos es 365.25 / 24 ≈ 15.2 días. |

---

## 6. Tres Recomendaciones para el Dueño

1. **Resurte refacciones el miércoles antes de cada quincena:** ten en cajón al menos **6 joysticks para drift, 1 puerto HDMI y 2 centros de carga USB-C de Switch** antes de los días 14 y 29, para cubrir los 3 días de pago sin rechazar reparaciones urgentes.
2. **Promoción de "Martes de Mantenimiento":** el martes es el día más flojo (**56% menos ingreso que el sábado**). Un 10% de descuento en limpieza y cambio de pasta térmica ese día empareja la carga del técnico.
3. **Prioriza la toma a cuenta de juegos de Switch First Party:** se venden en una mediana de **8 días** y dejan 36% de margen con $480 de inversión por pieza. Una consola seminueva inmoviliza **$2,200 durante 38 días** para dejar 34%; los juegos PS4/Xbox Tier A dejan 50% pero tardan 18 días.

---

## 7. Cómo ejecutarlo

```bash
pip install streamlit pandas numpy matplotlib seaborn boto3 python-dotenv
python generar_ventas.py --subir          # genera raw/ y clean/ y los sube a S3
streamlit run services/tablero/app.py     # lee clean/ desde S3 (o data/clean/ si no hay conexión)
```

---

## 8. Evidencia Visual del Despliegue

<!-- Capturas del tablero de Gamer House Colima leyendo de S3. Guardar con estos nombres en docs/ -->
![Panel de indicadores y primeras gráficas](dashboard_kpis.png)
![Análisis espectral y recomendaciones](dashboard_fft_recomendaciones.png)

---

**Uso de IA generativa:** se usaron Gemini y Claude como apoyo en la lógica de limpieza, el cálculo de la FFT, los títulos dinámicos del tablero y la redacción. El equipo revisó el código y puede explicar cada paso.
