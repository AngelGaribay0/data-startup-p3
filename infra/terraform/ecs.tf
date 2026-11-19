# Contenedores administrados: ECS Fargate (sin servidores que parchar) detrás de un balanceador (ALB).
# Un solo ALB con un puerto por servicio: 80 tablero · 8000 ingesta · 8001 modelos.
locals {
  servicios = {
    tablero = { puerto = 8501, publico = 80, salud = "/_stcore/health", cpu = 512, memoria = 1024 }
    ingesta = { puerto = 8000, publico = 8000, salud = "/health", cpu = 256, memoria = 512 }
    modelos = { puerto = 8001, publico = 8001, salud = "/health", cpu = 512, memoria = 1024 }
  }
  servicios_activos = { for k, v in local.servicios : k => v if var.desplegar_computo }
  url_modelos       = "http://${aws_lb.principal.dns_name}:8001"

  entorno = {
    tablero = {
      AWS_DEFAULT_REGION = var.region
      S3_BUCKET_NAME     = aws_s3_bucket.datalake.bucket
      MODELOS_API_URL    = local.url_modelos
    }
    ingesta = {
      AWS_DEFAULT_REGION = var.region
      S3_BUCKET_NAME     = aws_s3_bucket.datalake.bucket
      SQS_QUEUE_URL      = aws_sqs_queue.ingesta.url
    }
    modelos = {
      AWS_DEFAULT_REGION = var.region
      S3_BUCKET_NAME     = aws_s3_bucket.datalake.bucket
      MODELOS_ORIGEN     = "local" # los modelos vienen en la imagen (models/vN)
      DATOS_ORIGEN       = "s3"
      DATOS_TTL          = "120"
    }
  }
}

resource "aws_ecs_cluster" "principal" {
  name = local.prefijo
}

resource "aws_cloudwatch_log_group" "ecs" {
  name              = "/ecs/${local.prefijo}"
  retention_in_days = 14
}

# ------------------------------------------------------------------------------ red
resource "aws_security_group" "alb" {
  name        = "${local.prefijo}-alb"
  description = "Entrada publica al balanceador (E4: solo 443)"
  vpc_id      = data.aws_vpc.default.id

  dynamic "ingress" {
    for_each = local.servicios
    content {
      description = ingress.key
      from_port   = ingress.value.publico
      to_port     = ingress.value.publico
      protocol    = "tcp"
      cidr_blocks = ["0.0.0.0/0"]
    }
  }

  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

resource "aws_security_group" "tareas" {
  name        = "${local.prefijo}-tareas"
  description = "Los contenedores solo aceptan trafico que viene del balanceador"
  vpc_id      = data.aws_vpc.default.id

  ingress {
    description     = "Solo desde el ALB"
    from_port       = 8000
    to_port         = 8501
    protocol        = "tcp"
    security_groups = [aws_security_group.alb.id]
  }

  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

resource "aws_lb" "principal" {
  name               = "${local.prefijo}-alb"
  load_balancer_type = "application"
  security_groups    = [aws_security_group.alb.id]
  subnets            = local.subredes
}

resource "aws_lb_target_group" "svc" {
  for_each             = local.servicios
  name                 = "${local.prefijo}-${each.key}"
  port                 = each.value.puerto
  protocol             = "HTTP"
  target_type          = "ip"
  vpc_id               = data.aws_vpc.default.id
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

resource "aws_lb_listener" "svc" {
  for_each          = local.servicios
  load_balancer_arn = aws_lb.principal.arn
  port              = each.value.publico
  protocol          = "HTTP" # E4: HTTPS con certificado

  default_action {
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
    name         = each.key
    image        = "${aws_ecr_repository.repo[each.key].repository_url}:${var.imagen_tag}"
    essential    = true
    portMappings = [{ containerPort = each.value.puerto, protocol = "tcp" }]
    environment  = [for k, v in local.entorno[each.key] : { name = k, value = v }]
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
    subnets          = local.subredes
    security_groups  = [aws_security_group.tareas.id]
    assign_public_ip = true # sin NAT (costo $0); E4 los mueve a subredes privadas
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

  depends_on = [aws_lb_listener.svc]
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
