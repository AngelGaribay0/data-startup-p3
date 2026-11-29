# Infraestructura como código · Gamer House Colima (E4, blindada)

Terraform crea **todo** el sistema a partir de estos archivos: si se borra, se vuelve a levantar igual.
En E4 se añadió la red privada, el cifrado con KMS, los secretos, CloudTrail y el ALB solo en 443 (ver `docs/E4-blindaje.md`).

| Archivo | Crea |
| :--- | :--- |
| `vpc.tf` | VPC 10.40.0.0/16: 2 subredes públicas (ALB, NAT) y 2 privadas (tareas), endpoint de S3, *flow logs*, SG por defecto cerrado |
| `kms.tf` | Llave KMS del equipo con rotación (`alias/gamer-house-datos`) |
| `secretos.tf` | Llaves de API generadas al azar y sus hashes en Secrets Manager |
| `tls.tf` | Certificado autofirmado para el ALB importado a ACM (o `certificado_arn` si hay dominio) |
| `cloudtrail.tf` | CloudTrail multirregión con validación de integridad y bucket de auditoría cifrado |
| `s3.tf` | Bucket del data lake (público bloqueado, SSE-KMS, solo TLS, versionado) |
| `sqs.tf` | Cola **FIFO** de ingesta + cola de fallidos (DLQ, 3 intentos) |
| `iam.tf` | Rol de la Lambda y un rol por servicio de ECS, cada uno con mínimo privilegio |
| `ecr.tf` | 4 repositorios de imágenes con escaneo al subir, etiquetas inmutables y KMS |
| `lambda.tf` | Worker serverless disparado por la cola |
| `ecs.tf` | Clúster Fargate en subredes privadas, balanceador solo HTTPS 443 (`/` tablero · `/ingesta` · `/modelos`), autoescalado de modelos |
| `outputs.tf` | URLs HTTPS, colas, repositorios, secreto de la llave del mostrador, llave KMS y CloudTrail |

## Despliegue

Desde la raíz del repo, con tu usuario IAM configurado (`aws configure`), Docker y Terraform ≥ 1.5:

```bash
python generar_ventas.py                     # data/raw y data/clean (si no existen)
bash infra/terraform/desplegar.sh            # ≈ 10-15 min la primera vez
```

El script corre en dos fases porque la Lambda y ECS necesitan que las imágenes **ya existan** en ECR:
`apply -var desplegar_computo=false` → `docker push` × 4 → `apply` completo → sube datos y modelos.

## Si ya existen recursos de E2

El bucket de E2 tiene el mismo nombre. Para que Terraform lo **adopte sin borrar los datos**:

```bash
cd infra/terraform && terraform init
terraform import aws_s3_bucket.datalake gamer-house-colima-datalake
```

Las colas de E2 (`gamer-house-ingesta`, estándar) no chocan con las de E3 (`gamer-house-ingesta.fifo`). La VM de E2
y sus roles se pueden apagar y borrar: desde E3 la ingesta, el tablero y los modelos corren en contenedores y el worker en Lambda.

## Prueba de fuego: destruir y recrear

```bash
cd infra/terraform
terraform destroy          # borra TODO, incluido el bucket (forzar_borrado_bucket = true) y las imágenes
cd ../.. && bash infra/terraform/desplegar.sh
```

Evidencia para el reporte: la salida de `terraform destroy` ("Destroy complete! Resources: N destroyed"),
la de `apply` ("Apply complete! Resources: N added") y el tablero funcionando otra vez en la URL nueva.

## Conceptos

* **Declarativo:** describimos *cómo debe quedar* la infraestructura; Terraform calcula los pasos (`plan`).
  Un script de AWS CLI (como el de E2) es *imperativo*: lista los pasos y no sabe qué ya existe.
* **Estado (`terraform.tfstate`):** el registro de qué recurso real corresponde a cada bloque. Está fuera de Git
  porque contiene identificadores de la cuenta; en un equipo real se guarda en S3 con bloqueo.
* **Idempotencia:** correr `terraform apply` dos veces seguidas no cambia nada la segunda vez ("No changes").

## Costos (apagar después de la revisión)

El balanceador (≈ USD 0.02/h), el NAT (≈ USD 0.045/h más datos), las tareas Fargate (≈ USD 0.01-0.025/h cada una),
la llave KMS (USD 1 al mes) y los secretos (USD 0.40 al mes cada uno) **no** son gratuitos. Son ≈ USD 3-4 al día: hagan la demo y la prueba de carga, tomen evidencias y ejecuten
`terraform destroy`. La Lambda, S3, SQS y ECR quedan dentro de la capa gratuita con este volumen.
