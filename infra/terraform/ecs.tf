# Contenedores administrados: ECS Fargate (sin servidores que parchar) detrás de un balanceador (ALB).
#
# E4 · Blindaje
#   * Un solo puerto abierto a internet: 443 (HTTPS, TLS 1.2/1.3). E3 tenía 80, 8000 y 8001 en HTTP.
#   * Rutas por prefijo en el mismo 443:  /ingesta/* → API de ingesta · /modelos/* → API de modelos · / → tablero
#   * Las tareas viven en subredes PRIVADAS, sin IP pública, y solo aceptan tráfico del balanceador.
#   * Las llaves llegan como ARN de Secrets Manager; ninguna va en variables de entorno.
locals {
  servicios = {
    tablero = { puerto = 8501, ruta = "", salud = "/_stcore/health", cpu = 512, memoria = 1024 }
    ingesta = { puerto = 8000, ruta = "/ingesta", salud = "/health", cpu = 256, memoria = 512 }
    modelos = { puerto = 8001, ruta = "/modelos", salud = "/health", cpu = 512, memoria = 1024 }
  }
  servicios_activos = { for k, v in local.servicios : k => v if var.desplegar_computo }
  url_publica       = "https://${aws_lb.principal.dns_name}"
  ca_propia         = var.certificado_arn == "" ? tls_self_signed_cert.alb[0].cert_pem : ""

  entorno = {
    tablero = {
      AWS_DEFAULT_REGION         = var.region
      S3_BUCKET_NAME             = aws_s3_bucket.datalake.bucket
      MODELOS_API_URL            = "${local.url_publica}/modelos" # HTTPS también entre servicios
      MODELOS_API_KEY_SECRET_ARN = aws_secretsmanager_secret.llave_cliente["tablero"].arn
      MODELOS_CA_PEM             = local.ca_propia # certificado PÚBLICO del ALB (no es secreto)
    }
    ingesta = {
      AWS_DEFAULT_REGION  = var.region
      S3_BUCKET_NAME      = aws_s3_bucket.datalake.bucket
      SQS_QUEUE_URL       = aws_sqs_queue.ingesta.url
      ROOT_PATH           = "/ingesta"
      DETRAS_DE_PROXY     = "1" # el límite por IP usa la IP real (X-Forwarded-For del ALB)
      API_KEYS_SECRET_ARN = aws_secretsmanager_secret.hashes["ingesta"].arn
      LIMITE_POR_MINUTO   = tostring(var.limite_por_minuto)
    }
    modelos = {
      AWS_DEFAULT_REGION  = var.region
      S3_BUCKET_NAME      = aws_s3_bucket.datalake.bucket
      MODELOS_ORIGEN      = "local" # los modelos vienen en la imagen (models/vN)
      DATOS_ORIGEN        = "s3"
      DATOS_TTL           = "120"
      ROOT_PATH           = "/modelos"
      DETRAS_DE_PROXY     = "1" # el límite por IP usa la IP real (X-Forwarded-For del ALB)
      API_KEYS_SECRET_ARN = aws_secretsmanager_secret.hashes["modelos"].arn
      LIMITE_POR_MINUTO   = tostring(var.limite_por_minuto * 10) # el tablero hace varias consultas por visita
    }
  }
}

resource "aws_ecs_cluster" "principal" {
  name = local.prefijo
  setting {
    name  = "containerInsights"
    value = "enabled" # métricas por tarea para detectar abuso o fallas
  }
}

resource "aws_cloudwatch_log_group" "ecs" {
  name              = "/ecs/${local.prefijo}"
  retention_in_days = 30
  kms_key_id        = aws_kms_key.datos.arn
}

# ------------------------------------------------------------------------------ red
resource "aws_security_group" "alb" {
  name        = "${local.prefijo}-alb"
  description = "Internet solo entra por 443 (HTTPS); el ALB solo sale hacia las tareas"
  vpc_id      = aws_vpc.principal.id
}

resource "aws_vpc_security_group_ingress_rule" "alb_https" {
  security_group_id = aws_security_group.alb.id
  description       = "HTTPS desde internet"
  cidr_ipv4         = "0.0.0.0/0"
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
}

resource "aws_vpc_security_group_egress_rule" "alb_a_tareas" {
  for_each                     = local.servicios
  security_group_id            = aws_security_group.alb.id
  description                  = "Hacia ${each.key}"
  referenced_security_group_id = aws_security_group.tareas.id
  ip_protocol                  = "tcp"
  from_port                    = each.value.puerto
  to_port                      = each.value.puerto
}

resource "aws_security_group" "tareas" {
  name        = "${local.prefijo}-tareas"
  description = "Los contenedores solo aceptan trafico del balanceador y solo salen por HTTPS"
  vpc_id      = aws_vpc.principal.id
}

resource "aws_vpc_security_group_ingress_rule" "tareas_desde_alb" {
  for_each                     = local.servicios
  security_group_id            = aws_security_group.tareas.id
  description                  = "${each.key} solo desde el ALB"
  referenced_security_group_id = aws_security_group.alb.id
  ip_protocol                  = "tcp"
  from_port                    = each.value.puerto
  to_port                      = each.value.puerto
}

resource "aws_vpc_security_group_egress_rule" "tareas_https" {
  security_group_id = aws_security_group.tareas.id
  description       = "Solo HTTPS de salida (ECR, S3, SQS, Secrets Manager, el propio ALB)"
  cidr_ipv4         = "0.0.0.0/0"
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
}

resource "aws_lb" "principal" {
  name                       = "${local.prefijo}-alb"
  load_balancer_type         = "application"
  security_groups            = [aws_security_group.alb.id]
  subnets                    = aws_subnet.publica[*].id
  drop_invalid_header_fields = true # defiende contra contrabando de peticiones HTTP
}

resource "aws_lb_target_group" "svc" {
  for_each             = local.servicios
  name                 = "${local.prefijo}-${each.key}"
  port                 = each.value.puerto
  protocol             = "HTTP" # el TLS termina en el ALB; de ahí a la tarea es tráfico interno de la VPC
  target_type          = "ip"
  vpc_id               = aws_vpc.principal.id
  deregistration_delay = 15

  health_check {
    path                = each.value.salud
    matcher             = "200"
    interval            = 15
    healthy_threshold   = 2
    unhealthy_threshold = 3
  }

  stickiness {
    type    = "lb_cookie"
    enabled = each.key == "tablero" # Streamlit mantiene la sesión en la misma tarea
  }
}

resource "aws_lb_listener" "https" {
  load_balancer_arn = aws_lb.principal.arn
  port              = 443
  protocol          = "HTTPS"
  ssl_policy        = "ELBSecurityPolicy-TLS13-1-2-2021-06" # solo TLS 1.2 y 1.3 con cifrados fuertes
  certificate_arn   = var.certificado_arn != "" ? var.certificado_arn : aws_acm_certificate.propio[0].arn

  default_action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.svc["tablero"].arn
  }
}

resource "aws_lb_listener_rule" "api" {
  for_each     = { for k, v in local.servicios : k => v if v.ruta != "" }
  listener_arn = aws_lb_listener.https.arn
  priority     = each.key == "ingesta" ? 10 : 20

  condition {
    path_pattern {
      values = [each.value.ruta, "${each.value.ruta}/*"]
    }
  }

  action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.svc[each.key].arn
  }
}

# ------------------------------------------------------------------------ servicios
resource "aws_ecs_task_definition" "svc" {
  for_each                 = local.servicios_activos
  family                   = "${local.prefijo}-${each.key}"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = each.value.cpu
  memory                   = each.value.memoria
  execution_role_arn       = aws_iam_role.ecs_ejecucion.arn
  task_role_arn            = aws_iam_role.tarea[each.key].arn

  runtime_platform {
    operating_system_family = "LINUX"
    cpu_architecture        = "X86_64"
  }

  container_definitions = jsonencode([{
    name                   = each.key
    image                  = "${aws_ecr_repository.repo[each.key].repository_url}:${var.imagen_tag}"
    essential              = true
    readonlyRootFilesystem = false # Streamlit y uvicorn escriben en /tmp
    portMappings           = [{ containerPort = each.value.puerto, protocol = "tcp" }]
    environment            = [for k, v in local.entorno[each.key] : { name = k, value = v } if v != ""]
    logConfiguration = {
      logDriver = "awslogs"
      options = {
        "awslogs-group"         = aws_cloudwatch_log_group.ecs.name
        "awslogs-region"        = var.region
        "awslogs-stream-prefix" = each.key
      }
    }
  }])
}

resource "aws_ecs_service" "svc" {
  for_each                          = local.servicios_activos
  name                              = "${local.prefijo}-${each.key}"
  cluster                           = aws_ecs_cluster.principal.id
  task_definition                   = aws_ecs_task_definition.svc[each.key].arn
  desired_count                     = 1
  launch_type                       = "FARGATE"
  health_check_grace_period_seconds = 90

  network_configuration {
    subnets          = aws_subnet.privada[*].id
    security_groups  = [aws_security_group.tareas.id]
    assign_public_ip = false # E4: sin IP pública; salen por el NAT y entran solo por el ALB
  }

  load_balancer {
    target_group_arn = aws_lb_target_group.svc[each.key].arn
    container_name   = each.key
    container_port   = each.value.puerto
  }

  deployment_circuit_breaker {
    enable   = true
    rollback = true # si la versión nueva no pasa el health check, regresa a la anterior
  }

  lifecycle {
    ignore_changes = [desired_count] # lo decide el autoescalado, no Terraform
  }

  depends_on = [aws_lb_listener.https, aws_lb_listener_rule.api, aws_nat_gateway.principal]
}

# ---------------------------------------------------------------------- autoescalado
resource "aws_appautoscaling_target" "modelos" {
  count              = var.desplegar_computo ? 1 : 0
  service_namespace  = "ecs"
  resource_id        = "service/${aws_ecs_cluster.principal.name}/${aws_ecs_service.svc["modelos"].name}"
  scalable_dimension = "ecs:service:DesiredCount"
  min_capacity       = var.modelos_min
  max_capacity       = var.modelos_max
}

resource "aws_appautoscaling_policy" "modelos_cpu" {
  count              = var.desplegar_computo ? 1 : 0
  name               = "${local.prefijo}-modelos-cpu"
  policy_type        = "TargetTrackingScaling"
  service_namespace  = aws_appautoscaling_target.modelos[0].service_namespace
  resource_id        = aws_appautoscaling_target.modelos[0].resource_id
  scalable_dimension = aws_appautoscaling_target.modelos[0].scalable_dimension

  target_tracking_scaling_policy_configuration {
    target_value       = var.cpu_objetivo
    scale_out_cooldown = 30
    scale_in_cooldown  = 120
    predefined_metric_specification {
      predefined_metric_type = "ECSServiceAverageCPUUtilization"
    }
  }
}

resource "aws_appautoscaling_policy" "modelos_peticiones" {
  count              = var.desplegar_computo ? 1 : 0
  name               = "${local.prefijo}-modelos-peticiones"
  policy_type        = "TargetTrackingScaling"
  service_namespace  = aws_appautoscaling_target.modelos[0].service_namespace
  resource_id        = aws_appautoscaling_target.modelos[0].resource_id
  scalable_dimension = aws_appautoscaling_target.modelos[0].scalable_dimension

  target_tracking_scaling_policy_configuration {
    target_value       = var.peticiones_por_tarea
    scale_out_cooldown = 30
    scale_in_cooldown  = 120
    predefined_metric_specification {
      predefined_metric_type = "ALBRequestCountPerTarget"
      resource_label         = "${aws_lb.principal.arn_suffix}/${aws_lb_target_group.svc["modelos"].arn_suffix}"
    }
  }
}
