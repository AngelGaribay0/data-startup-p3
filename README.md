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
Negocio ──CSV/JSON──► API de ingesta (FastAPI, EC2) ──► S3 raw/ ──► SQS (+ DLQ) ──► Worker de limpieza ──► RDS PostgreSQL
                      services/ingesta                                              services/worker      └─► S3 clean/ ──► Tablero v2
```

Desde E3 todo corre en contenedores (**ECS Fargate** detrás de un balanceador), el worker es una **Lambda** disparada por
una cola **FIFO** y la infraestructura completa se crea con **Terraform**:

```
Negocio ─► ALB :8000 ─► Ingesta (Fargate) ─► S3 raw/ + SQS FIFO ─► λ Worker ─► S3 clean/
Dueño   ─► ALB :80   ─► Tablero v3 (Fargate) ─► API de modelos (Fargate, 1-4 tareas) ─► /pronostico /clasificar
```

Detalle de cada etapa: [`E2-cimientos.md`](docs/E2-cimientos.md) · [`E3-produccion.md`](docs/E3-produccion.md) · [`E4-blindaje.md`](docs/E4-blindaje.md).

| Pieza | Estado | Entregable |
| :--- | :--- | :--- |
| Data lake S3 (`raw/`, `clean/`) | ✅ | E1 |
| Tablero Streamlit (4 KPIs, 6 gráficas, FFT, 3 recomendaciones) | ✅ | E1 |
| API de ingesta con validación y OpenAPI (`/docs`) | ✅ | E2 |
| Cola SQS con reintentos y cola de mensajes fallidos (DLQ) + worker | ✅ | E2 |
| Base de datos PostgreSQL (RDS) con esquema y usuarios de mínimo privilegio | ✅ | E2 |
| Roles IAM de mínimo privilegio (VM y worker) | ✅ | E2 |
| Series de tiempo (descomposición, ADF, ACF/PACF) y regresión por mínimos cuadrados | ✅ | E2 |
| Tablero v2 (tendencia de la regresión + descomposición) | ✅ | E2 |
| Dockerfile por servicio + `docker-compose.yml` | ✅ | E3 |
| Contenedores administrados (ECS Fargate + ALB) y worker serverless (Lambda) | ✅ | E3 |
| Kubernetes (Deployment, Service, HPA) en kind | ✅ | E3 |
| Autoescalado + prueba de carga con Locust (50 usuarios) | ✅ | E3 |
| Terraform (bucket, colas, IAM, ECR, Lambda, ECS, ALB) | ✅ | E3 |
| SARIMAX con banda de confianza y clasificador de días de alta demanda | ✅ | E3 |
| API de modelos (`/pronostico`, `/clasificar`) y tablero v3 | ✅ | E3 |
| Panel del negocio rediseñado para el dueño (gráficas simples, pestañas, recomendaciones) | ✅ | Retroalimentación E3 |
| Red privada (VPC propia, solo 443 HTTPS, tareas sin IP pública) | ✅ | E4 |
| Cifrado con KMS propio, TLS 1.2/1.3, llaves en Secrets Manager, CloudTrail | ✅ | E4 |
| API con llave por cliente y límite de peticiones (401/429) | ✅ | E4 |
| Reglas de validación en la ingesta (rechaza registros imposibles) | ✅ | E4 |
| Auditoría (checkov, pip-audit, gitleaks) con 10 hallazgos corregidos y matriz de riesgos | ✅ | E4 |
| Backtesting walk-forward, LSTM/GRU vs ARIMA y cadena de Markov del inventario | ✅ | E4 |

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
│   ├── E2-cimientos.md                        # Arquitectura, BD, API, cola, IAM, series de tiempo y regresión
│   ├── E3-produccion.md                       # Contenedores, k8s, Lambda, autoescalado, Terraform, SARIMA y clasificador
│   ├── E4-blindaje.md                         # Red, cifrado, secretos, API protegida, auditoría, riesgos y validación
│   └── captura_alerta.png                     # Evidencia de la alerta de presupuesto
├── data/
│   └── sample/
│       ├── muestra_gamer_house_100.csv        # Muestra de 100 tickets
│       └── corte_2026-10-01.csv               # Corte de un día con errores, para la demo en vivo
├── notebooks/
│   ├── Avance1_Proyecto_Integrador_EDA.ipynb  # Auditoría, limpieza, EDA y validación FFT
│   ├── E2_Series_de_Tiempo_y_Regresion.ipynb  # Descomposición, ADF, ACF/PACF, regresión a mano vs sklearn
│   ├── E3_SARIMA_y_Clasificacion.ipynb        # Justificación p,d,q, validación, pronóstico y clasificadores
│   └── E4_Validacion_LSTM_Markov.ipynb        # Backtesting, LSTM/GRU vs ARIMA, Markov, deriva y envenenamiento
├── models/                                    # Modelos versionados (pronostico/vN, clasificador/vN, registro.json)
├── services/
│   ├── ingesta/main.py                        # API FastAPI: CSV/JSON → S3 raw/ + evento SQS
│   ├── worker/limpieza.py                     # Corrige los 5 tipos de error (módulo compartido)
│   ├── worker/procesamiento.py                # Combina cortes con el histórico sin duplicar
│   ├── worker/db.py                           # PostgreSQL: upsert de ventas en una transacción
│   ├── worker/worker.py                       # Consume SQS (reintentos + DLQ) → RDS → S3 clean/
│   ├── worker/lambda_handler.py               # El mismo worker como función Lambda (E3)
│   ├── modelos/series.py · sarima.py          # Series de tiempo, regresión y SARIMA (NumPy/SciPy)
│   ├── modelos/clasificador.py · entrenar.py  # Clasificador de días fuertes y entrenamiento versionado
│   ├── modelos/app.py · servicio.py           # API de modelos: /pronostico /clasificar
│   └── tablero/app.py                         # Panel del negocio para el dueño (Streamlit + Plotly, lee clean/)
│       tablero/tecnico.py                     # Pestaña "Análisis técnico": gráficas de E1 y E2 (FFT, regresión…)
├── infra/
│   ├── aws/crear_infra_e2.sh                  # Cola + DLQ + roles IAM (CloudShell)
│   ├── aws/politicas/                         # Políticas IAM de mínimo privilegio
│   ├── db/schema.sql · roles.sql              # Esquema PostgreSQL y usuarios de BD
│   ├── ec2/instalar_vm.sh · gh-*.service      # Instalación en la VM y servicios systemd
│   └── terraform/                             # IaC blindada (E4): VPC, KMS, secretos, CloudTrail, ALB 443 + desplegar.sh
├── k8s/                                       # Manifiestos de Kubernetes (Deployment, Service, HPA) para kind
├── docker-compose.yml                         # Todo el sistema en local con un comando
└── tests/                                     # Pruebas unitarias + tests/carga (Locust)
```

## Cómo ejecutar

1. Copiar `.env.example` como `.env` y llenarlo (el `.env` nunca se sube a GitHub).
2. Instalar dependencias y generar los datos:
   ```bash
   pip install -r requirements.txt
   python generar_ventas.py --subir      # sin --subir solo escribe data/raw y data/clean
   ```
3. Tablero:
   ```bash
   streamlit run services/tablero/app.py
   ```
4. Ingesta y worker (E2), en local o en la VM (ver `docs/E2-cimientos.md`, sección 6):
   ```bash
   cd services/ingesta && uvicorn main:app --reload      # documentación en http://localhost:8000/docs
   cd services/worker && python worker.py
   curl -F "file=@data/sample/corte_2026-10-01.csv" http://localhost:8000/ventas/csv
   ```
5. Todo en contenedores (E3):
   ```bash
   docker compose up --build                       # local: tablero :8501 · ingesta :8000 · modelos :8001
   python services/modelos/entrenar.py             # reentrena y versiona models/
   bash infra/terraform/desplegar.sh               # despliegue completo en AWS con Terraform
   ```
6. Pruebas:
   ```bash
   pytest tests
   ```
