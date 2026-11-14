# E2 · Cimientos en la Nube — Gamer House Colima

**Asignaturas:** Cómputo en la Nube (IAD-2408, unidad 2: temas 2.1 a 2.5) × Analítica de Datos (IAD-2403, unidad 3: temas 3.1 y 3.2)  
**Integrantes:** Garibay Hernández Ángel Eduardo (Cloud Lead) · De La Cruz Ibañez Samanta Vanessa (Data Lead)  
**Proveedor:** AWS · **Entrega:** martes 3 de noviembre de 2026

> **En una línea:** el local sube su corte de ventas por la API y, sin que nadie toque nada, en menos de 2 minutos los datos aparecen limpios en la base de datos y en el tablero.

---

## 1. Diagrama de arquitectura

```mermaid
flowchart LR
    subgraph Negocio["🎮 Gamer House Colima"]
        POS["Encargado<br/>CSV del día o app"]
        Dueno["Dueño<br/>(celular)"]
    end

    subgraph AWS["☁️ AWS · us-east-1 · VPC por defecto"]
        subgraph Publica["Subred pública · SG gh-vm-sg (8000, 8501 abiertos · 22 solo IP del equipo)"]
            subgraph VM["EC2 t3.micro · rol gamer-house-vm-role"]
                API["① API de ingesta<br/>FastAPI :8000<br/>valida entrada · /docs"]
                W["④ Worker de limpieza<br/>limpieza.py<br/>asume gamer-house-worker-role"]
                T["⑥ Tablero v2<br/>Streamlit :8501"]
            end
        end
        subgraph Privada["Sin IP pública · SG gh-rds-sg (5432 solo desde gh-vm-sg)"]
            RDS[("⑤ RDS PostgreSQL<br/>db.t4g.micro<br/>productos · cargas · ventas")]
        end
        S3raw[("② S3 raw/<br/>tal como llegó")]
        SQS[["③ SQS gamer-house-ingesta<br/>long polling 20 s"]]
        DLQ[["SQS gamer-house-ingesta-dlq<br/>mensajes fallidos (3 intentos)"]]
        S3clean[("S3 clean/<br/>ventas + reporte_limpieza.json")]
        IAM{{"IAM · roles de mínimo privilegio<br/>MFA en raíz · Budgets $0"}}
    end

    POS -- "POST /ventas/csv<br/>POST /ventas (JSON)" --> API
    API -- "PutObject raw/*" --> S3raw
    API -- "SendMessage" --> SQS
    API -. "202 Aceptado (no espera)" .-> POS
    SQS -- "ReceiveMessage" --> W
    SQS -. "falla 3 veces" .-> DLQ
    W -- "GetObject raw/*" --> S3raw
    W -- "upsert en 1 transacción" --> RDS
    W -- "PutObject clean/*" --> S3clean
    T -- "GetObject clean/*" --> S3clean
    Dueno -- "http://IP:8501" --> T
```

**Ruta de escritura (arriba):** negocio → API → `raw/` + cola → worker → RDS + `clean/`. **Ruta de lectura (abajo):** dueño → tablero → `clean/`.

| # | Pieza | Servicio AWS | Por qué está ahí |
| :---: | :--- | :--- | :--- |
| ① | API de ingesta | FastAPI en **EC2 t3.micro** | Punto único de entrada; valida antes de que algo toque la nube. En E3 pasa a contenedor. |
| ② | Zona `raw/` | **S3** | Guarda el archivo exactamente como llegó: si la limpieza tiene un error, se puede reprocesar. |
| ③ | Cola de mensajes | **SQS** estándar | Desacopla: la API responde en milisegundos aunque lleguen mil archivos; el worker procesa a su ritmo. |
| — | Cola de fallidos | **SQS DLQ** | Un archivo corrupto no bloquea a los demás ni se reintenta para siempre; queda apartado para revisarlo. |
| ④ | Worker | Python en la misma VM | Corre `limpieza.py` (con pruebas). En E3 se convierte en Lambda disparada por la cola. |
| ⑤ | Base de datos | **RDS PostgreSQL** | Histórico consultable con SQL, integridad (llaves, CHECK) y transacciones. Sin IP pública. |
| ⑥ | Tablero v2 | Streamlit en la VM | Lee `clean/` con el rol de la VM; agrega la tendencia de la regresión y la descomposición. |
| — | Identidad | **IAM** | Cada pieza solo puede hacer lo suyo (sección 5). |

**Límites de red:** la VM está en una subred pública con un *security group* que solo abre 8000 (API), 8501 (tablero) y 22 (SSH, únicamente desde la IP del equipo). La base de datos **no tiene IP pública** y su *security group* solo acepta el puerto 5432 desde el *security group* de la VM. En E4 todo se cierra a 443 con HTTPS.

---

## 2. Base de datos: PostgreSQL en Amazon RDS

### ¿SQL o NoSQL? SQL, por tres razones del negocio
1. **Los datos son tabulares y relacionados:** cada venta pertenece a un producto del catálogo y a una carga. Las llaves foráneas impiden ventas de productos que no existen.
2. **Necesitamos transacciones:** una carga (registro en `cargas` + sus ventas) se guarda **completa o nada**. Si el worker falla a la mitad, no quedan ventas huérfanas.
3. **Las preguntas del dueño son agregaciones** (venta por día, por categoría, por producto en el tiempo): SQL las resuelve con `GROUP BY` e índices. Un NoSQL como DynamoDB obligaría a diseñar una tabla por consulta.

### Esquema (`infra/db/schema.sql`)

```mermaid
erDiagram
    productos ||--o{ ventas : "se vende en"
    cargas ||--o{ ventas : "trajo"
    productos {
        text producto PK
        text categoria "CHECK 4 rubros"
        text plataforma
        text condicion
        numeric precio_unitario "CHECK > 0"
        numeric costo_unitario "CHECK >= 0"
        numeric horas_por_unidad
    }
    cargas {
        text carga_id PK "UUID de la API"
        text s3_key_raw
        text archivo
        timestamptz recibido_en
        timestamptz procesado_en
        text estado "procesada | fallida"
        int registros_raw
        int registros_clean
        jsonb reporte "errores corregidos"
    }
    ventas {
        text id_ticket PK "folio GH-00001"
        date fecha
        time hora
        text producto FK
        int unidades "CHECK 0..49"
        numeric precio_unitario
        numeric costo_unitario
        numeric horas_taller
        int dias_en_vitrina
        text canal_contacto
        text metodo_pago
        numeric calificacion_cliente "CHECK 1..5"
        numeric total "CHECK = unidades x precio"
        numeric ganancia_neta_mxn
        text carga_id FK
    }
```

* **Normalización:** categoría, plataforma y condición viven en `productos` (no se repiten 2,869 veces en `ventas`).
* **Índices:** `ventas(fecha)` para la serie de tiempo y `ventas(producto, fecha)` para la demanda por producto (E3).
* **Idempotencia:** `id_ticket` es llave primaria y el worker hace *upsert* (`ON CONFLICT DO UPDATE`): reenviar el mismo corte no duplica ventas.
* **Vistas:** `venta_diaria` y `venta_diaria_categoria` alimentan los modelos de E3.
* **Usuarios de BD con mínimo privilegio** (`infra/db/roles.sql`): `gh_worker` solo `SELECT/INSERT/UPDATE` (no puede borrar ni cambiar el esquema) y `gh_lectura` solo `SELECT`.

**Plan B** (si RDS no está disponible en la cuenta): PostgreSQL en contenedor dentro de la VM con `infra/db/docker-compose.postgres.yml`, publicado solo en `127.0.0.1`. *Ganamos* costo cero y menos red que configurar; *perdemos* respaldos automáticos, parches gestionados y durabilidad (si se borra la VM se pierde la BD).

---

## 3. Microservicio de ingesta (`services/ingesta/main.py`)

| Método y ruta | Qué hace | Respuestas |
| :--- | :--- | :--- |
| `POST /ventas/csv` | Recibe el corte en CSV (multipart) | **202** encolado · 400 no es CSV · 413 > 5 MB o > 50,000 filas · 422 mal formado · 503 S3/SQS caídos |
| `POST /ventas` | Recibe hasta 1,000 ventas en JSON (punto de venta o app) | **202** · 422 algún campo inválido · 503 |
| `GET /health` | Prueba de vida para el monitoreo | 200 |
| `GET /docs` | **Documentación OpenAPI** interactiva (Swagger) | — |

**Validación de entrada (forma, no contenido):**
* CSV: extensión, tamaño, codificación UTF-8, 10 columnas obligatorias, mismo número de columnas en cada línea, al menos un registro.
* JSON (Pydantic): folio `^[A-Z]{2}-\d+$`, fecha válida, hora `HH:MM` de 00:00 a 23:59, precio > 0, costo ≥ 0, calificación de 1 a 5, máximo 1,000 ventas por petición.
* **Decisión de diseño:** la API no rechaza unidades vacías, negativas o el 999, porque `raw/` debe guardar lo que el negocio capturó de verdad; esos errores los corrige el worker y quedan contados en el reporte. En E4 se agregan reglas de rechazo de registros imposibles (defensa contra envenenamiento de datos).

**Manejo de errores:** cada fallo de AWS se captura (`ClientError`, `BotoCoreError`) y se responde 503 con un mensaje claro; si el archivo ya quedó en `raw/` pero no se pudo encolar, la respuesta lo dice para reintentar. Todo queda en la bitácora (`journalctl -u gh-ingesta`).

```bash
curl -X POST "http://<IP-VM>:8000/ventas/csv" -F "file=@data/sample/corte_2026-10-01.csv"
# {"estado":"encolado","carga_id":"…","registros":9,"s3_ubicacion":"s3://gamer-house-colima-datalake/raw/…","mensaje":"…"}
```

---

## 4. Cola y worker: procesamiento asíncrono con reintentos

1. La API publica `{carga_id, bucket, s3_key, filename, registros}` en `gamer-house-ingesta` y responde **202** sin esperar la limpieza.
2. El worker hace *long polling* (`WaitTimeSeconds=20`): una sola llamada espera hasta 20 s por mensajes, en lugar de preguntar cada segundo (menos llamadas = menos costo).
3. Mientras procesa, el mensaje queda invisible para otros consumidores (`VisibilityTimeout=120 s`).
4. **Éxito:** limpia → guarda en RDS en una transacción → reconstruye `clean/` y el reporte desde la BD → **borra** el mensaje.
5. **Falla:** no lo borra; le pone una espera creciente (30 s, luego 60 s) para reintentar. Al **tercer** intento fallido, la *redrive policy* (`maxReceiveCount = 3`) lo mueve a **`gamer-house-ingesta-dlq`**, donde se conserva 14 días para revisarlo.
6. Si el mismo mensaje llega dos veces (SQS estándar entrega *al menos una vez*), el *upsert* por `id_ticket` evita duplicar ventas.

**Limpieza automatizada (analítica):** el código de E1 vive en `services/worker/limpieza.py` y se ejecuta dentro del worker. Sus pruebas (`tests/test_limpieza.py`, `tests/test_worker.py`) cubren los 5 errores, la combinación con el histórico, la idempotencia y los productos fuera de catálogo.

---

## 5. Identidad y acceso (mínimo privilegio)

| Identidad | Quién la usa | Puede hacer | No puede |
| :--- | :--- | :--- | :--- |
| Cuenta raíz | Nadie (MFA activo) | — | Se guarda bajo llave |
| Usuarios IAM `angel`, `samanta` | Cada integrante (consola con MFA) | Administrar el proyecto | — |
| `gamer-house-vm-role` (perfil de instancia) | API y tablero en la VM | `s3:PutObject` en `raw/*` · `sqs:SendMessage` · `s3:GetObject` en `clean/*` · asumir el rol del worker | Leer `raw/`, escribir `clean/`, borrar cualquier cosa |
| `gamer-house-worker-role` | Worker (credenciales temporales de 1 h vía STS) | `s3:GetObject` en `raw/*` · `s3:PutObject` en `clean/*` · recibir/borrar mensajes de su cola | Escribir en `raw/`, leer otras rutas, publicar mensajes, IAM |

Políticas en `infra/aws/politicas/`. **En la VM no hay llaves de acceso:** boto3 usa las credenciales temporales del perfil de instancia, que AWS rota solo. Las llaves programáticas solo existen en el `.env` de la computadora de desarrollo (excluido en `.gitignore`).

**Cómo demostrarlo en la revisión:** desde la VM, con el rol del worker, `aws s3 cp prueba.txt s3://gamer-house-colima-datalake/raw/` devuelve **AccessDenied**, mientras que escribir en `clean/` sí funciona.

---

## 6. Despliegue paso a paso

| Paso | Dónde | Qué hacer |
| :---: | :--- | :--- |
| 1 | CloudShell | `git clone … && bash infra/aws/crear_infra_e2.sh` → crea cola, DLQ, roles y perfil; imprime los valores del `.env`. |
| 2 | Consola RDS | *Create database* → PostgreSQL · plantilla **Free tier** · `db.t4g.micro` · Single-AZ · 20 GB · nombre `gamerhouse` · **Public access: No** · SG nuevo `gh-rds-sg`. |
| 3 | Consola EC2 | *Launch instance* → Amazon Linux 2023 · `t3.micro` · perfil **`gamer-house-vm-profile`** · SG `gh-vm-sg` (8000 y 8501 desde 0.0.0.0/0, 22 solo *My IP*). |
| 4 | Consola EC2 → SG | En `gh-rds-sg` agregar entrada 5432 con origen **`gh-vm-sg`** (no una IP). |
| 5 | VM (SSH) | `curl -fsSL …/infra/ec2/instalar_vm.sh \| bash` |
| 6 | VM | `psql "host=<endpoint> dbname=gamerhouse user=<admin> sslmode=require" -f infra/db/schema.sql` y después `roles.sql` con `-v worker_pwd=… -v lectura_pwd=…` |
| 7 | VM | Completar `/opt/gamer-house/.env` (valores del paso 1 + `DATABASE_URL` de `gh_worker`) → `sudo systemctl restart gh-ingesta gh-worker gh-tablero` |
| 8 | Tu computadora | Carga inicial del histórico: `curl -F "file=@data/raw/ventas_gamer_house_raw.csv" http://<IP>:8000/ventas/csv` |

---

## 7. Demostración en vivo: CSV → tablero en menos de 5 minutos

| Tiempo | Acción | Qué se ve |
| :---: | :--- | :--- |
| 0:00 | Abrir `http://<IP>:8501`; anotar ventas totales y la última carga en la barra lateral | Estado antes |
| 0:15 | `python generar_ventas.py --corte 2026-10-01` (ventas del 1 de octubre con 4 errores de captura) | `data/sample/corte_2026-10-01.csv` |
| 0:30 | Subirlo en `http://<IP>:8000/docs` → `POST /ventas/csv` → *Try it out* | **202** con `carga_id` en milisegundos |
| 0:35 | `journalctl -u gh-worker -f` en la VM | El worker recibe el mensaje, limpia (1 duplicado, 1 faltante, 1 formato, 1 total) y escribe RDS y `clean/` |
| 1:30 | Recargar el tablero (caché de 60 s) | Aparece el 1 de octubre; la barra lateral muestra la última carga con 4 errores corregidos |
| 2:00 | **Bonus:** subir un CSV corrupto y mostrar cómo termina en la DLQ tras 3 intentos | Tolerancia a fallos |

Tiempo total esperado: **≈ 1 a 2 minutos** (20 s de *long polling* + segundos de limpieza + ≤ 60 s de caché del tablero).

---

## 8. Analítica: series de tiempo y regresión

Notebook: `notebooks/E2_Series_de_Tiempo_y_Regresion.ipynb` · Código: `services/modelos/series.py` · Pruebas: `tests/test_series.py`. La descomposición, la ACF, la PACF, la ADF y la regresión están **implementadas con NumPy** (y validadas contra statsmodels/scikit-learn cuando están instalados).

### 8.1 Descomposición (aditiva, periodo 7)
$y_t = T_t + S_t + R_t$. Efecto del día de la semana respecto a un día promedio: **sábado +$1,280, viernes +$894, martes −$959**. El residuo es grande y con sesgo positivo (una consola vendida = +$3,350 ese día).

### 8.2 Estacionariedad (Dickey-Fuller aumentada)
| Serie | ADF | p-valor | Crítico 5% | Conclusión |
| :--- | :---: | :---: | :---: | :--- |
| Venta diaria | −5.743 | < 0.0001 | −2.866 | **Estacionaria** → en E3 el ARIMA usa $d = 0$ |
| Venta semanal | −10.779 | < 0.0001 | −2.895 | Estacionaria |
| Caminata aleatoria (control) | −1.471 | 0.548 | −2.866 | No estacionaria (la prueba sí distingue) |

### 8.3 ACF y PACF
* ACF significativa en **7, 14, 21 y 28 días** (0.11, 0.20, 0.15, 0.16): ciclo semanal; alrededor de 14-15 días, la quincena.
* PACF: rezago 1 pequeño (≈0.14) y luego rezagos estacionales → candidato para E3: **SARIMA(1,0,q)(P,0,Q)₇**, a confirmar con AIC.

### 8.4 Regresión por mínimos cuadrados implementada a mano
$\hat\beta = (X^\top X)^{-1}X^\top y$ con constante, tendencia $t$, día de la semana, quincena, calor/vacaciones y aguinaldo. Entrenamiento: 548 días; **prueba: últimos 90 días** (sin revolver el orden).

| Modelo | RMSE | MAE | R² |
| :--- | :---: | :---: | :---: |
| Regresión propia (entrenamiento) | $1,666 | $1,250 | 0.244 |
| **Regresión propia (prueba)** | **$1,809** | **$1,350** | **0.202** |
| scikit-learn (prueba) | $1,809 | $1,350 | 0.202 |
| Ingenuo estacional "igual que la semana pasada" (prueba) | $2,299 | $1,698 | −0.289 |

* **Coincide con scikit-learn** (diferencia máxima en coeficientes: 2.4 × 10⁻¹¹).
* **Le gana al modelo ingenuo** en 21% de RMSE en datos que no vio.
* Coeficientes para el dueño: quincena **+$1,548**, sábado **+$1,366**, viernes **+$1,289**, martes **−$589**, aguinaldo/Reyes **+$1,124**, calor **+$376** por día. La tendencia (+$24 de venta diaria por mes) es positiva pero **no significativa** al 5% ($t ≈ 1.7$).
* **Residuos:** Durbin-Watson = 2.00 (independientes; solo queda un pico en el rezago 15 por la quincena), sesgo positivo de 1.23 por las ventas grandes. R² bajo porque la venta diaria de ~4 tickets es muy ruidosa: por eso en E3 se pronostica con **banda de confianza**.

### 8.5 Tablero v2
Nueva sección *"¿Hacia dónde van mis ventas?"*: (7) venta semanal con la **línea de tendencia de la regresión** y (8) la **descomposición** (tendencia, patrón semanal y residuo), más una tabla "¿cuánto pesa cada factor?" en pesos. Los títulos se recalculan con el filtro del periodo.

---

## 9. Teoría aplicada

| Tema | Cómo aparece en Gamer House |
| :--- | :--- |
| **Monolito vs. microservicios** | Ingesta, worker y tablero son procesos separados: si el worker se cae, la API sigue recibiendo y la cola guarda los mensajes. El costo: tres servicios que monitorear y desplegar. |
| **Síncrono vs. asíncrono** | REST síncrono para responder al usuario (202 inmediato); cola asíncrona para la limpieza. Reintentos con espera creciente y DLQ para los mensajes que fallan siempre. |
| **SQL vs. NoSQL, transacciones, índices** | Sección 2: relaciones + transacción por carga + índices por fecha/producto. |
| **IAM** | Autenticación (usuarios con MFA, rol de instancia), autorización (políticas por ruta del bucket y por cola), mínimo privilegio (sección 5). |
| **Componentes de una serie** | Tendencia (media móvil), estacionalidad semanal, ciclo de quincena/temporada y ruido (residuo). |
| **Estacionariedad** | Los modelos autorregresivos suponen media y autocorrelación estables; la ADF confirma que la serie diaria lo es. |
| **Mínimos cuadrados** | Minimiza $\sum e_t^2$; supuestos: linealidad, independencia, homocedasticidad, normalidad de errores (revisados en el notebook). |
| **ACF/PACF** | ACF = correlación total con el rezago; PACF = solo la directa. Picos en múltiplos de 7 = estacionalidad semanal. |

---

## 10. Costos (FinOps)

| Recurso | Plan gratuito | Cuidado |
| :--- | :--- | :--- |
| EC2 t3.micro | 750 h/mes (cuentas antiguas) o con créditos (cuentas nuevas) | Solo **una** instancia encendida |
| RDS db.t4g.micro Single-AZ, 20 GB | Elegible en el plan gratuito | **No** activar Multi-AZ (duplica horas); apagarla cuando no se use |
| S3 | 5 GB | < 3 MB de datos |
| SQS | 1 millón de solicitudes/mes | El *long polling* reduce llamadas vacías |

Alerta de AWS Budgets activa desde E0. **Al terminar cada sesión de trabajo: detener la VM y la base de datos** (`aws ec2 stop-instances`, `aws rds stop-db-instance`).

---

## 11. Evidencias para la entrega (`docs/evidencias/e2/`)

| Evidencia | Responsable |
| :--- | :--- |
| Salida de `crear_infra_e2.sh`; colas en la consola de SQS con la *redrive policy* | Ángel |
| Roles `gamer-house-vm-role` y `gamer-house-worker-role` con sus políticas; MFA activo en la cuenta raíz | Ángel |
| Prueba de mínimo privilegio: `AccessDenied` al escribir en `raw/` con el rol del worker | Ángel |
| RDS sin acceso público y SG 5432 solo desde la VM; `\d ventas` en psql | Ángel |
| `/docs` (OpenAPI) de la API corriendo en la VM y una respuesta 202 | Ángel |
| Bitácora del worker procesando el corte (`journalctl -u gh-worker`) | Samanta |
| `pytest tests` en verde | Samanta |
| Notebook E2 ejecutado (descomposición, ADF, ACF/PACF, regresión, residuos) | Samanta |
| Tablero v2 mostrando el 1 de octubre después de la carga y la sección de tendencia | Samanta |
| Video corto (plan B) del flujo CSV → tablero | Ambos |

**Defensa individual:** Ángel debe poder explicar la regresión y la ADF; Samanta, la cola, la DLQ y los roles de IAM.

---

**Uso de IA generativa:** se usaron Gemini y Claude como apoyo para el código de la API, el worker, las políticas de IAM, la implementación de la ADF/PACF/regresión y la redacción. El equipo revisó, probó y puede explicar cada pieza.
