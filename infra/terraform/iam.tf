# ============================================================================ Lambda del worker
data "aws_iam_policy_document" "confia_lambda" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "worker_lambda" {
  name               = "${local.prefijo}-worker-lambda"
  description        = "Worker de limpieza: lee raw/, actualiza clean/, consume su cola y escribe su bitacora"
  assume_role_policy = data.aws_iam_policy_document.confia_lambda.json
}

data "aws_iam_policy_document" "worker" {
  statement {
    sid       = "LeerRaw"
    actions   = ["s3:GetObject"]
    resources = ["${aws_s3_bucket.datalake.arn}/raw/*"]
  }
  statement {
    sid       = "ActualizarClean"
    actions   = ["s3:GetObject", "s3:PutObject"]
    resources = ["${aws_s3_bucket.datalake.arn}/clean/*"]
  }
  statement {
    # Sin ListBucket, pedir un archivo que no existe responde AccessDenied en lugar de NoSuchKey
    sid       = "ListarSoloClean"
    actions   = ["s3:ListBucket"]
    resources = [aws_s3_bucket.datalake.arn]
    condition {
      test     = "StringLike"
      variable = "s3:prefix"
      values   = ["clean/*"]
    }
  }
  statement {
    sid       = "ConsumirCola"
    actions   = ["sqs:ReceiveMessage", "sqs:DeleteMessage", "sqs:ChangeMessageVisibility", "sqs:GetQueueAttributes"]
    resources = [aws_sqs_queue.ingesta.arn]
  }
  statement {
    sid       = "Bitacora"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.worker.arn}:*"]
  }
  statement {
    # E4: datos y cola cifrados con la llave del proyecto; solo a través de S3 y SQS, no uso directo
    sid       = "UsarLlaveViaS3ySQS"
    actions   = ["kms:Decrypt", "kms:GenerateDataKey"]
    resources = [aws_kms_key.datos.arn]
    condition {
      test     = "StringEquals"
      variable = "kms:ViaService"
      values   = ["s3.${var.region}.amazonaws.com", "sqs.${var.region}.amazonaws.com", "lambda.${var.region}.amazonaws.com"]
    }
  }
}

resource "aws_iam_role_policy" "worker" {
  name   = "minimo-privilegio"
  role   = aws_iam_role.worker_lambda.id
  policy = data.aws_iam_policy_document.worker.json
}

# ============================================================================ Tareas de ECS
data "aws_iam_policy_document" "confia_ecs" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["ecs-tasks.amazonaws.com"]
    }
  }
}

# Rol de EJECUCIÓN: lo usa ECS para bajar la imagen de ECR y mandar bitácoras (no lo usa el código)
resource "aws_iam_role" "ecs_ejecucion" {
  name               = "${local.prefijo}-ecs-ejecucion"
  assume_role_policy = data.aws_iam_policy_document.confia_ecs.json
}

resource "aws_iam_role_policy_attachment" "ecs_ejecucion" {
  role       = aws_iam_role.ecs_ejecucion.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy"
}

# Rol de TAREA: lo usa el código de cada servicio; cada uno solo puede lo suyo
locals {
  # E4: cada servicio puede leer SOLO su secreto y usar la llave KMS SOLO a través de S3, SQS o Secrets Manager
  via_servicios = ["s3.${var.region}.amazonaws.com", "sqs.${var.region}.amazonaws.com", "secretsmanager.${var.region}.amazonaws.com"]
  permisos_tareas = {
    ingesta = [
      { sid = "EscribirRawYRechazados", actions = ["s3:PutObject"], resources = ["${aws_s3_bucket.datalake.arn}/raw/*", "${aws_s3_bucket.datalake.arn}/rechazados/*"] },
      { sid = "Encolar", actions = ["sqs:SendMessage", "sqs:GetQueueAttributes"], resources = [aws_sqs_queue.ingesta.arn] },
      { sid = "LeerHashesDeLlaves", actions = ["secretsmanager:GetSecretValue"], resources = [aws_secretsmanager_secret.hashes["ingesta"].arn] },
    ]
    modelos = [
      { sid = "LeerCleanYModelos", actions = ["s3:GetObject"], resources = ["${aws_s3_bucket.datalake.arn}/clean/*", "${aws_s3_bucket.datalake.arn}/models/*"] },
      { sid = "ListarBucket", actions = ["s3:ListBucket"], resources = [aws_s3_bucket.datalake.arn] },
      { sid = "LeerHashesDeLlaves", actions = ["secretsmanager:GetSecretValue"], resources = [aws_secretsmanager_secret.hashes["modelos"].arn] },
    ]
    tablero = [
      { sid = "LeerSoloClean", actions = ["s3:GetObject"], resources = ["${aws_s3_bucket.datalake.arn}/clean/*"] },
      { sid = "LeerSuLlave", actions = ["secretsmanager:GetSecretValue"], resources = [aws_secretsmanager_secret.llave_cliente["tablero"].arn] },
    ]
  }
}

resource "aws_iam_role" "tarea" {
  for_each           = toset(keys(local.permisos_tareas))
  name               = "${local.prefijo}-tarea-${each.key}"
  assume_role_policy = data.aws_iam_policy_document.confia_ecs.json
}

resource "aws_iam_role_policy" "tarea" {
  for_each = toset(keys(local.permisos_tareas))
  name     = "minimo-privilegio"
  role     = aws_iam_role.tarea[each.key].id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = concat([for s in local.permisos_tareas[each.key] : {
      Sid      = s.sid
      Effect   = "Allow"
      Action   = s.actions
      Resource = s.resources
      }], [{
      Sid       = "UsarLlaveSoloViaServicios"
      Effect    = "Allow"
      Action    = ["kms:Decrypt", "kms:GenerateDataKey"]
      Resource  = aws_kms_key.datos.arn
      Condition = { StringEquals = { "kms:ViaService" = local.via_servicios } }
    }])
  })
}
