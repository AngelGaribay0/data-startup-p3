#!/usr/bin/env bash
# =============================================================================
# Despliegue completo (E3, blindado en E4) en dos fases (también es la "prueba de fuego" tras un destroy):
#   1) terraform crea red, llave KMS, secretos, CloudTrail, bucket, colas, roles y repositorios ECR
#   2) se construyen y suben las 4 imágenes a ECR
#   3) terraform crea la Lambda, ECS Fargate, el balanceador y el autoescalado
#   4) se suben los datos y los modelos al bucket
# Requisitos: terraform, aws cli v2 (con tu usuario IAM), docker. Ejecutar desde la raíz del repo:
#   bash infra/terraform/desplegar.sh
# =============================================================================
set -euo pipefail
RAIZ="$(cd "$(dirname "$0")/../.." && pwd)"
TF="$RAIZ/infra/terraform"
# E4: las etiquetas de ECR son inmutables, así que cada despliegue usa una etiqueta nueva
TAG="${TAG:-e4-$(date -u +%Y%m%d%H%M)}"

echo "▶ Fase 1/4: red, KMS, secretos, CloudTrail, bucket, colas, IAM y ECR (etiqueta $TAG)"
terraform -chdir="$TF" init -input=false
# Si el cómputo ya existe (redespliegue), la fase 1 NO lo apaga: solo se aplican la base y luego las imágenes nuevas
if terraform -chdir="$TF" state list 2>/dev/null | grep -q '^aws_ecs_service\.'; then
  echo "  (el cómputo ya existe: se conserva y se actualiza en la fase 3)"
else
  terraform -chdir="$TF" apply -var desplegar_computo=false -var imagen_tag="$TAG"
fi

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
  # CloudShell guarda las capas con el driver vfs (copias completas): se borra cada imagen ya subida
  docker image rm "$destino" >/dev/null 2>&1 || true
  docker builder prune -af >/dev/null 2>&1 || true
}
construir ingesta services/ingesta/Dockerfile
construir modelos services/modelos/Dockerfile
construir tablero services/tablero/Dockerfile
construir worker-lambda services/worker/Dockerfile.lambda

echo "▶ Fase 3/4: Lambda, ECS Fargate en subredes privadas, ALB HTTPS y autoescalado"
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
SECRETO="$(terraform -chdir="$TF" output -raw secreto_llave_mostrador)"
echo "Listo. Los servicios tardan 2-3 minutos en pasar el health check del balanceador."
echo "La llave del mostrador está en Secrets Manager ($SECRETO). Para subir ventas:"
echo '  LLAVE=$(aws secretsmanager get-secret-value --secret-id '"$SECRETO"' --query SecretString --output text)'
echo '  curl -k -H "X-API-Key: $LLAVE" -F file=@corte.csv '"$(terraform -chdir="$TF" output -raw url_tablero)"'ingesta/ventas/csv'
echo "(-k solo porque el certificado es autofirmado; con dominio propio y certificado de ACM no hace falta)"
