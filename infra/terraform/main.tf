data "aws_caller_identity" "actual" {}

# E4: la red es una VPC propia con subredes públicas y privadas (vpc.tf); E3 usaba la VPC por defecto.
locals {
  prefijo = var.proyecto
  cuenta  = data.aws_caller_identity.actual.account_id
}
