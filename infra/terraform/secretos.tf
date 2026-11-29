# E4 · Secretos en AWS Secrets Manager (cifrados con la llave KMS del proyecto). Ninguna contraseña ni llave
# vive en el código, en el repositorio ni en variables de entorno de las tareas: las tareas reciben solo el ARN
# del secreto y lo leen con su propio rol de IAM.
#
#   llave del mostrador ─▶ la usa quien sube las ventas (X-API-Key de la API de ingesta)
#   llave del tablero   ─▶ la usa el tablero para consultar la API de modelos
#   hashes de llaves    ─▶ los usan las APIs para verificar; guardan SHA-256, nunca la llave en claro
#
# Nota: el estado de Terraform contiene los valores generados. Por eso terraform.tfstate está excluido de Git
# (.gitignore) y en un equipo real viviría en un bucket S3 cifrado con bloqueo (ver la matriz de riesgos).
locals {
  clientes_ingesta = ["mostrador"]
  clientes_modelos = ["tablero"]
}

resource "random_password" "llave" {
  for_each = toset(concat(local.clientes_ingesta, local.clientes_modelos))
  length   = 40
  special  = false # va en un encabezado HTTP
}

# --- llaves en claro (las leen solo el cliente correspondiente y los administradores)
resource "aws_secretsmanager_secret" "llave_cliente" {
  for_each                = random_password.llave
  name                    = "${local.prefijo}/llave-${each.key}"
  description             = "Llave X-API-Key del cliente ${each.key}"
  kms_key_id              = aws_kms_key.datos.arn
  recovery_window_in_days = var.ventana_recuperacion_secretos
}

resource "aws_secretsmanager_secret_version" "llave_cliente" {
  for_each      = random_password.llave
  secret_id     = aws_secretsmanager_secret.llave_cliente[each.key].id
  secret_string = each.value.result
}

# --- hashes que usa cada API para validar
resource "aws_secretsmanager_secret" "hashes" {
  for_each                = { ingesta = local.clientes_ingesta, modelos = local.clientes_modelos }
  name                    = "${local.prefijo}/hashes-llaves-${each.key}"
  description             = "SHA-256 de las llaves aceptadas por la API de ${each.key}"
  kms_key_id              = aws_kms_key.datos.arn
  recovery_window_in_days = var.ventana_recuperacion_secretos
}

resource "aws_secretsmanager_secret_version" "hashes" {
  for_each      = { ingesta = local.clientes_ingesta, modelos = local.clientes_modelos }
  secret_id     = aws_secretsmanager_secret.hashes[each.key].id
  secret_string = jsonencode({ for c in each.value : c => sha256(random_password.llave[c].result) })
}
