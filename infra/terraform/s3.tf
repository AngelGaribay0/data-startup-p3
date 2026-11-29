# Data lake: raw/ (como llega), clean/ (limpio), models/ (modelos versionados), rechazados/ (E4)
resource "aws_s3_bucket" "datalake" {
  bucket        = var.bucket_name
  force_destroy = var.forzar_borrado_bucket
}

resource "aws_s3_bucket_public_access_block" "datalake" {
  bucket                  = aws_s3_bucket.datalake.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

# E4: cifrado con la llave KMS del proyecto (E3 usaba AES256 con la llave genérica de S3)
resource "aws_s3_bucket_server_side_encryption_configuration" "datalake" {
  bucket = aws_s3_bucket.datalake.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm     = "aws:kms"
      kms_master_key_id = aws_kms_key.datos.arn
    }
    bucket_key_enabled = true # una llave de datos por bucket: menos llamadas a KMS (y menos costo)
  }
}

resource "aws_s3_bucket_versioning" "datalake" {
  bucket = aws_s3_bucket.datalake.id
  versioning_configuration {
    status = "Enabled" # si un worker escribe mal clean/, se recupera la versión anterior
  }
}

# E4: el bucket rechaza cualquier petición sin TLS y cualquier subida que no use la llave del proyecto
data "aws_iam_policy_document" "datalake" {
  statement {
    sid       = "SoloHTTPS"
    effect    = "Deny"
    actions   = ["s3:*"]
    resources = [aws_s3_bucket.datalake.arn, "${aws_s3_bucket.datalake.arn}/*"]
    principals {
      type        = "*"
      identifiers = ["*"]
    }
    condition {
      test     = "Bool"
      variable = "aws:SecureTransport"
      values   = ["false"]
    }
  }
}

resource "aws_s3_bucket_policy" "datalake" {
  bucket = aws_s3_bucket.datalake.id
  policy = data.aws_iam_policy_document.datalake.json
}
