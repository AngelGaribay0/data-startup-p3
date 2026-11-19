output "region" {
  value = var.region
}

output "url_tablero" {
  description = "Tablero v3 (URL pública)"
  value       = "http://${aws_lb.principal.dns_name}"
}

output "url_api_ingesta" {
  value = "http://${aws_lb.principal.dns_name}:8000/docs"
}

output "url_api_modelos" {
  value = local.url_modelos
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
