# Un repositorio de imágenes por servicio; escaneo de vulnerabilidades al subir.
# E4: etiquetas inmutables (nadie puede sustituir la imagen "e4" por otra) y cifrado con la llave KMS.
locals {
  repositorios = ["ingesta", "modelos", "tablero", "worker-lambda"]
}

resource "aws_ecr_repository" "repo" {
  for_each             = toset(local.repositorios)
  name                 = "${local.prefijo}/${each.key}"
  image_tag_mutability = "IMMUTABLE"
  force_delete         = true # permite la prueba de fuego destroy/apply

  image_scanning_configuration {
    scan_on_push = true
  }

  encryption_configuration {
    encryption_type = "KMS"
    kms_key         = aws_kms_key.datos.arn
  }
}

resource "aws_ecr_lifecycle_policy" "repo" {
  for_each   = aws_ecr_repository.repo
  repository = each.value.name
  policy = jsonencode({
    rules = [{
      rulePriority = 1
      description  = "Conservar solo las 5 imagenes mas recientes"
      selection    = { tagStatus = "any", countType = "imageCountMoreThan", countNumber = 5 }
      action       = { type = "expire" }
    }]
  })
}
