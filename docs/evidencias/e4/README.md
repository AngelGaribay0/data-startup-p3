# Evidencias E4 · Blindaje

Despliegue en vivo del 29/nov/2026 (cuenta 493667572687, us-east-1) y auditoría del repositorio.
Ninguna evidencia contiene llaves ni contraseñas: las llaves de API se leen de Secrets Manager en variables y solo
se muestra su longitud.

| Archivo | Qué demuestra | Criterio |
|---|---|---|
| `01_checkov_terraform_ANTES_e3.txt` | Terraform de E3: 117 revisiones aprobadas, 43 fallas | Auditoría |
| `02_checkov_terraform_DESPUES_e4.txt` | Terraform de E4: 259 aprobadas, 30 fallas (explicadas en §5 del documento) | Auditoría |
| `03_pip_audit_dependencias_ANTES.txt` | 116 vulnerabilidades conocidas en las versiones mínimas de E3 | Auditoría |
| `04_pip_audit_dependencias_DESPUES.txt` | 0 vulnerabilidades con los mínimos de E4 | Auditoría |
| `05_gitleaks_historial_git.txt` · `05_gitleaks_reporte.json` | 0 secretos en todo el historial de Git | Auditoría / secretos |
| `06_pruebas_e4.txt` | Pruebas automáticas de E4 (autenticación, límites, validación, backtesting, Markov) | API / validación |
| `07_terraform_despliegue_e4_salidas.jpg` | Despliegue con Terraform: URLs HTTPS, llave KMS, CloudTrail, secreto, VPC con subredes privadas | Red / cifrado |
| `08_red_tls_y_api_sin_llave_en_vivo.txt` | Solo 443 abierto (80, 8000, 8001, 8501 y 22 cerrados), TLS 1.3, TLS 1.1 rechazado, 401 sin llave; **ANTES de H11**: 13 × 401 sin 429 | Red / TLS / API |
| `09_api_con_llave_y_envenenamiento_en_vivo.jpg` | 202 con llave, rechazo de 4 filas imposibles con su motivo, 200 del pronóstico con la llave del tablero, 401 con la llave de otra API | API / validación |
| `09b_limite_por_cliente_429_en_vivo.jpg` | 60 peticiones del mostrador pasan, la 61 y 62 reciben 429 | API |
| `10_kms_s3_sqs_cloudtrail_ecr_en_vivo.jpg` | KMS propia con rotación; S3 y SQS con SSE-KMS; bucket que niega sin TLS; CloudTrail multirregión con validación y registro de quién leyó las llaves; ECR inmutable, KMS y escaneo | Cifrado / auditoría |
| `10_controles_aws_en_vivo.txt` | Texto completo de los controles de AWS (KMS, S3, SQS, CloudTrail, ECR, SG, secretos, RDS, IAM) | Todos |
| `10b_escaneo_ecr_red_secretos_iam_rds_en_vivo.jpg` | Hallazgos del escaneo de ECR, tareas sin IP pública, reglas de los SG, secretos con KMS, RDS de E2 sin cifrar (antes), MFA en la raíz y reporte de credenciales | Red / secretos / IAM |
| `11_escaneo_ecr_worker_ANTES.jpg` | 4 CVE altas (`rpm`, `rpm-libs`) y 6 medias (`sqlite-libs`) en la imagen base del worker | Auditoría (H12) |
| `11b_escaneo_ecr_worker_DESPUES_y_rds_en_progreso.jpg` | Tras `dnf upgrade` siguen las 4 altas: AL2023 aún no publica la corrección (riesgo aceptado, H12) | Auditoría (H12) |
| `12_rds_e2_ANTES_sin_cifrar_DESPUES_cifrada_kms.jpg` | RDS de E2: `Cifrada False` → instancia nueva `Cifrada True` con llave KMS propia y no pública | Cifrado (H9) |
| `13_fuerza_bruta_DESPUES_ip_real.txt` | Con la IP real del cliente: 10 × 401 y luego 429 con `Retry-After` | API (H11) |
| `13b_otro_cliente_no_queda_bloqueado.jpg` | Otra IP sigue recibiendo 401 (no 429) y el tablero 200 mientras la IP atacante está bloqueada | API (H11) |
| `14_terraform_destroy.jpg` | `terraform destroy` de los 97 recursos al terminar (costo cero) | Costos |
