output "region" {
  value = var.region
}

output "url_tablero" {
  description = "Panel del negocio (HTTPS)"
  value       = "${local.url_publica}/"
}

output "url_api_ingesta" {
  description = "Documentación de la API de ingesta (pide X-API-Key)"
  value       = "${local.url_publica}/ingesta/docs"
}

output "url_api_modelos" {
  value = "${local.url_publica}/modelos/docs"
}

output "certificado_autofirmado" {
  description = "true si el ALB usa el certificado autofirmado (el navegador mostrará una advertencia)"
  value       = var.certificado_arn == ""
}

output "secreto_llave_mostrador" {
  description = "Leer la llave:  aws secretsmanager get-secret-value --secret-id <este valor> --query SecretString --output text"
  value       = aws_secretsmanager_secret.llave_cliente["mostrador"].name
}

output "llave_kms" {
  value = aws_kms_alias.datos.name
}

output "cloudtrail" {
  value = aws_cloudtrail.principal.name
}

output "vpc" {
  value = { id = aws_vpc.principal.id, publicas = aws_subnet.publica[*].id, privadas = aws_subnet.privada[*].id }
}

output "bucket" {
  value = aws_s3_bucket.datalake.bucket
}

output "sqs_queue_url" {
  value = aws_sqs_queue.ingesta.url
}

output "sqs_dlq_url" {
  value = aws_sqs_queue.dlq.url
}

output "ecr_registro" {
  value = "${local.cuenta}.dkr.ecr.${var.region}.amazonaws.com"
}

output "ecr_repositorios" {
  value = { for k, r in aws_ecr_repository.repo : k => r.repository_url }
}

output "cluster_ecs" {
  value = aws_ecs_cluster.principal.name
}
