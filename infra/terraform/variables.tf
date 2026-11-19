variable "region" {
  description = "Región de AWS"
  type        = string
  default     = "us-east-1"
}

variable "proyecto" {
  description = "Prefijo de todos los recursos"
  type        = string
  default     = "gamer-house"
}

variable "bucket_name" {
  description = "Nombre del bucket del data lake (raw/, clean/, models/)"
  type        = string
  default     = "gamer-house-colima-datalake"
}

variable "forzar_borrado_bucket" {
  description = "true permite que 'terraform destroy' borre el bucket aunque tenga datos (prueba de fuego de E3)"
  type        = bool
  default     = true
}

variable "desplegar_computo" {
  description = "false = solo crea bucket, colas, roles y repositorios ECR (fase 1, antes de subir imágenes)"
  type        = bool
  default     = true
}

variable "imagen_tag" {
  description = "Etiqueta de las imágenes en ECR"
  type        = string
  default     = "e3"
}

variable "subredes" {
  description = "Subredes para ALB y Fargate. Vacío = todas las subredes de la VPC por defecto"
  type        = list(string)
  default     = []
}

variable "modelos_min" {
  description = "Tareas mínimas del servicio de modelos"
  type        = number
  default     = 1
}

variable "modelos_max" {
  description = "Tareas máximas del servicio de modelos"
  type        = number
  default     = 4
}

variable "cpu_objetivo" {
  description = "CPU promedio (%) que el autoescalado intenta mantener en el servicio de modelos"
  type        = number
  default     = 50
}

variable "peticiones_por_tarea" {
  description = "Peticiones por minuto por tarea a partir de las cuales se agrega otra tarea de modelos"
  type        = number
  default     = 600
}
