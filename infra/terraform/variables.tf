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
  default     = "e4"
}

# --------------------------------------------------------------------------- E4 · blindaje
variable "cidr_vpc" {
  description = "Rango de la VPC propia (subredes públicas .0/.1 y privadas .10/.11)"
  type        = string
  default     = "10.40.0.0/16"
}

variable "certificado_arn" {
  description = "ARN de un certificado de ACM para tu dominio. Vacío = certificado autofirmado generado por Terraform"
  type        = string
  default     = ""
}

variable "limite_por_minuto" {
  description = "Peticiones por minuto por cliente en las APIs (respuesta 429 al pasarse)"
  type        = number
  default     = 60
}

variable "ventana_recuperacion_secretos" {
  description = "Días para recuperar un secreto borrado (0 = borrado inmediato, útil para destroy/apply en clase)"
  type        = number
  default     = 0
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
