# E4 · Cifrado en reposo con una llave administrada por el equipo (KMS), no con la llave genérica de AWS.
#
# Ventajas sobre SSE-S3 / SSE-SQS de E3:
#   * Cada uso de la llave queda en CloudTrail (quién descifró qué y cuándo).
#   * Se puede revocar el acceso a TODOS los datos quitando un permiso de la llave, sin tocar cada servicio.
#   * Rotación automática anual del material criptográfico.
data "aws_iam_policy_document" "llave_datos" {
  # La cuenta administra la llave (sin esto nadie podría cambiar su política después)
  statement {
    sid       = "AdministracionDeLaCuenta"
    actions   = ["kms:*"]
    resources = ["*"]
    principals {
      type        = "AWS"
      identifiers = ["arn:aws:iam::${local.cuenta}:root"]
    }
  }
  # CloudWatch Logs cifra las bitácoras de ECS, Lambda y VPC con esta llave, solo en esta cuenta y región
  statement {
    sid       = "BitacorasDeCloudWatch"
    actions   = ["kms:Encrypt*", "kms:Decrypt*", "kms:ReEncrypt*", "kms:GenerateDataKey*", "kms:Describe*"]
    resources = ["*"]
    principals {
      type        = "Service"
      identifiers = ["logs.${var.region}.amazonaws.com"]
    }
    condition {
      test     = "ArnLike"
      variable = "kms:EncryptionContext:aws:logs:arn"
      values   = ["arn:aws:logs:${var.region}:${local.cuenta}:log-group:*"]
    }
  }
  # CloudTrail cifra los registros de auditoría con esta llave
  statement {
    sid       = "CloudTrailCifra"
    actions   = ["kms:GenerateDataKey*", "kms:DescribeKey"]
    resources = ["*"]
    principals {
      type        = "Service"
      identifiers = ["cloudtrail.amazonaws.com"]
    }
    condition {
      test     = "StringLike"
      variable = "kms:EncryptionContext:aws:cloudtrail:arn"
      values   = ["arn:aws:cloudtrail:*:${local.cuenta}:trail/*"]
    }
  }
}

resource "aws_kms_key" "datos" {
  description             = "Gamer House: cifra data lake, colas, secretos, bitacoras y auditoria"
  enable_key_rotation     = true
  rotation_period_in_days = 365
  deletion_window_in_days = 7 # mínimo permitido; tras un destroy la llave queda 7 días programada para borrarse
  policy                  = data.aws_iam_policy_document.llave_datos.json
}

resource "aws_kms_alias" "datos" {
  name          = "alias/${local.prefijo}-datos"
  target_key_id = aws_kms_key.datos.key_id
}
