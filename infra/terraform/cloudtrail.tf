# E4 · Bitácora de auditoría: CloudTrail registra cada llamada a la API de AWS (quién, qué, cuándo, desde dónde)
# en todas las regiones, con validación de integridad (se detecta si alguien borra o altera un archivo) y
# cifrada con la llave KMS. Además registra las escrituras y lecturas de objetos del data lake.
resource "aws_s3_bucket" "auditoria" {
  bucket        = "${var.bucket_name}-auditoria"
  force_destroy = var.forzar_borrado_bucket
}

resource "aws_s3_bucket_public_access_block" "auditoria" {
  bucket                  = aws_s3_bucket.auditoria.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "auditoria" {
  bucket = aws_s3_bucket.auditoria.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm     = "aws:kms"
      kms_master_key_id = aws_kms_key.datos.arn
    }
    bucket_key_enabled = true
  }
}

resource "aws_s3_bucket_versioning" "auditoria" {
  bucket = aws_s3_bucket.auditoria.id
  versioning_configuration {
    status = "Enabled"
  }
}

data "aws_iam_policy_document" "auditoria" {
  statement {
    sid       = "CloudTrailRevisaPermisos"
    actions   = ["s3:GetBucketAcl"]
    resources = [aws_s3_bucket.auditoria.arn]
    principals {
      type        = "Service"
      identifiers = ["cloudtrail.amazonaws.com"]
    }
  }
  statement {
    sid       = "CloudTrailEscribe"
    actions   = ["s3:PutObject"]
    resources = ["${aws_s3_bucket.auditoria.arn}/AWSLogs/${local.cuenta}/*"]
    principals {
      type        = "Service"
      identifiers = ["cloudtrail.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "s3:x-amz-acl"
      values   = ["bucket-owner-full-control"]
    }
  }
  statement {
    sid       = "SoloHTTPS"
    effect    = "Deny"
    actions   = ["s3:*"]
    resources = [aws_s3_bucket.auditoria.arn, "${aws_s3_bucket.auditoria.arn}/*"]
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

resource "aws_s3_bucket_policy" "auditoria" {
  bucket = aws_s3_bucket.auditoria.id
  policy = data.aws_iam_policy_document.auditoria.json
}

resource "aws_cloudtrail" "principal" {
  name                          = "${local.prefijo}-auditoria"
  s3_bucket_name                = aws_s3_bucket.auditoria.id
  is_multi_region_trail         = true
  include_global_service_events = true
  enable_log_file_validation    = true
  kms_key_id                    = aws_kms_key.datos.arn

  event_selector {
    read_write_type           = "All"
    include_management_events = true
    data_resource {
      type   = "AWS::S3::Object"
      values = ["${aws_s3_bucket.datalake.arn}/"] # quién subió, leyó o borró cada archivo del data lake
    }
  }

  depends_on = [aws_s3_bucket_policy.auditoria]
}
