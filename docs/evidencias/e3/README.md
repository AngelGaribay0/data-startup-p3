# Evidencias E3 – Producción en AWS (contenedores, serverless e IaC)

Despliegue real en `us-east-1` el 18-nov-2026 (19-nov 03:45–04:53 UTC) con `bash infra/terraform/desplegar.sh`.
Se usó un bucket propio de E3 (`gamer-house-colima-e3`) para que `terraform destroy` no borrara los datos de E2.

| # | Archivo | Qué demuestra | Responsable |
|---|---------|---------------|-------------|
| 01 | `01_terraform_recursos_y_salidas.jpg` | Terraform: 36 + 11 = **47 recursos** creados (bucket, colas FIFO, IAM por servicio, ECR, Lambda, ECS, ALB, autoescalado) y sus salidas (URLs públicas) | Ángel |
| 02 | `02_ecs_fargate_alb_autoescalado.jpg` | 3 servicios en **ECS Fargate**, destinos *healthy* en el ALB, autoescalado de modelos (1–4 tareas; CPU 50 % y 600 peticiones/min por tarea) | Ángel |
| 03 | `03_api_modelos_respuestas.txt` | Respuestas reales de la API de modelos detrás del ALB: `/health`, `/modelos`, `/pronostico` (SARIMAX con banda 95 %), `/clasificar` (Naive Bayes, umbral 0.58) | Samanta |
| 04 | `04_api_modelos_openapi.jpg` | Documentación OpenAPI de la API de modelos | Samanta |
| 05 | `05_tablero_v3_kpis_y_pronostico.jpg`, `05b_tablero_v3_grafica_y_alertas.jpg` | Tablero v3 en Fargate leyendo de S3 y consumiendo la API: venta esperada 7 días $18,098 (rango 95 % $9,143–$27,053), día más fuerte sábado 03/10, alerta de surtido | Samanta |
| 06 | `06_ingesta_fifo_lambda.txt` | `POST /ventas/csv` a la ingesta en Fargate → HTTP 202, archivo en `raw/` | Ángel |
| 07 | `07_lambda_cola_fifo_dlq.jpg` | Worker **Lambda** (imagen de contenedor) disparado por la cola **FIFO** con DLQ FIFO (3 intentos) | Ángel |
| 08 | `08_lambda_log_procesamiento.jpg` | Log de la Lambda: carga limpiada y `clean/` actualizado en 1.2 s (arranque en frío 9.5 s); las 8 ventas del 1-oct se reemplazan sin duplicarse | Ángel |
| 09 | `09_locust_50_usuarios_5min.jpg`, `09b_locust_reporte_ronda1.html`, `09c_locust_stats_ronda1.csv` | Locust, 50 usuarios, 5 min con **1 tarea**: 7,339 peticiones, **0 % de error**, p95 19 ms, 24.5 peticiones/s (~1,490 peticiones/min por tarea) | Samanta |
| 10 | `10_locust_segunda_ronda.jpg`, `10b_resumen_carga_y_tareas.jpg`, `10c_locust_reporte_ronda2.html`, `10d_locust_stats_ronda2.csv` | Segunda ronda de 6 min con **3 tareas**: 8,913 peticiones, 0 % de error, p95 **17 ms**; cada tarea recibe ~500 peticiones/min (bajo el objetivo de 600) | Samanta |
| 11 | `11_autoescalado_1_3_2.jpg`, `11b_tareas_autoescalado.csv` | Autoescalado real: **1 → 3** a las 04:14:55 (alarma de peticiones por tarea) y bajada automática **3 → 2** a las 04:39:48, ~17 min después de terminar la carga. La bajada a 1 sigue el mismo ciclo; no se esperó para no pagar más tiempo | Ángel |
| 12 | `12_terraform_destroy.jpg` | `terraform destroy`: **47 recursos destruidos**; se verificó que no quedan ALB, ECS, Lambda, ECR ni bucket de E3 (costo cero) | Ángel |

## Hallazgos y correcciones durante el despliegue

1. **`GET /modelos` respondía 500 en producción.** `metadata.json` guardaba `NaN` (métricas no aplicables del modelo ingenuo y de la regla de negocio). Ese valor no es JSON válido y FastAPI no lo puede serializar (`ValueError: Out of range float values are not JSON compliant: nan`). Las pruebas locales no lo detectaban.
   *Corrección:* `entrenar.py` guarda `NaN`/`inf` como `null` con `allow_nan=False`. Se agregó la prueba de regresión `tests/test_metadatos_modelos.py`. La imagen de modelos se reconstruyó y se volvió a desplegar (commit `a2ad6e2`).
   *Lección:* los modelos van dentro de la imagen (`MODELOS_ORIGEN=local`), así que corregir los archivos en S3 no bastaba; había que reconstruir la imagen.
2. **La prueba de carga de 5 min era demasiado corta para ver el escalado.** CloudWatch publica la métrica con 2–3 min de retraso y la alarma exige 3 minutos seguidos sobre el objetivo. La alarma se disparó justo al terminar la carga (04:14:55) y subió el servicio a 3 tareas. La duración recomendada pasó a 10 min.
3. **CloudShell se quedó sin disco** al construir la 4.ª imagen: Docker usa el driver `vfs`, que copia cada capa completa. Se resolvió borrando las imágenes ya subidas a ECR antes de construir la siguiente.
