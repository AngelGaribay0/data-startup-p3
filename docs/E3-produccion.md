# E3 · Inteligencia en Producción: el Modelo Vive en la Nube — Gamer House Colima

**Asignaturas:** Cómputo en la Nube (IAD-2408, unidad 3: temas 3.1 a 3.6) × Analítica de Datos (IAD-2403, unidad 3: temas 3.1 y 3.5)  
**Integrantes:** Garibay Hernández Ángel Eduardo (Cloud Lead) · De La Cruz Ibañez Samanta Vanessa (Data Lead)  
**Proveedor:** AWS · **Entrega:** 17 de noviembre de 2026

> **URL pública del tablero:** `http://<salida url_tablero de terraform>` · **API de modelos:** `http://<alb>:8001/docs`  
> *(se llena con la salida de `terraform output` después del despliegue)*

> **En una línea:** desde cualquier celular, el dueño ve cuánto va a vender las próximas semanas, con su rango de confianza, y qué días reforzar refacciones. Lo calcula una API en contenedores que escala sola, y toda la infraestructura se recrea con un comando.

---

## 1. Arquitectura v3

```mermaid
flowchart LR
    Dueno["📱 Dueño / encargado"] -- ":80" --> ALB
    POS["Corte del día (CSV/JSON)"] -- ":8000" --> ALB

    subgraph AWS["☁️ AWS us-east-1 · todo creado con Terraform"]
        ALB["Application Load Balancer<br/>80 · 8000 · 8001"]
        subgraph ECS["ECS Fargate (contenedores administrados)"]
            T["Tablero v3<br/>Streamlit · 1 tarea"]
            I["API de ingesta<br/>FastAPI · 1 tarea"]
            M["API de modelos<br/>/pronostico /clasificar<br/>1 → 4 tareas (autoescalado)"]
        end
        ECR[("ECR · 4 imágenes<br/>escaneo al subir")]
        S3raw[("S3 raw/")]
        SQS[["SQS FIFO<br/>gamer-house-ingesta.fifo"]]
        DLQ[["DLQ FIFO<br/>3 intentos"]]
        L["λ Worker de limpieza<br/>(Lambda, imagen)"]
        S3clean[("S3 clean/")]
        S3mod[("S3 models/<br/>pronostico/vN · clasificador/vN")]
    end

    ALB --> T & I & M
    I -- "PutObject raw/*" --> S3raw
    I -- "SendMessage" --> SQS
    SQS -- "dispara" --> L
    SQS -. "falla 3 veces" .-> DLQ
    L -- "lee raw/ · escribe clean/" --> S3clean
    M -- "lee clean/ (cada 2 min)" --> S3clean
    T -- "lee clean/" --> S3clean
    T -- "HTTP /pronostico /clasificar" --> M
    ECR -. "imágenes" .-> ECS & L
```

| Cambio frente a E2 | Por qué |
| :--- | :--- |
| VM con 3 procesos → **3 contenedores en ECS Fargate** | Sin servidor que parchar; cada servicio escala por separado; un despliegue fallido regresa solo a la versión anterior (*circuit breaker*). |
| Worker en la VM → **Lambda** | Se paga solo cuando llega un archivo, no 24 h esperando. |
| Cola estándar → **cola FIFO** | El worker reescribe `clean/` completo: dos ejecuciones en paralelo se pisarían (*lost update*). FIFO con un solo grupo garantiza una carga a la vez y en orden. |
| Script AWS CLI → **Terraform** | Declarativo, con estado y repetible: la infraestructura se destruye y se recrea igual. |
| Tablero v2 → **Tablero v3** | Consume la API de modelos y muestra el pronóstico con su banda. |

**¿Por qué ECS Fargate y no App Runner?** El PDF menciona App Runner, pero AWS lo cerró a clientes nuevos el 30 de abril de 2026 y recomienda ECS ([aviso oficial](https://docs.aws.amazon.com/apprunner/latest/dg/apprunner-availability-change.html)). Usamos ECS Fargate "clásico" porque Terraform lo controla por completo: servicio, balanceador y autoescalado.

---

## 2. Contenedores

| Imagen | Dockerfile | Base | Puerto |
| :--- | :--- | :--- | :---: |
| Ingesta | `services/ingesta/Dockerfile` | `python:3.13-slim` | 8000 |
| Modelos | `services/modelos/Dockerfile` (incluye `models/`) | `python:3.13-slim` | 8001 |
| Tablero | `services/tablero/Dockerfile` | `python:3.13-slim` | 8501 |
| Worker (local) | `services/worker/Dockerfile` | `python:3.13-slim` | — |
| Worker (Lambda) | `services/worker/Dockerfile.lambda` | `public.ecr.aws/lambda/python:3.13` | — |

**Buenas prácticas aplicadas:**
* **Capa de dependencias primero:** `requirements.txt` se copia e instala antes del código. Si solo cambia el código, Docker reutiliza esa capa y el *build* tarda segundos.
* **Imágenes pequeñas:** base `-slim` y `--no-cache-dir`.
* **Seguridad:** usuario sin privilegios (`USER app`) y `.dockerignore` que excluye `.env`, `.git` y los datos crudos.
* **Monitoreo:** cada imagen trae su `HEALTHCHECK`.
* **Dependencias por servicio:** cada uno tiene su propio `requirements.txt`. El tablero no carga scikit-learn y la ingesta no carga pandas.

**Todo en local con un comando:**
```bash
docker compose up --build
# Tablero http://localhost:8501 · Ingesta http://localhost:8000/docs · Modelos http://localhost:8001/docs
```
`docker-compose.yml` levanta PostgreSQL (con el esquema de E2), ingesta, worker, modelos y tablero. El tablero encuentra a la API por el nombre del servicio (`http://modelos:8001`).

---

## 3. Orquestación con Kubernetes (`k8s/`)

Clúster local con **kind**, costo $0. Los pasos completos están en `k8s/README.md`.

| Manifiesto | Objetos |
| :--- | :--- |
| `00-namespace.yaml` · `01-configmap.yaml` | Namespace `gamer-house` y configuración no secreta |
| `10-modelos.yaml` | **Deployment** + **Service** + **HPA** (1 → 5 pods con CPU > 60% del *request*) |
| `11-ingesta.yaml` | Deployment + Service + HPA (1 → 3) |
| `12-tablero.yaml` | Deployment + Service **NodePort** (`localhost:8501`) |

* Los secretos se crean desde el `.env` (`kubectl create secret generic … --from-env-file=.env`) y **nunca** se guardan en un archivo de Git.
* Cada pod tiene `readinessProbe`: no recibe tráfico hasta cargar modelos y datos. También tiene `livenessProbe`: se reinicia si deja de responder.
* `requests`/`limits` de CPU y memoria: sin `request`, el HPA no puede calcular el porcentaje de uso.

---

## 4. Serverless: el worker como Lambda

* `services/worker/lambda_handler.py` reutiliza **la misma** función `procesar_mensaje` del worker de E2. Solo cambia quién la despierta.
* SQS dispara la Lambda (`batch_size = 1`). Si un mensaje falla, la función lo reporta en `batchItemFailures`; SQS lo reintenta y al tercer fallo lo manda a la DLQ. Probado con mensajes válidos y defectuosos.
* **Imagen de contenedor** en lugar de `.zip`: pandas y NumPy rebasan el límite de 250 MB de un paquete `.zip`, y una imagen admite hasta 10 GB.
* **Configuración:** 60 s de *timeout* y 1,024 MB. La cola tiene 360 s de visibilidad (6 × el *timeout*, como recomienda AWS).
* **Arranque en frío:** la primera invocación tras unos minutos sin uso tarda ≈ 2-4 s extra en cargar pandas. Las siguientes reutilizan el contenedor "tibio" y los clientes de S3 ya creados. Para un corte diario es irrelevante.

---

## 5. Autoescalado y prueba de carga

**Configuración** (`infra/terraform/ecs.tf`), en el servicio de modelos:

| Parámetro | Valor |
| :--- | :--- |
| Tareas mínimas / máximas | **1 / 4** |
| Política 1 | CPU promedio objetivo **50%** |
| Política 2 | **600 peticiones por minuto por tarea** (ALB) |
| Escalar hacia arriba / abajo | después de 30 s / 120 s |

Se usan dos políticas porque la API responde casi siempre desde caché, así que la CPU sube poco aunque haya muchas peticiones. La política por peticiones reacciona al tráfico real.

**Prueba** (`tests/carga/locustfile.py`): **50 usuarios simultáneos** durante 10 minutos, con 1-3 s entre clics (con 5 minutos no alcanza: CloudWatch publica la métrica con 2-3 min de retraso y la alarma de escalado exige 3 minutos seguidos sobre el objetivo). Mezcla de peticiones: 50% `/pronostico`, 30% `/clasificar`, 10% `/modelos` y 10% `/health`.

```bash
# Terminal 1: registrar cuántas tareas hay cada 15 s
bash tests/carga/contar_tareas.sh > docs/evidencias/e3/tareas.csv
# Terminal 2: la carga
locust -f tests/carga/locustfile.py --host http://<alb>:8001 --headless -u 50 -r 5 -t 10m \
       --csv docs/evidencias/e3/carga --html docs/evidencias/e3/carga.html
python tests/carga/resumen.py docs/evidencias/e3/carga_stats.csv
```

**Resultados** *(se llenan con la salida de `resumen.py` y `tareas.csv`)*:

| Métrica | Resultado |
| :--- | :--- |
| Peticiones totales | … |
| **Latencia p95** | … ms |
| Latencia mediana | … ms |
| **Errores** | … (…%) |
| Peticiones por segundo | … |
| **Tareas levantadas** (inicio → máximo → final) | 1 → … → 1 |

Referencia medida en local: el primer pronóstico tarda ≈ 18 ms y los siguientes salen de caché en < 1 ms. Con 50 usuarios la latencia la dominará la red y el balanceador, no el modelo.

---

## 6. Infraestructura como código (`infra/terraform/`)

Terraform crea el **bucket, las colas FIFO (con su DLQ), 5 roles de IAM, 4 repositorios ECR, la Lambda, el clúster ECS, el balanceador y el autoescalado**. La configuración pasa `terraform validate` y `terraform fmt`.

* **Despliegue:** `bash infra/terraform/desplegar.sh`. La fase 1 crea la base y ECR; después se suben las imágenes; la fase 2 crea el cómputo.
* **Prueba de fuego:** `terraform destroy` → `desplegar.sh` → el tablero vuelve a funcionar en la nueva URL. Las evidencias se describen en `infra/terraform/README.md`.
* **Mínimo privilegio en código:** cada servicio tiene su propio rol de tarea. Ingesta solo escribe `raw/` y encola. Modelos solo lee `clean/` y `models/`. Tablero solo lee `clean/`. La Lambda lee `raw/`, actualiza `clean/` y consume su cola.

---

## 7. Cómputo para entrenar: ¿CPU o GPU?

**Para Gamer House Colima basta la CPU, y una GPU sería dinero tirado.**

Una GPU acelera operaciones que se pueden hacer en paralelo masivo: multiplicar matrices enormes, como en las redes neuronales profundas con millones de parámetros, imágenes o texto. Nuestro caso es lo opuesto:

* **El SARIMA tiene 6 parámetros** y se estima sobre **638 días**. Cada evaluación de la función de error es un filtro recursivo (`lfilter`), y cada paso depende del anterior, así que no se puede paralelizar en una GPU. La búsqueda de 36 combinaciones por AIC tarda **≈ 1-2 s en una CPU** de laptop.
* **Los clasificadores** (Naive Bayes, KNN, árbol, SVM) se entrenan con **≈ 500 filas y 14 columnas**. La búsqueda completa de hiperparámetros con validación cruzada temporal de los cuatro modelos tarda **≈ 6 s en CPU**. scikit-learn no usa la GPU para estos algoritmos.
* **Todo el entrenamiento (`entrenar.py`) termina en ≈ 8-10 s en CPU.** Copiar los datos a una GPU tardaría más que el cálculo mismo.
* **Costo:** la instancia GPU más barata de AWS (g4dn.xlarge) cuesta ≈ USD 0.5/h y no tiene capa gratuita. Entrenar en la laptop o en la misma tarea Fargate cuesta prácticamente $0.

**¿Cuándo cambiaría la decisión?** Con una red LSTM/GRU grande (E4 pide una *sencilla*, que también corre bien en CPU), con miles de locales entrenando modelos por producto, o con imágenes (por ejemplo, fotos de controles para diagnosticar fallas).

**Versionado:** `python services/modelos/entrenar.py` guarda cada entrenamiento en `models/pronostico/vN/` y `models/clasificador/vN/`. Cada carpeta tiene el modelo y un `metadata.json` con fecha, datos usados, hiperparámetros y métricas. `models/registro.json` indica qué versión sirve la API, y con `--subir` todo se copia a `s3://…/models/`. Para regresar a una versión anterior basta con editar `registro.json`.

---

## 8. Analítica: pronóstico SARIMA

Notebook: `notebooks/E3_SARIMA_y_Clasificacion.ipynb` · Código: `services/modelos/sarima.py` (implementación propia, validada con datos simulados en `tests/test_sarima.py`).

### 8.1 Justificación de p, d, q (y P, D, Q)

| Decisión | Evidencia |
| :--- | :--- |
| **d = 0, D = 0** | ADF = −5.743 (p < 0.0001): la venta diaria ya es estacionaria (E2). |
| **s = 7** | ACF con picos en 7, 14, 21, 28 y 35; FFT de E1 con pico en 7.01 días. |
| **P = 1, Q = 1** | Picos estacionales de la ACF que decaen despacio y pico de la PACF en 7: AR + MA estacional. |
| **p = 0, q = 0** | El rezago 1 no es significativo una vez que se modela el ciclo semanal; el AIC confirma. |
| **Exógenas** | La quincena no cae en un periodo fijo: indicadoras de quincena, calor/vacaciones y aguinaldo. AIC 11,178 contra 11,245 del mejor SARIMA puro en la misma muestra. |

**Modelo elegido: SARIMAX(0,0,0)(1,0,1)₇ + quincena, temporada y aguinaldo.** El parámetro estacional Φ ≈ 0.99 junto con Θ ≈ −0.93 equivale a un promedio exponencial de los mismos días de la semana: el patrón semanal es estable y se actualiza poco a poco. Los efectos estimados por día son: quincena **+$1,541**, aguinaldo **+$1,213** y calor **+$328**.

### 8.2 Validación con 13 orígenes móviles (pronósticos de 14 días, últimos 6 meses)

| Modelo | RMSE | MAE | Cobertura banda 95% |
| :--- | :---: | :---: | :---: |
| **SARIMAX(0,0,0)(1,0,1)₇ + exógenas** | **$1,657** | **$1,339** | **94%** |
| SARIMA(2,0,2)(1,0,1)₇ puro | $1,776 | $1,434 | 93% |
| Ingenuo estacional ("igual que la semana pasada") | $2,193 | $1,731 | — |

El SARIMAX reduce el error **24%** frente al ingenuo y su banda está **bien calibrada**: el 94% de los días reales cae dentro de la banda del 95%.

### 8.3 Pronóstico de octubre 2026

* **Próximos 7 días:** $19,619 (rango 95%: $10,664 – $28,574).
* **Próximos 14 días:** $37,678 (rango 95%: $24,637 – $50,719).
* **Mes completo:** ≈ $83,600.

El rango de la semana **no** es la suma de los rangos diarios. Se calcula con la varianza del error acumulado, $\sigma^2\sum_j(\sum_{i\le j}\psi_i)^2$, porque sumar los límites diarios supone que todos los días fallan a la vez y daría un rango absurdo ($1,253 – $43,312).

---

## 9. Analítica: clasificador de días de alta demanda

* **Objetivo:** `dia_alta_demanda = 1` si la venta del día supera el **percentil 75 del entrenamiento** (≈ $3,550).
* **Variables conocidas la noche anterior:** calendario, días para la quincena, venta de ayer, venta de hace 7 días y promedios de 7 y 28 días. Ninguna usa el valor del propio día; lo comprueba `tests/test_clasificador.py`.
* **Validación temporal:** entrenamiento con los primeros 490 días, `TimeSeriesSplit(5)` para los hiperparámetros, y **prueba con los últimos 120 días**, en los que el 32% fueron días altos.
* **Umbral calibrado** con probabilidades fuera de muestra **del entrenamiento**. **El ganador se elige por validación, nunca por la prueba.**

| Modelo (umbral calibrado) | F1 validación | Precisión prueba | **Recall prueba** | F1 prueba |
| :--- | :---: | :---: | :---: | :---: |
| **Naive Bayes (0.58) ← elegido por validación** | **0.56** | 0.58 | 0.29 | 0.39 |
| KNN (0.15) | 0.45 | 0.41 | 0.82 | 0.55 |
| Árbol de decisión (0.49) | 0.47 | 0.61 | 0.37 | 0.46 |
| SVM RBF (0.21) | 0.47 | 0.46 | 0.66 | 0.54 |
| *Regla del negocio: "sábado o quincena"* | 0.50 | 0.63 | 0.53 | **0.57** |

**¿Recall o precisión?** Para el dueño importa más el **recall**: un día fuerte no avisado significa quedarse sin joysticks y perder clientes. Una falsa alarma solo deja unas refacciones de más en el cajón, y no caducan. Aun así, una alerta que suena todos los días no sirve, por eso se elige con **F1**.

**Resultado honesto:**
* **Ningún modelo supera con claridad a la regla de calendario.** El que gana en validación (Naive Bayes) pierde F1 en la prueba. Es una señal de **varianza**: con ~4 ventas al día, 120 días de prueba son pocos y el periodo de prueba (junio a septiembre, temporada de calor) se comporta distinto.
* **La demanda la manda el calendario.** Los rezagos de venta agregan ruido.
* **Por qué se sirve de todos modos:** el clasificador da una **probabilidad** (no solo sí/no) y se puede reentrenar con más datos.
* **Siguiente paso:** E4 repetirá la comparación con *backtesting* de ventanas móviles. Si la regla sigue ganando, la recomendación será usarla.

---

## 10. API de modelos y tablero v3

| Endpoint | Respuesta |
| :--- | :--- |
| `GET /pronostico?dias=14&nivel=0.95` | Venta esperada por día con su banda, más el total de 7 días y del horizonte con su rango |
| `GET /clasificar?dias=7` o `?fecha=2026-10-15` | Probabilidad de día fuerte y alerta sí/no (para días lejanos, los rezagos se llenan con el pronóstico) |
| `GET /modelos` | Versión, fecha de entrenamiento y métricas de validación |
| `GET /health` · `GET /docs` | Prueba de vida · OpenAPI |

* El servicio carga la versión vigente de `models/registro.json` y relee `clean/` cada 2 minutos. Así, cada corte nuevo que procesa la Lambda mueve el punto de partida del pronóstico **sin reentrenar**.
* Las respuestas se guardan en caché mientras los datos no cambien.
* Código: `services/modelos/app.py` (FastAPI) y `servicio.py` (lógica, con pruebas en `tests/test_servicio_modelos.py`).

**Tablero v3:** nueva sección arriba, la que el dueño pidió en la entrevista de E0 (*"saber cuánto vamos a vender la próxima semana para pedir refacciones a tiempo"*):
* venta esperada de 7 días y del horizonte elegido (7 a 30 días), con su rango;
* gráfica del pronóstico con su banda y franjas rojas en los días de alta demanda;
* tabla de alertas con la probabilidad de cada día.

Si la API no responde, el resto del tablero sigue funcionando.

---

## 11. Teoría aplicada

| Nube (unidad 3) | Cómo aparece aquí |
| :--- | :--- |
| **Imagen vs. contenedor; capas** | La imagen es la plantilla inmutable que guardamos en ECR; el contenedor es una instancia en ejecución. Cada instrucción del Dockerfile es una capa reutilizable. |
| **Contenedor en segundos vs. VM en minutos** | El contenedor comparte el kernel del anfitrión y solo arranca un proceso. La VM de E2 arrancaba un sistema operativo completo. |
| **Pod, Deployment, Service, réplicas, escalado horizontal** | Sección 3 (k8s) y sección 5 (ECS): más copias del mismo servicio detrás de un balanceador, no una máquina más grande. |
| **Serverless** | La Lambda cobra por ejecución. Tiene arranque en frío y límites de 15 min y 10 GB: sirve para un corte diario, no para un proceso de horas. |
| **IaC declarativo vs. imperativo; estado; idempotencia** | Sección 6 e `infra/terraform/README.md`. |

| Analítica (unidad 3) | Cómo aparece aquí |
| :--- | :--- |
| **ARIMA(p,d,q)** | AR = memoria de valores pasados; I = diferenciación (d = 0 por la ADF); MA = memoria de errores pasados. |
| **SARIMA** | Los mismos términos con rezagos de 7 días: (1,0,1)₇. Las exógenas agregan la quincena. |
| **Sesgo-varianza, sobreajuste, validación cruzada** | Profundidad del árbol y k de KNN elegidos con `TimeSeriesSplit`. La caída del F1 de validación a prueba muestra varianza. |
| **Métricas por clase** | El recall de la clase "alta" importa más que la precisión (sección 9). |

---

## 12. Evidencias (`docs/evidencias/e3/`)

| Evidencia | Responsable |
| :--- | :--- |
| `docker compose up` con los 5 servicios arriba (`docker compose ps`) | Ángel |
| `kubectl get pods,svc,hpa` en kind y el HPA escalando durante la carga | Ángel |
| `terraform apply` completo, `terraform destroy` y el segundo `apply` (prueba de fuego) | Ángel |
| Consola de ECS con los 3 servicios sanos y del balanceador con sus 3 *listeners* | Ángel |
| Bitácora de la Lambda procesando `corte_2026-10-01.csv` (CloudWatch) y un mensaje defectuoso en la DLQ | Ángel |
| Reporte de Locust (`carga.html`), `resumen.py` y `tareas.csv` (tareas 1 → N → 1) | Ambos |
| Notebook E3 ejecutado (ACF/PACF, tabla de AIC, validación, matrices de confusión) | Samanta |
| `python services/modelos/entrenar.py` con `models/…/v1` y `/modelos` respondiendo | Samanta |
| Tablero v3 en la URL pública, abierto desde un celular, con el pronóstico y su banda | Samanta |
| `pytest tests` en verde | Samanta |

**Defensa individual:** Ángel debe poder explicar el SARIMA (p, d, q y la banda) y por qué el clasificador no supera a la regla. Samanta debe explicar Fargate frente a Lambda, la cola FIFO, el HPA y el estado de Terraform.

---

**Uso de IA generativa:** se usaron Gemini y Claude como apoyo en la implementación del SARIMA, la validación de los clasificadores, la API de modelos, los Dockerfiles, los manifiestos de Kubernetes, el Terraform y la redacción. El equipo revisó, probó y puede explicar cada pieza.
