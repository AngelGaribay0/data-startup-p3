# E4 · Blindaje: confianza a prueba de ataques

**Gamer House Colima** · Ángel Eduardo Garibay Hernández (Cloud Lead) · Samanta Vanessa De La Cruz Ibañez (Data Lead)
Entrega: 30 de noviembre de 2026 · Cubre: Nube unidad 4 (4.1 a 4.4) y Analítica unidad 3 (3.3, 3.4 y validación de modelos)

> Ningún dueño nos va a dar sus ventas si no puede confiar en nosotros, y un pronóstico que no se valida contra
> la realidad es una promesa sin respaldo. E4 cierra la infraestructura (red privada, solo 443, cifrado con KMS,
> secretos fuera del código, API con llave y límite, bitácora de auditoría), audita el sistema propio con
> herramientas y valida los modelos con honestidad.

| Criterio | Dónde | Resultado en una línea |
|---|---|---|
| Red y cortafuegos (20) | §2, `infra/terraform/vpc.tf`, `ecs.tf` | VPC propia; solo el ALB es público y solo abre 443; tareas en subredes privadas sin IP pública |
| Cifrado y secretos (25) | §3, `kms.tf`, `secretos.tf`, `tls.tf` | KMS propio con rotación en S3, SQS, bitácoras, ECR, Lambda y secretos; TLS 1.2/1.3; llaves en Secrets Manager |
| Protección del API (10) | §4, `services/comun/seguridad.py` | Llave por cliente (`X-API-Key`, se guarda solo su hash) y límite por cliente (429), probados |
| Auditoría (30) | §5, `docs/evidencias/e4/` | 12 hallazgos con antes y después (2 encontrados en la prueba en vivo; 11 corregidos, 1 aceptado): checkov 43 → 30 fallas, pip-audit 116 → 0 vulnerabilidades, gitleaks 0 |
| Matriz de riesgos (15) | §6 | 14 riesgos (4 de IA) con probabilidad × impacto y mitigación concreta |
| Backtesting (35) | §7, notebook E4 | SARIMAX vence al ingenuo estacional: −20.5 % MAE, 18 de 26 semanas (p = 0.038) |
| Modelo recurrente (25) | §7 | LSTM y GRU vencen al ARIMA clásico (3 a 6 % menos MAE) pero no al SARIMAX |
| Cadena de Markov (25) | §7 | Inventario del joystick: 4.4 % de días agotado con la política actual; 1.1 % con la recomendada |
| Validación de datos (15) | §4.3, `services/ingesta/validacion.py` | 10 reglas; rechazan los 25 registros imposibles del histórico; sin ellas, el envenenamiento infla el pronóstico 32 veces |

---

## 1. Responsabilidad compartida

En la nube la seguridad se reparte: **AWS protege la nube** (centros de datos, hardware, red física, hipervisor y
el software de los servicios administrados) y **nosotros protegemos lo que ponemos en la nube** (datos,
identidades, configuración, código y red lógica).

| Componente | AWS protege | Nosotros protegemos (y cómo lo hacemos en E4) |
|---|---|---|
| **S3** (data lake y auditoría) | Durabilidad, discos, cifrado físico, disponibilidad del servicio | Que el bucket no sea público (bloqueo total), cifrado con **nuestra llave KMS**, política que **niega todo sin TLS**, versionado, permisos por prefijo (`raw/`, `clean/`, `rechazados/`) |
| **SQS** (colas FIFO) | Entrega de mensajes, réplica, parches | Cifrado con KMS, quién puede enviar y consumir (solo ingesta y worker), DLQ para mensajes que fallan |
| **Lambda** (worker) | Sistema operativo, entorno de ejecución, aislamiento entre funciones | El código y sus dependencias, el rol de mínimo privilegio, variables de entorno cifradas con KMS |
| **ECS Fargate** (3 servicios) | Servidores, sistema operativo del host, parches del agente | La imagen del contenedor y sus vulnerabilidades, que corra como usuario sin privilegios (`uid 10001`), subredes privadas, roles por servicio |
| **ECR** (imágenes) | Almacenamiento y disponibilidad | Escaneo al subir, etiquetas **inmutables**, cifrado con KMS, qué imágenes se despliegan |
| **ALB** (balanceador) | Disponibilidad, escalado, mitigación DDoS básica (Shield Standard) | Solo 443, política TLS 1.2/1.3, certificado, descartar cabeceras inválidas, reglas de enrutamiento |
| **VPC** (red) | La red física y el aislamiento entre clientes | Diseño de subredes públicas y privadas, grupos de seguridad, NAT, bitácora de flujo (*flow logs*) |
| **KMS** | Los HSM que guardan el material de la llave, la rotación cuando la activamos | La política de la llave (quién puede usarla y para qué), activar la rotación, revocar accesos |
| **Secrets Manager** | Cifrado y disponibilidad del almacén | Qué se guarda (llaves de API y hashes), quién puede leer cada secreto, rotar las llaves |
| **CloudTrail** | Registrar las llamadas a la API de AWS | Activarlo en todas las regiones, cifrar y validar la integridad de los registros, revisarlos |
| **RDS** (E2) | Parches del motor PostgreSQL, respaldos automáticos, hardware | Que no sea pública, cifrado en reposo (hallazgo H9), contraseñas fuera del código, roles de base de datos (`gh_worker`, `gh_lectura`) |
| **Código y datos** | — | Validación de entradas, autenticación, dependencias sin vulnerabilidades, nada de secretos en Git, datos personales mínimos |

---

## 2. Red y cortafuegos

### 2.1 Diseño

```
                 Internet
                    │  solo TCP 443 (HTTPS, TLS 1.2/1.3)
          ┌─────────▼──────────────────────────────── VPC 10.40.0.0/16 ─────────────┐
          │  Subredes PÚBLICAS 10.40.0.0/24 · 10.40.1.0/24 (2 zonas)                │
          │     ALB  ──  /ingesta/*  /modelos/*  /  (tablero)            NAT ──▶ IGW │
          │      │ solo hacia los puertos de las tareas                     ▲        │
          │  Subredes PRIVADAS 10.40.10.0/24 · 10.40.11.0/24 (sin IP pública)│        │
          │     ingesta:8000   modelos:8001   tablero:8501  ── salida solo 443 ──┘   │
          │            └── S3 por endpoint de puerta de enlace (no sale a internet)  │
          └─────────────────────────────────────────────────────────────────────────┘
          Lambda (worker): fuera de la VPC, solo habla con S3 y SQS por HTTPS (riesgo aceptado R13)
```

### 2.2 Reglas documentadas

| Grupo de seguridad | Entrada | Salida |
|---|---|---|
| `gamer-house-alb` | **443/tcp desde 0.0.0.0/0** (lo único abierto a internet) | Solo a `gamer-house-tareas` en 8000, 8001 y 8501 |
| `gamer-house-tareas` | 8000, 8001 y 8501 **solo desde el SG del ALB** | Solo 443/tcp (ECR, S3, SQS, Secrets Manager, el propio ALB) |
| *default* de la VPC | Ninguna | Ninguna (nadie puede usarlo por accidente, CIS 5.4) |

* **Base de datos sin IP pública:** la RDS de E2 tiene `PubliclyAccessible = False` y su SG solo acepta 5432 desde
  el SG de la VM (evidencia E2, captura 12). En la arquitectura de E4 los datos viven en S3 privado y cifrado.
* **SSH:** en E4 **no hay servidores con SSH** (Fargate y Lambda). La VM de E2 solo aceptaba 22 desde la IP del
  equipo y queda **apagada**; si se vuelve a usar, la recomendación es quitar el puerto 22 y entrar con SSM
  Session Manager.
* **Bitácora de flujo** de toda la VPC a CloudWatch (cifrada con KMS, 30 días) para investigar incidentes.

**Antes (E3):** el ALB tenía abiertos 80, 8000 y 8001 en HTTP a todo internet, las tareas tenían IP pública en
la VPC por defecto y la salida estaba abierta a todos los puertos (evidencia E3, captura 02; checkov
CKV_AWS_2, CKV_AWS_103, CKV_AWS_333 y CKV_AWS_382 en `01_checkov_terraform_ANTES_e3.txt`).

---

## 3. Cifrado y secretos

### 3.1 En reposo: una llave KMS del equipo (`alias/gamer-house-datos`, rotación anual)

| Dato | E3 | E4 |
|---|---|---|
| Bucket del data lake (`raw/`, `clean/`, `models/`, `rechazados/`) | AES256 con llave genérica de S3 | **SSE-KMS con nuestra llave** + *bucket key* |
| Bucket de auditoría (CloudTrail) | No existía | SSE-KMS |
| Colas SQS (ingesta y DLQ) | SSE administrado por SQS | **KMS** |
| Bitácoras de CloudWatch (ECS, Lambda, VPC) | Sin cifrado propio | **KMS** |
| Imágenes en ECR | AES256 | **KMS** |
| Variables de entorno de la Lambda | Llave de AWS | **KMS** |
| Secretos (llaves de API) | No existían | **KMS** |
| RDS de E2 | **Sin cifrar** | Script de corrección `infra/aws/cifrar_rds_e2.sh` (H9) |

La política de la llave solo permite usarla a la cuenta, a CloudWatch Logs (para grupos de esta cuenta y región)
y a CloudTrail. Los roles de las tareas y del worker solo pueden usarla **a través de** S3, SQS o Secrets
Manager (condición `kms:ViaService`), nunca directamente. Cada uso queda en CloudTrail.

**Simétrico vs. asimétrico:** KMS cifra los datos con llaves simétricas (AES-256), que son rápidas para grandes
volúmenes. TLS usa criptografía asimétrica (ECDSA P-256 en nuestro certificado) solo para el saludo inicial y
acordar una llave de sesión simétrica.

### 3.2 En tránsito: TLS en todo

* El ALB solo escucha **HTTPS en 443** con la política `ELBSecurityPolicy-TLS13-1-2-2021-06` (TLS 1.2 y 1.3,
  sin cifrados débiles) y descarta cabeceras HTTP inválidas.
* **Tablero → API de modelos** también va por HTTPS a través del ALB, verificando el certificado.
* Los buckets **niegan cualquier petición sin TLS** (`aws:SecureTransport = false` → Deny). S3, SQS, Secrets
  Manager y KMS solo se llaman por HTTPS.
* Del ALB a las tareas el tráfico va por HTTP **dentro de las subredes privadas**. Es la práctica habitual: el
  TLS termina en el balanceador.
* **Certificado:** no tenemos dominio propio, así que Terraform genera un certificado **autofirmado** para el
  nombre DNS del ALB y lo importa a ACM. El cifrado es igual de fuerte; la diferencia es que el navegador muestra
  una advertencia. El tablero confía explícitamente en ese certificado (`MODELOS_CA_PEM`, que es público). Con
  dominio propio basta pasar `certificado_arn` de ACM (riesgo R7).

### 3.3 Secretos: ninguno en el código ni en el repositorio

| Secreto | Dónde vive | Quién lo lee |
|---|---|---|
| Llave del mostrador (sube ventas) | `gamer-house/llave-mostrador` (Secrets Manager, KMS) | Solo el administrador, para entregarla al punto de venta |
| Llave del tablero | `gamer-house/llave-tablero` | Solo el rol de la tarea del tablero |
| Hashes SHA-256 de las llaves aceptadas | `gamer-house/hashes-llaves-ingesta` y `-modelos` | Solo el rol de cada API |

* Las llaves se **generan al azar** con Terraform (`random_password`, 40 caracteres) y **nadie las escribe**.
* Las APIs guardan solo el **hash**: si alguien lee el secreto del servidor, no obtiene las llaves.
* Las tareas reciben el **ARN** del secreto, no su valor; lo leen con su rol y lo vuelven a leer cada 5 minutos
  (una llave rotada entra sin reiniciar).
* **Rotación:** KMS rota su material cada año de forma automática. Las llaves de API se rotan con
  `terraform apply -replace='random_password.llave["mostrador"]'`.
* `gitleaks` sobre los 26 commits del historial: **0 secretos** (`05_gitleaks_historial_git.txt`). El `.env`
  local y `terraform.tfstate` están en `.gitignore`.

---

## 4. Protección del API

### 4.1 Autenticación por llave (`services/comun/seguridad.py`, en ingesta y modelos)

* Encabezado `X-API-Key`. Sin llave o con una inválida → **401** con `WWW-Authenticate: ApiKey`. Comparación en
  tiempo constante (`hmac.compare_digest`).
* **Falla cerrada:** si la API no puede leer sus llaves o no tiene ninguna, responde 503 en lugar de abrirse.
* `/health` y `/docs` siguen públicos: el balanceador necesita la prueba de vida y la documentación no expone datos.
* La documentación OpenAPI muestra el botón **Authorize** con el esquema de la llave.

### 4.2 Límite de peticiones por cliente

* *Token bucket* en memoria: **60 peticiones por minuto por cliente** en la ingesta y 600 en modelos (el tablero
  hace varias consultas por visita). Al pasarse → **429** con `Retry-After`.
* Los intentos con llave inválida se limitan **por IP** (10 por minuto) contra la fuerza bruta. Detrás del ALB se
  usa la IP real del cliente (última de `X-Forwarded-For`, que escribe el ALB; hallazgo H11).
* Cada contenedor corre con un solo proceso de uvicorn para que el conteo sea exacto; el autoescalado (máximo 4
  tareas) acota el tope global y el costo.

**Pruebas** (`06_pruebas_e4.txt`): `test_sin_llave_responde_401_y_no_guarda_nada`,
`test_llave_incorrecta_responde_401`, `test_limite_de_peticiones_por_cliente` (202, 202, 202, **429**),
`test_fuerza_bruta_de_llaves_se_bloquea_por_ip` (10 × 401 y luego 429),
`test_sin_llaves_configuradas_falla_cerrada`, `test_detras_del_balanceador_con_prefijo` y
`test_e4_sin_llave_no_entrega_pronosticos`.

### 4.3 Validación de datos en la ingesta (`services/ingesta/validacion.py`)

| Regla | Rechaza |
|---|---|
| R1 | `id_ticket` sin el formato `GH-12345` |
| R2 | Fecha inválida, **en el futuro** o anterior a 2024 |
| R3 | Hora inválida o **fuera del horario** (09:00 a 22:00) |
| R4 | **Producto que no está en el catálogo** (se toleran mayúsculas y espacios de más) |
| R5 | Categoría distinta a la del catálogo |
| R6 | **Unidades negativas, 0, decimales, más de 50 o el 999** (vacías sí pasan: el worker las imputa) |
| R7 | **Precio** fuera de la mitad al doble del precio de catálogo |
| R8 | Costo negativo o mayor al precio de catálogo |
| R9 | Calificación fuera de 1 a 5 |
| R10 | Total faltante, inválido o negativo |

Lo aceptado va a `raw/` y a la cola; lo rechazado va a `rechazados/` con su línea y motivo, y la respuesta 202
dice cuántos se rechazaron y por qué. Si todo se rechaza → 422 y no se encola nada. Lo **corregible** (nombres
con formato distinto, totales mal multiplicados, unidades vacías) sigue pasando y lo arregla el worker: es
**defensa en profundidad**.

Sobre la bitácora histórica (2,899 registros) las reglas rechazan exactamente los **25 imposibles** que se
sembraron en E1 (15 negativos y 10 con 999). En el notebook, 14 días de ventas falsas a $99,999 inflan el
pronóstico semanal del SARIMAX **32 veces** (de $32,260 reales a $1,026,504); con las reglas nunca entran.

---

## 5. Auditoría de seguridad del sistema propio

**Herramientas:** `checkov` 3.4.11 (configuración de Terraform), `pip-audit` 2.10.1 (dependencias de Python),
`gitleaks` 8.21.2 (secretos en el historial de Git), escaneo de ECR al subir cada imagen, revisión de las
políticas de IAM y CloudTrail. Resultados crudos en `docs/evidencias/e4/`.

> **Sobre Trivy:** el entorno de trabajo no permitió descargar el binario de Trivy. Se usaron `checkov` (mismo
> tipo de análisis de configuración que `trivy config`), `pip-audit` (vulnerabilidades de las dependencias,
> como `trivy fs`) y el escaneo de imágenes de ECR. Para repetirlo con Trivy:
> `trivy config infra/terraform` y `trivy image <cuenta>.dkr.ecr.us-east-1.amazonaws.com/gamer-house/modelos:<etiqueta>`.

| # | Hallazgo (antes) | Riesgo | Corrección (después) | Evidencia antes → después |
|---|---|---|---|---|
| **H1** | ALB con **80, 8000 y 8001 en HTTP** abiertos a internet | Alto: tráfico y llaves en claro | Solo **443 HTTPS** (TLS 1.2/1.3) con rutas `/ingesta`, `/modelos` y `/` | E3 captura 02 · CKV_AWS_2 ×3, CKV_AWS_103 ×3 → 0 |
| **H2** | Tareas de ECS **con IP pública** en la VPC por defecto | Alto: el contenedor es alcanzable sin pasar por el ALB | VPC propia, **subredes privadas**, `assign_public_ip = false` | CKV_AWS_333 → 0 · `vpc.tf` |
| **H3** | Salida de los SG **abierta a todos los puertos** (0.0.0.0/0, `-1`) | Medio: un contenedor comprometido podría sacar datos por cualquier puerto | Tareas: solo 443; ALB: solo hacia las tareas | CKV_AWS_382 ×2 → 0 |
| **H4** | Cifrado con **llaves genéricas** (S3 AES256, SQS, ECR) y bitácoras sin cifrar | Medio: sin control ni registro de quién descifra | **Llave KMS propia** con rotación en S3, SQS, ECR, CloudWatch, Lambda y secretos | CKV_AWS_145, 136 ×4, 158 ×2, 173 → 0 |
| **H5** | API de ingesta y de modelos **sin autenticación ni límite** (la prueba de carga de E3 entró sin credenciales) | Alto: cualquiera podía subir ventas falsas o abusar del pronóstico | Llave por cliente (hash en Secrets Manager) + límite por cliente (429) + bloqueo por IP | E3 captura 10 (Locust anónimo) → 7 pruebas de §4 |
| **H6** | La ingesta **aceptaba registros imposibles** y el worker los "arreglaba" (25 en el histórico) | Alto (IA): envenenamiento de datos | 10 reglas que rechazan antes de `raw/`; rechazos auditables en `rechazados/` | Notebook §5: pronóstico ×32 con datos falsos → rechazados |
| **H7** | `requirements.txt` permitían versiones con **116 vulnerabilidades conocidas** (python-multipart, starlette, Pillow, requests, streamlit, python-dotenv) | Medio: una construcción con caché o un mirror viejo las instalaría | Mínimos subidos a las versiones corregidas y probadas | `03_pip_audit…ANTES` 116 → `04_…DESPUES` **0** |
| **H8** | Etiquetas de ECR **mutables**: en E3 la imagen `modelos:e3` se sobrescribió con otra del mismo nombre | Medio: alguien podría sustituir una imagen sin que se note | `IMMUTABLE` + etiqueta nueva por despliegue (`e4-AAAAMMDDhhmm`) | CKV_AWS_51 ×4 → 0 |
| **H9** | **RDS de E2 sin cifrado** en reposo (`StorageEncrypted = False`) | Medio: un snapshot o disco expuesto revelaría las ventas | Snapshot → copia cifrada con una llave KMS del equipo (`alias/gamer-house-rds`, rotación anual) → instancia nueva `gamer-house-db-cifrada`, privada (`infra/aws/cifrar_rds_e2.sh`) | `10b` (`StorageEncrypted False`) → `12_rds_e2_ANTES…DESPUES…jpg` (**True**, llave KMS, no pública) |
| **H10** | **Sin bitácora de auditoría** propia (sin CloudTrail configurado por el proyecto) | Medio: no se podría investigar un incidente | CloudTrail **multirregión**, validación de integridad, cifrado KMS y eventos de datos del bucket; además *flow logs* y Container Insights | CKV_AWS_65 → 0 · `cloudtrail.tf` · `10_…en_vivo.jpg` (CloudTrail registró cada lectura de llaves) |
| **H11** | *Encontrado en la prueba en vivo:* detrás del ALB la API veía **la IP del balanceador** en vez de la del cliente: 13 intentos con llaves inventadas dieron 13 × 401 y nunca 429 | Alto: la defensa contra fuerza bruta no servía y, al activarse, bloquearía **a todos** los clientes a la vez | El límite por IP usa la IP real que el ALB añade al final de `X-Forwarded-For` (solo con `DETRAS_DE_PROXY=1`, para que nadie la falsifique sin proxy) | `08_red_tls_y_api…` antes → `13_fuerza_bruta_DESPUES…` · prueba `test_detras_del_balanceador_se_limita_la_ip_real_del_cliente` |
| **H12** | *Escaneo de ECR en vivo:* la imagen base de AWS Lambda (Amazon Linux 2023) trae **4 CVE altas** en `rpm`/`rpm-libs` y 6 medias en `sqlite-libs`; las imágenes de ingesta, modelos y tablero solo 1 media | Bajo en la práctica: `rpm` es el gestor de paquetes y el código del worker nunca lo ejecuta ni usa SQLite | Se añadió `dnf upgrade` al construir; **Amazon todavía no publica la versión corregida**, así que el conteo no bajó. Se acepta el riesgo con monitoreo: el escaneo corre en cada imagen y la actualización entra sola en el siguiente despliegue | `11_…ANTES.jpg` → `11b_…DESPUES` (4 altas siguen: pendiente del proveedor) |

### 5.1 Evidencia en vivo (despliegue del 29/nov/2026, `docs/evidencias/e4/07` a `14`)

| Control | Prueba | Resultado |
|---|---|---|
| Solo 443 | Conexión TCP a 443, 80, 8000, 8001, 8501 y 22 del ALB | Solo **443 abierto**; HTTP sin TLS no responde |
| TLS | `openssl s_client` | **TLS 1.3** (`TLS_AES_128_GCM_SHA256`); TLS 1.1 **rechazado** |
| Autenticación | Sin llave, llave inventada, llave de otra API | **401** con `WWW-Authenticate: ApiKey` en los tres casos |
| Uso legítimo | Corte real con la llave del mostrador; pronóstico con la llave del tablero | **202** y **200** |
| Envenenamiento | 1 fila válida + 4 imposibles (fecha futura, 03:00 h con 999 unidades, precio $99,999, producto inventado) | **202 con 4 rechazos** y su motivo (R2, R3+R6, R7, R4); solo la válida llega a `raw/` |
| Límite por cliente | 62 peticiones del mostrador en < 1 min | 60 pasan, la 61 y 62 → **429** |
| Fuerza bruta (H11) | 14 llaves inventadas desde la misma IP | Antes: 14 × 401. Después: 10 × 401 y **429** con `Retry-After`; otra IP sigue en 401 y el tablero en 200 |
| Cifrado | KMS, S3, SQS, secretos, CloudTrail, ECR, Lambda | Todo con `alias/gamer-house-datos` (CMK propia, rotación anual); el bucket niega `aws:SecureTransport = false` |
| Red privada | `assignPublicIp` de los 3 servicios | `DISABLED` |
| Auditoría | CloudTrail multirregión + validación de integridad, `IsLogging = True` | Registró cada `GetSecretValue` con fecha y usuario |
| Imágenes | ECR | `IMMUTABLE`, KMS, escaneo al subir (hallazgo H12) |

**Revisión de IAM:** cada servicio tiene su propio rol con acciones y recursos acotados (`raw/*` solo escritura
para la ingesta, `clean/*` solo lectura para el tablero, un secreto por rol). La prueba de mínimo privilegio de E2
lo demostró en AWS (captura E2-11: todo lo ajeno da *AccessDenied*). E4 añade la condición `kms:ViaService`.
**Revisión de cuentas** (reporte de credenciales de IAM, captura `10b`): la cuenta raíz **tiene MFA y no tiene
llaves de acceso**; el único usuario (`admin_25460312`) tiene MFA activo y su llave se rotó el 27/oct/2026. En la
cuenta solo existen los roles del proyecto (`gamer-house-*`), uno por servicio.
Checkov marca la política de la llave KMS (`kms:*` para la cuenta), pero AWS **la exige**: sin ella nadie podría
volver a administrar la llave.

**Lo que sigue fallando en checkov y por qué** (30 de 289 revisiones):

| Regla | Decisión |
|---|---|
| WAF en el ALB, réplica entre regiones, *deletion protection*, retención de bitácoras de 1 año, *access logs* del ALB y de S3 | Costo o fricción mayores que el beneficio para un negocio de este tamaño; se documentan como mejoras (R8, R9) |
| Lambda dentro de VPC, firma de código, límite de concurrencia, X-Ray | La Lambda solo habla con S3 y SQS por HTTPS; meterla a la VPC requiere NAT o *endpoints* (R13). La cola FIFO de un solo grupo ya limita la concurrencia a 1 |
| DLQ de la Lambda | Falso positivo: la DLQ está en la cola SQS que la dispara (`maxReceiveCount = 3`) |
| Rotación automática de secretos | Las llaves de API se rotan con `terraform apply -replace`; la rotación automática requiere una Lambda adicional |
| Política de la llave KMS con `*` | Exigida por AWS para la cuenta (ver arriba) |
| Target groups en HTTP | El TLS termina en el ALB; el tramo ALB → tarea es interno de la VPC |

---

## 6. Matriz de riesgos (probabilidad × impacto, escala 1 a 5)

| # | Riesgo | P | I | Nivel | Mitigación concreta | Estado |
|---|---|---|---|---|---|---|
| **R1** | **Envenenamiento de datos por la ingesta (IA)**: alguien sube ventas falsas para torcer el pronóstico | 3 | 5 | **15 Alto** | Llave por cliente, 10 reglas de contenido, `rechazados/` auditable, CloudTrail registra quién sube cada archivo | Mitigado |
| **R2** | **Fuga de datos de entrenamiento (IA)**: se filtran `clean/` o los modelos | 2 | 4 | 8 Medio | Bucket privado con KMS y solo-TLS, roles por prefijo, eventos de datos en CloudTrail; los datos no tienen información personal de clientes | Mitigado |
| **R3** | **Deriva del modelo (IA)**: el negocio cambia y el pronóstico se degrada | 4 | 3 | **12 Alto** | Reentreno mensual; alerta si la media móvil del MASE supera 1 o la venta se aleja > 25 % (notebook §3) | Mitigado con procedimiento |
| **R4** | **Abuso del endpoint (IA)**: extraer pronósticos o saturar la API para disparar costos | 3 | 3 | 9 Medio | Llave + 429 por cliente + bloqueo por IP + autoescalado con máximo 4 tareas + presupuesto de AWS | Mitigado |
| R5 | Robo o filtración de una llave de API | 2 | 4 | 8 Medio | Secrets Manager con KMS, el servidor solo guarda hashes, rotación con `-replace`, gitleaks en el historial | Mitigado |
| R6 | El estado de Terraform contiene las llaves generadas | 3 | 4 | **12 Alto** | Excluido de Git; en un equipo real va en un backend S3 cifrado con bloqueo y acceso restringido | Aceptado (escolar) |
| R7 | Certificado autofirmado: advertencia del navegador y posible suplantación si el usuario la ignora | 3 | 3 | 9 Medio | Dominio propio + certificado gratuito de ACM (`certificado_arn`); el tablero valida el certificado exacto | Pendiente (sin dominio) |
| R8 | Costos descontrolados (NAT, ALB, ataque de "billetera") | 3 | 3 | 9 Medio | Presupuesto de AWS con alerta, máximo de tareas, `terraform destroy` al terminar cada demo | Mitigado |
| R9 | Punto único de falla: un solo NAT y una región | 2 | 3 | 6 Medio | Aceptado por costo; producción: un NAT por zona o *endpoints* de VPC | Aceptado |
| R10 | Credenciales de AWS del equipo comprometidas (en E2 un token de GitHub quedó visible en la pantalla de CloudShell) | 2 | 5 | 10 Alto | Revocar el token, MFA en la cuenta raíz y en el usuario IAM, CloudTrail para detectar uso extraño | MFA confirmado en raíz y usuario (reporte de credenciales); falta confirmar la revocación del token |
| R11 | Vulnerabilidades nuevas en dependencias o imágenes | 4 | 3 | **12 Alto** | Escaneo de ECR al subir, pip-audit antes de cada entrega, mínimos de versión probados | Mitigado con procedimiento |
| R12 | Borrado o corrupción accidental de datos | 2 | 4 | 8 Medio | Versionado en S3, `clean/` se reconstruye desde `raw/`, `force_destroy` solo en la demo | Mitigado |
| R13 | La Lambda corre fuera de la VPC | 2 | 2 | 4 Bajo | Solo habla con S3 y SQS por HTTPS con un rol mínimo; meterla a la VPC cuando acceda a una base de datos | Aceptado |
| R14 | Ley Federal de Protección de Datos Personales (LFPDPPP) si se guardan datos de clientes | 2 | 4 | 8 Medio | Hoy no se guardan nombres ni teléfonos; si se agregan: aviso de privacidad, consentimiento y derechos ARCO | Preventivo |

**Marco de referencia:** los controles siguen la lógica de **ISO/IEC 27001** (Anexo A: control de acceso,
criptografía, registro y monitoreo, gestión de vulnerabilidades) y de los **CIS AWS Foundations Benchmarks**
(CloudTrail multirregión con validación, rotación de llaves KMS, grupo de seguridad por defecto cerrado, buckets
sin acceso público). La tríada **CIA** se cubre con **confidencialidad** (KMS, TLS, llaves, red privada),
**integridad** (validación de datos, etiquetas inmutables, validación de los registros de CloudTrail, versionado)
y **disponibilidad** (2 zonas, autoescalado, límite de peticiones, DLQ).

---

## 7. Analítica (notebook `notebooks/E4_Validacion_LSTM_Markov.ipynb`)

### 7.1 Backtesting walk-forward contra el modelo ingenuo

26 orígenes semanales (abril a septiembre de 2026), ventana creciente con al menos 456 días de historia,
pronósticos de 7 días. Ningún modelo ve datos posteriores a su origen (lo comprueba la prueba
`test_el_pronosticador_nunca_ve_el_futuro`).

| Modelo | MAE | RMSE | MASE | WAPE | Semanas que gana al ingenuo |
|---|---|---|---|---|---|
| **SARIMAX (producción)** | **$1,335** | $1,602 | **0.68** | 48.5 % | **18/26** (p = 0.038) |
| LSTM | $1,379 | $1,666 | 0.71 | 51.1 % | 18/26 |
| GRU | $1,422 | $1,736 | 0.73 | 52.3 % | 16/26 |
| ARIMA(2,0,2) + constante | $1,461 | $1,804 | 0.75 | 52.5 % | 18/26 |
| Media de 4 semanas (mismo día) | $1,482 | $1,831 | 0.76 | 55.1 % | 18/26 |
| Ingenuo estacional ("el lunes pasado") | $1,678 | $2,143 | 0.86 | 62.4 % | — |

**Conclusión honesta:** el SARIMAX **sí supera** al ingenuo estacional, con 20.5 % menos error. Aun así, un día
suelto tiene ±48 % de error, porque con 3 a 5 tickets diarios hay mucho azar. Por eso el panel muestra totales
semanales con rango probable y días fuertes, no cifras exactas por día.

### 7.2 LSTM/GRU contra ARIMA (mismas métricas, mismo walk-forward)

Ventana de 28 días + calendario, capa recurrente de 24 neuronas, salida directa de 7 días, paro temprano con las
últimas 8 semanas en orden de tiempo. Las redes **le ganan al ARIMA clásico** (3 a 6 % menos MAE) pero **no al
SARIMAX**, que además es determinista, da intervalos de confianza y entrena en milisegundos. Con una sola serie de
~600 días no hay datos para aprovechar la memoria de la LSTM. **El SARIMAX se queda en producción.**

*Hallazgo de validación:* la primera versión validaba con 8 ventanas y el paro temprano elegía la época 0 (una red
casi sin entrenar). Se detectó en la curva de entrenamiento y se corrigió (8 semanas de validación, mínimo 20
épocas).

### 7.3 Cadena de Markov del inventario (cambio de joystick, demanda diaria real)

| | Suficiente | Bajo | Agotado |
|---|---|---|---|
| **hoy: Suficiente** | 0.840 | 0.147 | 0.012 |
| **hoy: Bajo** | 0.438 | 0.438 | 0.125 |
| **hoy: Agotado** | 0.741 | 0.037 | 0.222 |

Matriz estimada contando 637 transiciones reales (política "pide hasta 10 cuando quedan 3", entrega en 2 días).
A largo plazo: 75.5 % de los días Suficiente, 20.1 % Bajo y **4.4 % Agotado**, con 26 reparaciones perdidas
(≈ $7,280 a $280 cada una). Desde "Bajo" hay 12.5 % de amanecer agotado. Validación fuera de muestra: predice 4.0 % de días
agotados con el 80 % de los datos y se observó 6.2 % en el 20 % final, porque la demanda creció. **Recomendación:**
"pide hasta 14 cuando queden 4" baja los días agotados a 1.1 % y las ventas perdidas a 4, con menos pedidos al
proveedor (58 contra 78).

### 7.4 Deriva

La media móvil de 4 semanas del MASE nunca pasó de 0.86 y solo 3 semanas sueltas superaron 1. La venta creció
≈ 10 % contra el mismo periodo del año anterior y el sesgo es negativo. Regla adoptada: reentrenar cada mes, o
antes si la media móvil del MASE supera 1 o la venta se aleja más de 25 %.

---

## 8. Cómo se despliega y se verifica

```bash
bash infra/terraform/desplegar.sh          # red, KMS, secretos, CloudTrail → imágenes → cómputo → datos
LLAVE=$(aws secretsmanager get-secret-value --secret-id gamer-house/llave-mostrador --query SecretString --output text)
URL=$(terraform -chdir=infra/terraform output -raw url_tablero)
curl -k -o /dev/null -w "%{http_code}\n" ${URL}ingesta/ventas/csv -F file=@data/sample/corte_2026-10-01.csv   # 401
curl -k -H "X-API-Key: $LLAVE" -F file=@data/sample/corte_2026-10-01.csv ${URL}ingesta/ventas/csv            # 202
nc -zv -w 3 <dns-del-alb> 80                                                     # cerrado: solo 443
bash infra/aws/cifrar_rds_e2.sh                                                  # H9
terraform -chdir=infra/terraform destroy                                         # costo cero al terminar
```

En **CloudShell** el disco personal es de 1 GB: antes de `terraform init` hay que usar `export TF_DATA_DIR=/tmp/tfdata`,
y si el bucket de E2 ya existe, adoptarlo con `terraform import aws_s3_bucket.datalake gamer-house-colima-datalake`.

Pruebas locales: `python -m pytest -q` (81 pruebas). Evidencias de AWS en `docs/evidencias/e4/`.
