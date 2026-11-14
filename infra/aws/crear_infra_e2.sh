#!/usr/bin/env bash
# =============================================================================
# Gamer House Colima · Infraestructura base de E2 con AWS CLI
# Ejecutar en AWS CloudShell (ya trae la CLI y tus credenciales de usuario IAM, NO de la cuenta raíz):
#   git clone https://github.com/AngelGaribay0/data-startup-p3.git && cd data-startup-p3
#   bash infra/aws/crear_infra_e2.sh
#
# Crea (o reutiliza si ya existen):
#   * bucket del data lake con acceso público bloqueado y cifrado en reposo (SSE-S3)
#   * cola de mensajes fallidos (DLQ) y cola de ingesta con redrive policy (3 intentos)
#   * rol de la VM (API + tablero) y rol del worker, ambos de mínimo privilegio
# En E3 todo esto se reemplaza por Terraform (infra/terraform/).
# =============================================================================
set -euo pipefail

REGION="${AWS_REGION:-us-east-1}"
BUCKET="${BUCKET:-gamer-house-colima-datalake}"
COLA="${COLA:-gamer-house-ingesta}"
DLQ="${COLA}-dlq"
ROL_VM="gamer-house-vm-role"
ROL_WORKER="gamer-house-worker-role"
PERFIL_VM="gamer-house-vm-profile"
CUENTA="$(aws sts get-caller-identity --query Account --output text)"
DIR="$(cd "$(dirname "$0")" && pwd)/politicas"
TMP="$(mktemp -d)"

echo "Cuenta: $CUENTA · Región: $REGION · Bucket: $BUCKET · Cola: $COLA"

render() {  # sustituye los marcadores de las plantillas de políticas
  sed -e "s/BUCKET/$BUCKET/g" -e "s/REGION/$REGION/g" -e "s/CUENTA/$CUENTA/g" -e "s/COLA/$COLA/g" "$DIR/$1" > "$TMP/$1"
  echo "file://$TMP/$1"
}

# ---------------------------------------------------------------- 1. Data lake S3
if aws s3api head-bucket --bucket "$BUCKET" 2>/dev/null; then
  echo "✔ Bucket $BUCKET ya existe"
else
  if [ "$REGION" = "us-east-1" ]; then
    aws s3api create-bucket --bucket "$BUCKET" --region "$REGION" >/dev/null
  else
    aws s3api create-bucket --bucket "$BUCKET" --region "$REGION" \
      --create-bucket-configuration LocationConstraint="$REGION" >/dev/null
  fi
  echo "✔ Bucket $BUCKET creado"
fi
aws s3api put-public-access-block --bucket "$BUCKET" --public-access-block-configuration \
  BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true
aws s3api put-bucket-encryption --bucket "$BUCKET" --server-side-encryption-configuration \
  '{"Rules":[{"ApplyServerSideEncryptionByDefault":{"SSEAlgorithm":"AES256"}}]}'
echo "✔ Acceso público bloqueado y cifrado en reposo activo"

# ---------------------------------------------------- 2. Cola de fallidos y cola de ingesta
DLQ_URL="$(aws sqs create-queue --queue-name "$DLQ" --region "$REGION" \
  --attributes MessageRetentionPeriod=1209600 --query QueueUrl --output text)"
DLQ_ARN="$(aws sqs get-queue-attributes --queue-url "$DLQ_URL" --attribute-names QueueArn \
  --query Attributes.QueueArn --output text)"
cat > "$TMP/cola.json" <<EOF
{
  "VisibilityTimeout": "120",
  "ReceiveMessageWaitTimeSeconds": "20",
  "MessageRetentionPeriod": "345600",
  "SqsManagedSseEnabled": "true",
  "RedrivePolicy": "{\"deadLetterTargetArn\":\"$DLQ_ARN\",\"maxReceiveCount\":\"3\"}"
}
EOF
COLA_URL="$(aws sqs create-queue --queue-name "$COLA" --region "$REGION" \
  --attributes "file://$TMP/cola.json" --query QueueUrl --output text)"
echo "✔ Cola $COLA con DLQ $DLQ (3 intentos antes de mandar a fallidos)"

# ------------------------------------------------------------ 3. Rol de la VM (API + tablero)
if ! aws iam get-role --role-name "$ROL_VM" >/dev/null 2>&1; then
  aws iam create-role --role-name "$ROL_VM" --assume-role-policy-document "$(render vm-confianza.json)" \
    --description "VM de Gamer House: API de ingesta (raw/ + cola) y tablero (clean/)" >/dev/null
fi
aws iam put-role-policy --role-name "$ROL_VM" --policy-name minimo-privilegio \
  --policy-document "$(render vm-permisos.json)"
if ! aws iam get-instance-profile --instance-profile-name "$PERFIL_VM" >/dev/null 2>&1; then
  aws iam create-instance-profile --instance-profile-name "$PERFIL_VM" >/dev/null
  aws iam add-role-to-instance-profile --instance-profile-name "$PERFIL_VM" --role-name "$ROL_VM"
fi
echo "✔ Rol $ROL_VM y perfil de instancia $PERFIL_VM"

# -------------------------------------------------------------- 4. Rol del worker
sleep 10  # IAM tarda unos segundos en reconocer el rol de la VM como principal
if ! aws iam get-role --role-name "$ROL_WORKER" >/dev/null 2>&1; then
  aws iam create-role --role-name "$ROL_WORKER" --assume-role-policy-document "$(render worker-confianza.json)" \
    --description "Worker de limpieza de Gamer House: lee raw/, escribe clean/, consume la cola" >/dev/null
fi
aws iam put-role-policy --role-name "$ROL_WORKER" --policy-name minimo-privilegio \
  --policy-document "$(render worker-permisos.json)"
WORKER_ARN="$(aws iam get-role --role-name "$ROL_WORKER" --query Role.Arn --output text)"
echo "✔ Rol $ROL_WORKER"

cat <<EOF

================ Copia estos valores al .env de la VM ================
AWS_DEFAULT_REGION=$REGION
S3_BUCKET_NAME=$BUCKET
SQS_QUEUE_URL=$COLA_URL
WORKER_ROLE_ARN=$WORKER_ARN
# Cola de mensajes fallidos (para revisar): $DLQ_URL
# Al lanzar la VM, elige el perfil de instancia: $PERFIL_VM
=======================================================================
EOF
rm -rf "$TMP"
