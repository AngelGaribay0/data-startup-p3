# E4 · Certificado TLS del balanceador.
#
# Con dominio propio: pide un certificado gratuito en ACM para tu dominio y pasa su ARN en var.certificado_arn
# (el navegador lo reconoce sin advertencias).
# Sin dominio (caso del proyecto escolar): Terraform genera un certificado autofirmado para el nombre DNS del
# ALB y lo importa a ACM. El tráfico va igual de cifrado (TLS 1.2/1.3); la diferencia es que el navegador
# muestra una advertencia porque ninguna autoridad pública lo firmó. El tablero confía en él explícitamente
# (MODELOS_CA_PEM) para hablar con la API de modelos por HTTPS sin desactivar la verificación.
resource "tls_private_key" "alb" {
  count       = var.certificado_arn == "" ? 1 : 0
  algorithm   = "ECDSA"
  ecdsa_curve = "P256"
}

resource "tls_self_signed_cert" "alb" {
  count           = var.certificado_arn == "" ? 1 : 0
  private_key_pem = tls_private_key.alb[0].private_key_pem
  dns_names       = [aws_lb.principal.dns_name]

  subject {
    common_name  = aws_lb.principal.dns_name
    organization = "Gamer House Colima"
  }

  validity_period_hours = 24 * 90 # 90 días; se renueva con un nuevo apply
  early_renewal_hours   = 24 * 15
  allowed_uses          = ["key_encipherment", "digital_signature", "server_auth"]
}

resource "aws_acm_certificate" "propio" {
  count            = var.certificado_arn == "" ? 1 : 0
  private_key      = tls_private_key.alb[0].private_key_pem
  certificate_body = tls_self_signed_cert.alb[0].cert_pem

  lifecycle {
    create_before_destroy = true
  }
}
