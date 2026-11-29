terraform {
  required_version = ">= 1.5"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = ">= 5.40, < 7.0"
    }
    random = {
      source  = "hashicorp/random"
      version = ">= 3.5"
    }
    tls = {
      source  = "hashicorp/tls"
      version = ">= 4.0"
    }
  }
  # Estado local (terraform.tfstate, excluido de Git). En un equipo real iría en S3 cifrado con bloqueo:
  # el estado contiene las llaves generadas en secretos.tf (ver la matriz de riesgos de E4).
}

provider "aws" {
  region = var.region
  default_tags {
    tags = {
      Proyecto      = "gamer-house-colima"
      Entrega       = "E4"
      GestionadoPor = "terraform"
    }
  }
}
