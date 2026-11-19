# Colas FIFO: un solo grupo de mensajes ⇒ las cargas se procesan una por una y en orden,
# así dos ejecuciones de la Lambda nunca reescriben clean/ al mismo tiempo.
resource "aws_sqs_queue" "dlq" {
  name                      = "${local.prefijo}-ingesta-dlq.fifo"
  fifo_queue                = true
  message_retention_seconds = 1209600 # 14 días para revisar los mensajes fallidos
  sqs_managed_sse_enabled   = true
}

resource "aws_sqs_queue" "ingesta" {
  name                       = "${local.prefijo}-ingesta.fifo"
  fifo_queue                 = true
  visibility_timeout_seconds = 360 # ≥ 6 × el timeout de la Lambda (60 s), como recomienda AWS
  receive_wait_time_seconds  = 20
  message_retention_seconds  = 345600
  sqs_managed_sse_enabled    = true
  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.dlq.arn
    maxReceiveCount     = 3
  })
}
