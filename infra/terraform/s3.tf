# Data lake: raw/ (como llega), clean/ (limpio), models/ (modelos versionados)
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

resource "aws_s3_bucket_server_side_encryption_configuration" "datalake" {
  bucket = aws_s3_bucket.datalake.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256" # en E4 se cambia a una llave de KMS
    }
  }
}

resource "aws_s3_bucket_versioning" "datalake" {
  bucket = aws_s3_bucket.datalake.id
  versioning_configuration {
    status = "Enabled" # si un worker escribe mal clean/, se recupera la versión anterior
  }
}
