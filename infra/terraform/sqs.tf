# Colas FIFO: un solo grupo de mensajes ⇒ las cargas se procesan una por una y en orden,
# así dos ejecuciones de la Lambda nunca reescriben clean/ al mismo tiempo.
# E4: cifradas con la llave KMS del proyecto (E3: SSE administrado por SQS).
resource "aws_sqs_queue" "dlq" {
  name                              = "${local.prefijo}-ingesta-dlq.fifo"
  fifo_queue                        = true
  message_retention_seconds         = 1209600 # 14 días para revisar los mensajes fallidos
  kms_master_key_id                 = aws_kms_key.datos.arn
  kms_data_key_reuse_period_seconds = 300
}

resource "aws_sqs_queue" "ingesta" {
  name                              = "${local.prefijo}-ingesta.fifo"
  fifo_queue                        = true
  visibility_timeout_seconds        = 360 # ≥ 6 × el timeout de la Lambda (60 s), como recomienda AWS
  receive_wait_time_seconds         = 20
  message_retention_seconds         = 345600
  kms_master_key_id                 = aws_kms_key.datos.arn
  kms_data_key_reuse_period_seconds = 300
  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.dlq.arn
    maxReceiveCount     = 3
  })
}
