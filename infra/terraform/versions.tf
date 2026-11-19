terraform {
  required_version = ">= 1.5"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = ">= 5.40, < 7.0"
    }
  }
  # Estado local (terraform.tfstate, excluido de Git). En un equipo real iría en S3 con bloqueo.
}

provider "aws" {
  region = var.region
  default_tags {
    tags = {
      Proyecto      = "gamer-house-colima"
      Entrega       = "E3"
      GestionadoPor = "terraform"
    }
  }
}
