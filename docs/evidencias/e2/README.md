# Evidencias E2 – Cimientos en AWS

Despliegue real en la cuenta AWS del equipo (región `us-east-1`), capturado el 18-nov-2026 (19-nov 03:xx UTC).

| # | Archivo | Qué demuestra | Responsable |
|---|---------|---------------|-------------|
| 01 | `01_tablero_antes_de_la_carga.jpg` | Tablero Streamlit en la VM leyendo de **AWS S3** con el histórico (2,869 ventas limpias) antes del corte | Samanta |
| 02 | `02_api_ingesta_openapi.jpg` | API de ingesta FastAPI en EC2 (`:8000/docs`): `POST /ventas/csv`, `POST /ventas`, `GET /health` | Ángel |
| 03 | `03_demo_api_202.txt` | Subida del corte `corte_2026-10-01.csv`: HTTP **202** en 0.25 s, `carga_id` devuelto | Ángel |
| 04 | `04_worker_log_y_rds_cargas.jpg` | Log del worker (journalctl): mensaje SQS → limpieza en 0.2 s → upsert en RDS; tabla `cargas` con 2 cargas | Ángel |
| 05 | `05_tablero_despues_de_la_carga.jpg` | KPIs actualizados: ventas $1,761,130 (antes $1,756,830), última semana +4.5 % | Samanta |
| 06 | `06_tablero_auditoria_ultima_carga.jpg` | Auditoría de limpieza de la última carga: 1 duplicado, 1 formato, 1 total, 1 nulo → 8 ventas válidas | Samanta |
| 07 | `07_tablero_tendencia_descomposicion.jpg` | Análisis E2: tendencia y descomposición de la serie diaria | Samanta |
| 08 | `08_tablero_factores_estacionales.jpg` | Factores estacionales por día de la semana | Samanta |
| 09 | `09_sqs_cola_y_dlq.jpg` | Cola SQS + DLQ (`maxReceiveCount` 3), long polling 20 s, visibilidad 120 s, cifrado SSE, DLQ vacía | Ángel |
| 10 | `10_iam_politicas_roles.jpg` | Políticas inline de `gamer-house-vm-role` y `gamer-house-worker-role` (recursos acotados por prefijo) | Ángel |
| 11 | `11_iam_prueba_minimo_privilegio.jpg` | Prueba ejecutada **desde la VM** sin llaves: la VM solo escribe `raw/`; el rol del worker (asumido vía STS) solo lee `raw/`; todo lo demás `AccessDenied` | Ángel |
| 12 | `12_rds_privada_y_security_group.jpg` | RDS PostgreSQL 18.3 `PubliclyAccessible=False`; puerto 5432 solo desde el SG de la VM; conexión desde Internet falla | Ángel |
| 13 | `13_rds_esquema_ventas.jpg` | Esquema `ventas`/`cargas`/`productos` con PK, FK, CHECKs e índices; `gh_lectura` solo tiene `SELECT` | Samanta |
| 14 | `14_pytest_en_vm.jpg` | 27 pruebas automatizadas pasando en la VM de AWS | Samanta |
| 15 | `15_s3_datalake_y_presupuesto.jpg` | Data lake S3 (`raw/` inmutable con prefijo de fecha + `clean/` + reporte), bloqueo de acceso público, presupuesto | Ángel |
| 16 | `16_apagado_vm_y_rds.jpg` | VM y RDS detenidas al terminar para no generar costo | Ángel |

## Notas honestas

- **Cifrado en reposo de RDS:** la instancia se creó sin `StorageEncrypted` (captura 12). Para producción se debe crear con cifrado KMS (no se puede activar sobre una instancia existente; requiere snapshot cifrado y restauración).
- **MFA de la cuenta raíz:** no se puede capturar desde el usuario IAM `admin_25460312`; se documenta con captura desde la cuenta raíz por separado.
- **Notebook E2 ejecutado:** lo ejecuta y sube Samanta (Data Lead).
- La IP pública de la VM (`52.200.129.95`) cambia cada vez que se vuelve a encender.
