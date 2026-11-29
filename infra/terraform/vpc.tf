# E4 · Red privada propia (reemplaza a la VPC por defecto de E3)
#
#   Internet ──443──▶ ALB (subredes PÚBLICAS) ──▶ tareas de ECS (subredes PRIVADAS, sin IP pública)
#                                                   │
#                                                   └─▶ salida a AWS por NAT (ECR, SQS, Secrets Manager) y por
#                                                       el endpoint de S3 (gratis, el tráfico no sale a internet)
#
# Nada de la capa de cómputo es alcanzable desde internet: solo el balanceador tiene IP pública y solo abre el 443.
data "aws_availability_zones" "disponibles" {
  state = "available"
}

locals {
  zonas = slice(data.aws_availability_zones.disponibles.names, 0, 2)
}

resource "aws_vpc" "principal" {
  cidr_block           = var.cidr_vpc
  enable_dns_support   = true
  enable_dns_hostnames = true
  tags                 = { Name = "${local.prefijo}-vpc" }
}

# El grupo de seguridad por defecto queda sin reglas: nada puede usarlo "por accidente" (CIS 5.4)
resource "aws_default_security_group" "cerrado" {
  vpc_id = aws_vpc.principal.id
  tags   = { Name = "${local.prefijo}-default-sin-reglas" }
}

resource "aws_internet_gateway" "principal" {
  vpc_id = aws_vpc.principal.id
  tags   = { Name = "${local.prefijo}-igw" }
}

resource "aws_subnet" "publica" {
  count             = 2
  vpc_id            = aws_vpc.principal.id
  availability_zone = local.zonas[count.index]
  cidr_block        = cidrsubnet(var.cidr_vpc, 8, count.index) # 10.40.0.0/24, 10.40.1.0/24
  tags              = { Name = "${local.prefijo}-publica-${count.index + 1}", Tipo = "publica" }
}

resource "aws_subnet" "privada" {
  count             = 2
  vpc_id            = aws_vpc.principal.id
  availability_zone = local.zonas[count.index]
  cidr_block        = cidrsubnet(var.cidr_vpc, 8, count.index + 10) # 10.40.10.0/24, 10.40.11.0/24
  tags              = { Name = "${local.prefijo}-privada-${count.index + 1}", Tipo = "privada" }
}

# ------------------------------------------------------------------ rutas públicas
resource "aws_route_table" "publica" {
  vpc_id = aws_vpc.principal.id
  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.principal.id
  }
  tags = { Name = "${local.prefijo}-rutas-publicas" }
}

resource "aws_route_table_association" "publica" {
  count          = 2
  subnet_id      = aws_subnet.publica[count.index].id
  route_table_id = aws_route_table.publica.id
}

# ------------------------------------------------------------------ rutas privadas
# Un solo NAT (no uno por zona) para no duplicar el costo en un proyecto escolar; ver la matriz de riesgos.
resource "aws_eip" "nat" {
  domain = "vpc"
  tags   = { Name = "${local.prefijo}-nat" }
}

resource "aws_nat_gateway" "principal" {
  allocation_id = aws_eip.nat.id
  subnet_id     = aws_subnet.publica[0].id
  tags          = { Name = "${local.prefijo}-nat" }
  depends_on    = [aws_internet_gateway.principal]
}

resource "aws_route_table" "privada" {
  vpc_id = aws_vpc.principal.id
  route {
    cidr_block     = "0.0.0.0/0"
    nat_gateway_id = aws_nat_gateway.principal.id
  }
  tags = { Name = "${local.prefijo}-rutas-privadas" }
}

resource "aws_route_table_association" "privada" {
  count          = 2
  subnet_id      = aws_subnet.privada[count.index].id
  route_table_id = aws_route_table.privada.id
}

# Endpoint de puerta de enlace para S3: el tráfico al data lake no pasa por el NAT ni por internet (y es gratis)
resource "aws_vpc_endpoint" "s3" {
  vpc_id            = aws_vpc.principal.id
  service_name      = "com.amazonaws.${var.region}.s3"
  vpc_endpoint_type = "Gateway"
  route_table_ids   = [aws_route_table.privada.id]
  tags              = { Name = "${local.prefijo}-endpoint-s3" }
}

# ------------------------------------------------------------------ bitácora de red
# Flow logs: quién habló con quién (aceptado o rechazado) dentro de la VPC, para investigar incidentes
resource "aws_cloudwatch_log_group" "flujo" {
  name              = "/vpc/${local.prefijo}/flujo"
  retention_in_days = 30
  kms_key_id        = aws_kms_key.datos.arn
}

data "aws_iam_policy_document" "confia_flujo" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["vpc-flow-logs.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "flujo" {
  name               = "${local.prefijo}-flow-logs"
  assume_role_policy = data.aws_iam_policy_document.confia_flujo.json
}

resource "aws_iam_role_policy" "flujo" {
  name = "escribir-flow-logs"
  role = aws_iam_role.flujo.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = ["logs:CreateLogStream", "logs:PutLogEvents", "logs:DescribeLogStreams"]
      Resource = "${aws_cloudwatch_log_group.flujo.arn}:*"
    }]
  })
}

resource "aws_flow_log" "vpc" {
  vpc_id               = aws_vpc.principal.id
  traffic_type         = "ALL"
  log_destination_type = "cloud-watch-logs"
  log_destination      = aws_cloudwatch_log_group.flujo.arn
  iam_role_arn         = aws_iam_role.flujo.arn
}
