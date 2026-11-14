# DATA STARTUP · Gamer House Colima (Equipo P3)

Plataforma en AWS que convierte la libreta de ventas y reparaciones de **Gamer House Colima** (taller de consolas/controles y compra-venta de videojuegos en Colima, Col.) en un tablero que el dueño entiende en 30 segundos y, en las siguientes entregas, en un pronóstico de demanda de refacciones y juegos.

**Asignaturas:**
* Analítica de Datos (IAD-2403) — Mtro. Armando Román Gallardo H.
* Cómputo en la Nube (IAD-2408) — Mtro. Joel

**Integrantes:**
* Garibay Hernández Ángel Eduardo (Cloud Lead)
* De La Cruz Ibañez Samanta Vanessa (Data Lead)

**Proveedor de nube:** AWS (capa gratuita, presupuesto $0 con alerta en AWS Budgets)

---

## Arquitectura

```
Negocio ──CSV──► API de ingesta (FastAPI) ──► S3 raw/ ──► SQS ──► Worker de limpieza ──► S3 clean/ ──► Tablero Streamlit
                 services/ingesta                                   services/worker                     services/tablero
```

| Pieza | Estado | Entregable |
| :--- | :--- | :--- |
| Data lake S3 (`raw/`, `clean/`) | ✅ | E1 |
| Tablero Streamlit (4 KPIs, 6 gráficas, FFT, 3 recomendaciones) | ✅ | E1 |
| API de ingesta + cola SQS + worker de limpieza | ✅ | E2 |
| Servicio de modelos `/pronostico` y `/clasificar` | ⏳ | E3 |
| Terraform y Kubernetes | ⏳ | E3 |
| Blindaje (IAM mínimo, KMS, VPC, CloudTrail) | ⏳ | E4 |

## Datos

* **Granularidad:** un renglón por venta u orden de reparación (ticket), con folio, fecha y hora.
* **Periodo:** 2025-01-01 a 2026-09-30 (21 meses, 638 días; hubo ventas en 623).
* **Escala de local pequeño:** ~4.5 ventas al día, ticket mediano de $520 MXN, $57 mil a $108 mil MXN de venta al mes.
* **raw/:** 2,899 tickets con 5 tipos de error de captura (30 duplicados, 40 NaN, 15 negativos, 10 atípicos 999, 25 de formato) más 39 totales mal multiplicados.
* **clean/:** 2,869 tickets únicos.
* En el repositorio solo vive la muestra `data/sample/muestra_gamer_house_100.csv`; los archivos completos se generan con `generar_ventas.py` (la carpeta `data/` está en `.gitignore`).

## Estructura del repositorio

```text
data-startup-p3/
├── README.md
├── generar_ventas.py                          # Genera raw/ y clean/ (y los sube a S3 con --subir)
├── requirements.txt
├── docs/
│   ├── E0-propuesta.md                        # Lean Canvas, entrevista, cadena de preguntas, inventario de datos
│   ├── E1-dashboard.md                        # Reporte de limpieza, KPIs, FFT y recomendaciones
│   └── captura_alerta.png                     # Evidencia de la alerta de presupuesto
├── data/
│   └── sample/muestra_gamer_house_100.csv     # Muestra de 100 tickets
├── notebooks/
│   └── Avance1_Proyecto_Integrador_EDA.ipynb  # Auditoría, limpieza, EDA y validación FFT
├── services/
│   ├── ingesta/main.py                        # API FastAPI: CSV → S3 raw/ + evento SQS
│   ├── worker/limpieza.py                     # Corrige los 5 tipos de error (módulo compartido)
│   ├── worker/worker.py                       # Consume SQS y escribe S3 clean/
│   ├── modelos/                               # /pronostico y /clasificar (E3)
│   └── tablero/app.py                         # Dashboard empresarial en Streamlit (lee clean/)
├── infra/terraform/                           # Infraestructura como código (E3)
├── k8s/                                       # Manifiestos de Kubernetes (E3)
└── tests/test_limpieza.py                     # Pruebas unitarias de limpieza
```

## Cómo ejecutar

1. Crear `.env` en la raíz (nunca se sube a GitHub):
   ```
   AWS_ACCESS_KEY_ID=...
   AWS_SECRET_ACCESS_KEY=...
   AWS_DEFAULT_REGION=us-east-1
   S3_BUCKET_NAME=gamer-house-colima-datalake
   SQS_QUEUE_URL=https://sqs.us-east-1.amazonaws.com/<cuenta>/<cola>
   ```
2. Instalar dependencias y generar los datos:
   ```bash
   pip install -r requirements.txt
   python generar_ventas.py --subir      # sin --subir solo escribe data/raw y data/clean
   ```
3. Tablero:
   ```bash
   streamlit run services/tablero/app.py
   ```
4. Ingesta y worker (E2):
   ```bash
   cd services/ingesta && uvicorn main:app --reload
   cd services/worker && python worker.py
   ```
5. Pruebas:
   ```bash
   pytest tests
   ```
