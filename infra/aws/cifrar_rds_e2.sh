#!/usr/bin/env bash
# =============================================================================
# E4 · Corrección del hallazgo "RDS de E2 sin cifrado en reposo" (StorageEncrypted = False).
#
# AWS no permite activar el cifrado en una instancia existente. El camino es:
#   1) snapshot de la base actual            2) copia del snapshot cifrada con KMS
#   3) nueva instancia desde la copia cifrada (misma red, privada)   4) verificar y cambiar la conexión
# La instancia vieja NO se borra aquí: se borra a mano después de comprobar la nueva (paso final impreso).
#
# Ejecutar en AWS CloudShell (usuario con permisos de RDS y KMS):   bash infra/aws/cifrar_rds_e2.sh
# =============================================================================
set -euo pipefail
ORIGEN="${ORIGEN:-gamer-house-db}"
DESTINO="${DESTINO:-gamer-house-db-cifrada}"
ALIAS="alias/gamer-house-rds"
FECHA="$(date -u +%Y%m%d%H%M)"
SNAP="${ORIGEN}-sin-cifrar-${FECHA}"
SNAP_CIFRADO="${ORIGEN}-cifrado-kms-${FECHA}"

echo "== ANTES"
aws rds describe-db-instances --db-instance-identifier "$ORIGEN" \
  --query 'DBInstances[0].{Base:DBInstanceIdentifier,Estado:DBInstanceStatus,Cifrada:StorageEncrypted,Publica:PubliclyAccessible}' --output table

echo "== 1/5 Llave KMS administrada por el equipo ($ALIAS)"
if ! aws kms describe-key --key-id "$ALIAS" >/dev/null 2>&1; then
  LLAVE=$(aws kms create-key --description "Gamer House: cifrado en reposo de RDS (E4)" --query KeyMetadata.KeyId --output text)
  aws kms create-alias --alias-name "$ALIAS" --target-key-id "$LLAVE"
  aws kms enable-key-rotation --key-id "$LLAVE"
fi
LLAVE_ARN=$(aws kms describe-key --key-id "$ALIAS" --query KeyMetadata.Arn --output text)
echo "   $LLAVE_ARN (rotación anual: $(aws kms get-key-rotation-status --key-id "$LLAVE_ARN" --query KeyRotationEnabled))"

ESTADO=$(aws rds describe-db-instances --db-instance-identifier "$ORIGEN" --query 'DBInstances[0].DBInstanceStatus' --output text)
if [ "$ESTADO" = "stopped" ]; then
  echo "== La base está detenida: se enciende para tomar el snapshot"
  aws rds start-db-instance --db-instance-identifier "$ORIGEN" >/dev/null
fi
aws rds wait db-instance-available --db-instance-identifier "$ORIGEN"

echo "== 2/5 Snapshot de la base sin cifrar ($SNAP)"
aws rds create-db-snapshot --db-instance-identifier "$ORIGEN" --db-snapshot-identifier "$SNAP" >/dev/null
aws rds wait db-snapshot-available --db-snapshot-identifier "$SNAP"

echo "== 3/5 Copia del snapshot cifrada con KMS ($SNAP_CIFRADO)"
aws rds copy-db-snapshot --source-db-snapshot-identifier "$SNAP" --target-db-snapshot-identifier "$SNAP_CIFRADO" \
  --kms-key-id "$LLAVE_ARN" >/dev/null
aws rds wait db-snapshot-available --db-snapshot-identifier "$SNAP_CIFRADO"

echo "== 4/5 Nueva instancia cifrada en la misma red privada ($DESTINO)"
read -r CLASE GRUPO_SUBREDES SG <<<"$(aws rds describe-db-instances --db-instance-identifier "$ORIGEN" \
  --query 'DBInstances[0].[DBInstanceClass,DBSubnetGroup.DBSubnetGroupName,VpcSecurityGroups[0].VpcSecurityGroupId]' --output text)"
aws rds restore-db-instance-from-db-snapshot --db-instance-identifier "$DESTINO" --db-snapshot-identifier "$SNAP_CIFRADO" \
  --db-instance-class "$CLASE" --db-subnet-group-name "$GRUPO_SUBREDES" --vpc-security-group-ids "$SG" \
  --no-publicly-accessible --no-multi-az --copy-tags-to-snapshot >/dev/null
aws rds wait db-instance-available --db-instance-identifier "$DESTINO"

echo "== 5/5 DESPUÉS"
aws rds describe-db-instances --db-instance-identifier "$DESTINO" \
  --query 'DBInstances[0].{Base:DBInstanceIdentifier,Cifrada:StorageEncrypted,Llave:KmsKeyId,Publica:PubliclyAccessible,Endpoint:Endpoint.Address}' --output table
NUEVO=$(aws rds describe-db-instances --db-instance-identifier "$DESTINO" --query 'DBInstances[0].Endpoint.Address' --output text)

cat <<EOF

Siguientes pasos (a mano, después de revisar):
  1. En la VM de E2 cambia el host de DATABASE_URL en /opt/gamer-house/.env por:  $NUEVO
     y reinicia el worker:  sudo systemctl restart gh-worker
  2. Comprueba que el worker escribe en la base nueva (journalctl -u gh-worker -n 20).
  3. Borra la base y el snapshot SIN cifrar (no se pueden recuperar después):
       aws rds delete-db-instance --db-instance-identifier $ORIGEN --skip-final-snapshot
       aws rds delete-db-snapshot --db-snapshot-identifier $SNAP
  4. Apaga la base nueva si no la vas a usar:  aws rds stop-db-instance --db-instance-identifier $DESTINO
EOF
