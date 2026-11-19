#!/usr/bin/env bash
# =============================================================================
# Despliegue completo de E3 en dos fases (también es la "prueba de fuego" después de un destroy):
#   1) terraform crea bucket, colas, roles y repositorios ECR (sin cómputo todavía)
#   2) se construyen y suben las 4 imágenes a ECR
#   3) terraform crea la Lambda, ECS Fargate, el balanceador y el autoescalado
#   4) se suben los datos y los modelos al bucket
# Requisitos: terraform, aws cli v2 (con tu usuario IAM), docker. Ejecutar desde la raíz del repo:
#   bash infra/terraform/desplegar.sh
# =============================================================================
set -euo pipefail
RAIZ="$(cd "$(dirname "$0")/../.." && pwd)"
TF="$RAIZ/infra/terraform"
TAG="${TAG:-e3}"

echo "▶ Fase 1/4: infraestructura base (bucket, colas, IAM, ECR)"
terraform -chdir="$TF" init -input=false
terraform -chdir="$TF" apply -var desplegar_computo=false -var imagen_tag="$TAG"

REGION="$(terraform -chdir="$TF" output -raw region)"
REGISTRO="$(terraform -chdir="$TF" output -raw ecr_registro)"
BUCKET="$(terraform -chdir="$TF" output -raw bucket)"

echo "▶ Fase 2/4: imágenes → ECR ($REGISTRO)"
aws ecr get-login-password --region "$REGION" | docker login --username AWS --password-stdin "$REGISTRO"
construir() {  # $1 = repositorio, $2 = Dockerfile
  local destino="$REGISTRO/gamer-house/$1:$TAG"
  # linux/amd64 porque Fargate y la Lambda corren en x86_64; --provenance=false porque Lambda no acepta índices OCI
  docker build --platform linux/amd64 --provenance=false -f "$RAIZ/$2" -t "$destino" "$RAIZ"
  docker push "$destino"
}
construir ingesta services/ingesta/Dockerfile
construir modelos services/modelos/Dockerfile
construir tablero services/tablero/Dockerfile
construir worker-lambda services/worker/Dockerfile.lambda

echo "▶ Fase 3/4: Lambda, ECS Fargate, balanceador y autoescalado"
terraform -chdir="$TF" apply -var desplegar_computo=true -var imagen_tag="$TAG"

echo "▶ Fase 4/4: datos y modelos al bucket"
if [ -f "$RAIZ/data/clean/ventas_gamer_house_clean.csv" ]; then
  aws s3 cp "$RAIZ/data/raw/ventas_gamer_house_raw.csv" "s3://$BUCKET/raw/ventas_gamer_house_raw.csv"
  aws s3 cp "$RAIZ/data/clean/ventas_gamer_house_clean.csv" "s3://$BUCKET/clean/ventas_gamer_house_clean.csv"
  aws s3 cp "$RAIZ/data/clean/reporte_limpieza.json" "s3://$BUCKET/clean/reporte_limpieza.json"
else
  echo "⚠ No hay data/clean/: ejecuta 'python generar_ventas.py' y vuelve a correr esta fase"
fi
aws s3 sync "$RAIZ/models" "s3://$BUCKET/models"
# Los servicios arrancaron antes de que hubiera datos: se reinician para que los lean
for svc in modelos tablero; do
  aws ecs update-service --cluster gamer-house --service "gamer-house-$svc" --force-new-deployment \
    --region "$REGION" --query 'service.serviceName' --output text
done

echo
terraform -chdir="$TF" output
echo "Listo. Los servicios tardan 2-3 minutos en pasar el health check del balanceador."
