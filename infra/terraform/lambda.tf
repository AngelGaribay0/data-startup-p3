# Worker serverless: SQS dispara la Lambda con cada mensaje (se paga por ejecución, no por hora)
resource "aws_cloudwatch_log_group" "worker" {
  name              = "/aws/lambda/${local.prefijo}-worker"
  retention_in_days = 14
  kms_key_id        = aws_kms_key.datos.arn # E4
}

resource "aws_lambda_function" "worker" {
  count         = var.desplegar_computo ? 1 : 0
  function_name = "${local.prefijo}-worker"
  description   = "Limpia cada CSV de raw/ y actualiza clean/ (limpieza.py)"
  role          = aws_iam_role.worker_lambda.arn
  package_type  = "Image"
  image_uri     = "${aws_ecr_repository.repo["worker-lambda"].repository_url}:${var.imagen_tag}"
  architectures = ["x86_64"]
  timeout       = 60                    # segundos; la cola usa 360 s de visibilidad (6×)
  memory_size   = 1024                  # MB; más memoria también da más CPU (pandas)
  kms_key_arn   = aws_kms_key.datos.arn # E4: variables de entorno cifradas con la llave del proyecto
  # E4: la Lambda queda fuera de la VPC a propósito: solo habla con S3 y SQS (servicios de AWS, por HTTPS) y
  # así no necesita NAT. Riesgo aceptado y documentado en la matriz de riesgos.

  environment {
    variables = {
      S3_BUCKET_NAME = aws_s3_bucket.datalake.bucket
      SQS_QUEUE_URL  = aws_sqs_queue.ingesta.url
    }
  }

  depends_on = [aws_cloudwatch_log_group.worker, aws_iam_role_policy.worker]
}

resource "aws_lambda_event_source_mapping" "cola" {
  count                   = var.desplegar_computo ? 1 : 0
  event_source_arn        = aws_sqs_queue.ingesta.arn
  function_name           = aws_lambda_function.worker[0].arn
  batch_size              = 1
  function_response_types = ["ReportBatchItemFailures"] # solo se reintentan los mensajes que fallaron
}
