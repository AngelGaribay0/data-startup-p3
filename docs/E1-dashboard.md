# E1: Dashboard Empresarial y Almacenamiento en la Nube

**Asignaturas:** Analítica de Datos (IAD-2403) & Cómputo en la Nube (IAD-2408) 
**Integrantes:** Garibay Hernández Ángel Eduardo | De La Cruz Ibañez Samanta Vanessa  
**Fecha:** Octubre 2026 

---

## 1. Arquitectura de Almacenamiento en AWS S3

El almacenamiento de datos se estructuró bajo el patrón de **Data Lake** desacoplado en dos zonas formales:

* **Zona Cruda (`s3://<bucket>/raw/`):** Almacena el archivo transaccional bruto original (`ventas_tiendita.csv`) tal como es generado por el punto de venta o el generador sintético, preservando los errores originales de captura.
* **Zona Limpia (`s3://<bucket>/clean/`):** Contiene el conjunto de datos procesado y validado (`ventas_tiendita_clean.csv`), el cual sirve como fuente única de verdad para el tablero analítico.

**Seguridad y Credenciales:**
* Las credenciales programáticas (`AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`) se administran mediante variables de entorno en un archivo `.env` local, excluido del repositorio en `.gitignore`.
* La consola y operaciones se manejan con un usuario individual de IAM sin privilegios de cuenta raíz, manteniendo la alerta de presupuesto activa en AWS Budgets.

---

## 2. Reporte Cuantitativo de Preprocesamiento y Limpieza (Analítica)[cite: 9, 17, 31]

Durante la fase de limpieza en el notebook `01_eda_y_limpieza.ipynb`, se identificaron y subsanaron los 5 tipos de error sembrados:

| Tipo de Error Detectado | Registros Afectados | Técnica de Corrección Aplicada |
| :--- | :---: | :--- |
| **1. Duplicados exactos** | 30 | Eliminación de registros redundantes mediante `drop_duplicates()`. |
| **2. Valores nulos en unidades** | 40 | Imputación estadística basada en la mediana de consumo por producto. |
| **3. Registros negativos** | 15 | Corrección de signo a valor absoluto (`abs()`) por error de captura. |
| **4. Valores atípicos (outliers tipo 999)** | 10 | Reemplazo de transacciones anómalas ($\ge 500$) por la mediana normal del artículo. |
| **5. Inconsistencias de formato** | 25 | Normalización de cadenas a formato título (`str.title()`). |
| **Coherencia lógica de cálculo** | Total dataset | Recálculo de `total = unidades * precio_unitario` para asegurar integridad. |

---

## 3. Indicadores Estratégicos (KPIs)

1. **Ventas Totales del Periodo:** $3,929,171.00 MXN.
2. **Ticket Promedio Diario:** $513.21 MXN.
3. **Producto Estrella:** Refresco 600ml (líder absoluto en unidades e ingresos).
4. **Variación Última Semana:** Métrica de variación calculada contra el cierre anterior para alertar fluctuaciones bruscas de rotación.

---

## 4. Análisis Espectral con Transformada Rápida de Fourier (FFT)

Se aplicó la Transformada de Fourier discreta (`np.fft.rfft`) sobre la serie temporal de ventas diarias centradas:
* **Ciclo de 7 días:** Pico dominante que evidencia la fuerte estacionalidad semanal, donde el volumen se concentra de viernes a domingo.
* **Ciclo de 15 días:** Pico espectral secundario que demuestra empíricamente el **efecto quincena en México** (incremento drástico de liquidez los días 15, 16, 30 y 31).
* **Relevancia operativa:** La tienda no puede distribuir sus pedidos de manera uniforme a lo largo del mes; los aprovisionamientos deben sincronizarse con los picos de frecuencia detectados.

---

## 5. Visualizaciones de Hallazgo y Decisiones de Negocio

1. **Líneas (Tendencia):** *"Crecimiento sostenido: Las ventas muestran tendencia positiva y picos quincenales constantes"*.
2. **Histograma (Sturges):** *"Concentración de ingresos: La mayor parte de las transacciones son menores a $1,000 MXN"*.
3. **Mapa de Calor:** *"Patrón semanal: Sábados y domingos concentran la máxima demanda en bebidas y botanas"*.
4. **Dispersión:** *"Relación lineal por producto: Margen de volumen consistente según categoría de precio"*.
5. **Periodograma FFT:** *"Ciclos dominantes: La Transformada de Fourier confirma picos críticos cada 7 y 15 días"*.
6. **Barras:** *"Participación de catálogo: Tres productos generan más del 40% del flujo de caja"*.

### Recomendaciones Estratégicas para el Negocio
1. **Adelantar compras de alta rotación al jueves:** Coordinar proveedores de bebidas y botanas para surtir antes del pico del viernes por la tarde.
2. **Campañas promocionales focalizadas en quincenas:** Diseñar paquetes combinados para los días 14 y 29 de cada mes, capturando el incremento de flujo monetario identificado por la FFT.
3. **Redistribución física del punto de venta:** Reasignar el 25% del espacio de exhibición a las 3 categorías con mayor aportación de margen.

---

## 6. Evidencia Visual del Despliegue

![Panel de Indicadores](dashboard_kpis.png)
![Análisis Espectral y Recomendaciones](dashboard_fft_recomendaciones.png)