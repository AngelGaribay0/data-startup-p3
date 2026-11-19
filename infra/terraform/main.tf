data "aws_caller_identity" "actual" {}

# Red: la VPC por defecto con subredes públicas (E4 la reemplaza por una VPC propia con subredes privadas)
data "aws_vpc" "default" {
  default = true
}

data "aws_subnets" "default" {
  filter {
    name   = "vpc-id"
    values = [data.aws_vpc.default.id]
  }
}

locals {
  prefijo  = var.proyecto
  cuenta   = data.aws_caller_identity.actual.account_id
  subredes = length(var.subredes) > 0 ? var.subredes : data.aws_subnets.default.ids
}
