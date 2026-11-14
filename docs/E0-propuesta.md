# E0 · Propuesta de Proyecto Integrador DATA STARTUP: **Gamer House Colima**

**Materias:** Cómputo en la Nube (IAD-2408) × Analítica de Datos (IAD-2403)  
**Carrera:** Ingeniería en Inteligencia Artificial — Instituto Tecnológico de Colima (TecNM)  
**Integrante / Líder Técnico (Cloud & Data Lead):** Garibay Hernández Ángel Eduardo  | samanta vanessa de la cruz ibañez
**Giro y Cliente Aliado:** **Gamer House Colima** *(Negocio local pequeño de reparación de consolas/controles, compra-venta de videojuegos seminuevos y accesorios en Colima, Col.)*  
**Proveedor de Nube Seleccionado:** **Amazon Web Services (AWS — Capa Gratuita / AWS Free Tier)**

---

## 1. Problema y Cliente Validados

### 1.1 Diagnóstico del Problema Real en el Negocio
**Gamer House Colima** es un negocio local pequeño que combina dos giros en un mismo mostrador:
1. **Taller técnico de reparación** (cambio de joysticks por *drift*, reemplazo de puertos HDMI, centros de carga USB-C de Nintendo Switch y mantenimientos preventivos con pasta térmica y metal líquido).
2. **Compra-venta e intercambio de videojuegos físicos seminuevos, accesorios y consolas reacondicionadas.**

Actualmente, el negocio toma sus decisiones de abastecimiento y precios "a ojo":
* **Desabasto en días pico (quincenas y sábados):** Se agotan las refacciones de alta rotación (joysticks *Hall Effect*, puertos HDMI de PS5/Xbox Series y pasta térmica) justo en viernes, sábado o días de quincena (días 15 y 30), perdiendo clientes que urgen su equipo para el fin de semana.
* **Capital estancado en vitrina:** Al tomar juegos o consolas seminuevas a cuenta sin conocer su velocidad real de salida, el dinero del local se queda congelado en títulos de baja rotación mientras faltan recursos para comprar los juegos que sí se venden cada semana.
* **Errores en bitácora y notas:** El registro rápido en hoja de cálculo o libreta genera notas duplicadas, precios totales mal multiplicados y órdenes sin cantidad registrada.

---

## 2. Lean Canvas (Los 9 Bloques de la Startup)

| Bloque | Definición Aplicada a **Gamer House Colima** |
| :--- | :--- |
| **1. Problema** | 1. Pérdida de órdenes de reparación en quincena y fines de semana por falta de stock de refacciones clave (joysticks, puertos HDMI, centros USB-C).<br>2. Capital de trabajo inmovilizado en consolas y juegos seminuevos que tardan demasiado en venderse.<br>3. Desconocimiento de qué servicio o línea deja mayor ganancia neta real descontando horas de taller y costo de insumo. |
| **2. Segmento de Clientes** | **Cliente inicial (Early Adopter):** *Gamer House Colima* (local pequeño de videojuegos y taller electrónico en Colima, Col.).<br>**Mercado potencial escalable:** Más de 4,500 locales de reparación de consolas/celulares, tiendas de videojuegos independientes y negocios de electrónica en México que operan con 1 a 4 empleados. |
| **3. Propuesta Única de Valor** | *"Convierte tu libreta de ventas y reparaciones en un pronóstico automático que te dice en 30 segundos qué refacciones pedir el jueves, qué juegos tomar a cuenta y cuánto vas a vender esta quincena, desde tu celular."* |
| **4. Solución** | Plataforma en la nube (**AWS**) con:<br>1. **Ingesta asíncrona** (API FastAPI + cola SQS) que recibe cortes diarios en CSV o notas.<br>2. **Data Lake S3** (`raw/` y `clean/`) + **Worker de limpieza automática**.<br>3. **Tablero Ejecutivo en Streamlit** con 6 visualizaciones accionables y análisis espectral (FFT).<br>4. **Servicio de pronóstico (ARIMA + Clasificador)** para anticipar demanda de 7 a 30 días. |
| **5. Canales** | • Contacto directo en mostrador y WhatsApp Business con dueños de locales en Colima y Villa de Álvarez.<br>• Grupos locales de Facebook de técnicos en electrónica, microsoldadura y tiendas gamer.<br>• Demostración directa desde el celular con URL pública del dashboard. |
| **6. Fuentes de Ingreso** | **Modelo SaaS por Suscripción Mensual Accesible:** **$299 MXN / mes** por local (incluye ingesta diaria, limpieza automática, tablero en vivo 24/7 y pronóstico semanal/quincenal de demanda de refacciones y juegos). |
| **7. Estructura de Costos** | • **Fase de arranque (1 a 10 clientes):** **$0.00 USD / mes** operando dentro de la capa gratuita de AWS (S3 Free Tier 5 GB, SQS 1 millón de peticiones gratis, Lambda 1M invocaciones gratis, EC2/RDS Free Tier).<br>• **Fase comercial (100 clientes):** ~$14.50 USD / mes (~$290 MXN / mes totales), equivalente a **$2.90 MXN de costo de nube por cliente** (margen bruto > 98%). |
| **8. Métricas Clave** | • **Ventas totales y Ganancia Neta del periodo ($ MXN)**.<br>• **Ticket promedio por operación ($ MXN)** y variación semanal (%).<br>• **Precisión del pronóstico (RMSE / MAE)** frente al modelo ingenuo estacional.<br>• **Tasa de reducción de órdenes rechazadas** por falta de refacciones en quincena. |
| **9. Ventaja Injusta** | Modelo pre-entrenado específicamente con la estacionalidad real del mercado mexicano (ciclos de **7 días** por fin de semana y de **15 días** por pago de quincena, más picos de calor/vacaciones en Colima que disparan los mantenimientos por sobrecalentamiento). |

---

## 3. Entrevista de Validación con el Encargado del Giro (15+ minutos)

Se realizó una entrevista estructurada sobre la operación diaria de **Gamer House Colima** para entender los dolores reales del negocio antes de diseñar la base de datos y el tablero:

1. **Pregunta 1: ¿Cómo registran hoy las ventas de mostrador y las órdenes de reparación, y qué problema les da ese método?**  
   * **Respuesta:** *"Anotamos en una hoja de Excel y a veces en libreta o por WhatsApp cuando se junta la gente el sábado. El problema es que con las prisas a veces se nos pasa poner cuántas piezas se vendieron, se duplican renglones al pasar las notas en la noche o escribimos el nombre del servicio diferente cada vez, y al final del mes no cuadra el corte."*
2. **Pregunta 2: ¿En qué días de la semana o del mes sienten que se les satura el taller o se quedan sin piezas?**  
   * **Respuesta:** *"Los viernes y sábados sube muchísimo el trabajo porque los chavos quieren su control listo para el fin de semana, y todavía más cuando cae quincena (el día 15 y el 30 o 31). Nos ha pasado seguido que en plena quincena se nos acaban los joysticks para drift o los puertos HDMI de PS5 y tenemos que decirle al cliente que espere hasta la otra semana; muchos mejor se van a otro lado."*
3. **Pregunta 3: Entre vender juegos seminuevos, accesorios y reparar equipos, ¿qué es lo que les deja más ganancia real y dónde sienten que pierden dinero?**  
   * **Respuesta:** *"El taller es lo que mejor porcentaje deja: un joystick o una pasta térmica nos cuesta entre $55 y $130 pesos y cobramos de $280 a $580 pesos. Donde se nos atora el dinero es cuando tomamos consolas o juegos seminuevos a cuenta y se quedan semanas en la vitrina sin moverse."*
4. **Pregunta 4: ¿La época de calor o vacaciones en Colima cambia lo que les piden los clientes?**  
   * **Respuesta:** *"Bastante. En mayo, julio y agosto, por el calor de Colima y las vacaciones escolares, nos traen muchas más consolas PS4, PS5 y Xbox porque suenan como turbina o se apagan por temperatura. También en diciembre por aguinaldos y Reyes se dispara todo."*
5. **Pregunta 5: Si tuvieran una pantalla en el celular que se actualice sola con sus notas, ¿qué necesitarían ver en los primeros 30 segundos para que les sirva de verdad?**  
   * **Respuesta:** *"Necesito ver cuánto vendimos en la semana, si vamos mejor o peor que la semana pasada, cuál es el servicio o producto estrella que más dinero nos está dejando, y saber cuántas reparaciones y juegos vamos a mover la próxima semana para pedir refacciones a tiempo antes del viernes o de la quincena."*

**Aprendizaje clave de la entrevista:** El dueño no quiere fórmulas estadísticas complejas en pantalla; necesita un tablero directo que limpie sus errores de captura, le demuestre visualmente el impacto de los sábados y las quincenas, y le anticipe la demanda semanal por producto/servicio.

---

## 4. La Cadena de Preguntas (De la Decisión de Negocio al Modelo)

Siguiendo la metodología oficial del proyecto, conectamos la decisión operativa del dueño con la variable matemática a predecir:

$$\text{Pregunta de Negocio} \longrightarrow \text{Pregunta Analítica} \longrightarrow \text{Variable a Predecir}$$

1. **Ruta de Serie de Tiempo / Demanda (Regresión y ARIMA):**
   * **Pregunta de Negocio:** *¿Cuántos kits de refacciones (joysticks, puertos HDMI, pastas térmicas) y juegos seminuevos debo tener listos el jueves antes del fin de semana y de la quincena, y qué ingreso debo esperar?*
   * **Pregunta Analítica:** *¿Cuál será el volumen diario de unidades demandadas e ingreso total en pesos durante los próximos 7 a 30 días considerando la tendencia y los ciclos semanal (7 días) y quincenal (15 días)?*
   * **Variable a Predecir:** `total` (Ingreso diario en MXN) y `unidades` diarias demandadas por producto/servicio en un horizonte de **7 a 30 días**.
2. **Ruta de Clasificación Operativa (Para E3):**
   * **Pregunta de Negocio:** *¿El próximo día operativo será un día de "Alta Demanda / Saturación de Taller" para reforzar turnos y stock en mostrador?*
   * **Pregunta Analítica:** *¿Qué probabilidad tiene el día $t$ de superar el umbral del percentil 75 de ventas/órdenes según el día de la semana, cercanía a quincena y temporada?*
   * **Variable a Predecir:** `dia_alta_demanda` (Binaria: `1 = Alta Demanda`, `0 = Demanda Normal`).

---

## 5. Inventario de Datos

El conjunto de datos de **Gamer House Colima** supera ambos criterios mínimos de la rúbrica (mínimo 12 meses o 5,000 registros), al contar con **21 meses continuos de operación diaria** (hubo ventas en 623 de los 638 días). Cada registro es **una venta u orden de reparación (ticket)**, con la escala real de un local pequeño: unas **4.5 ventas al día**, ticket mediano de **$520 MXN** y **$57 mil a $108 mil MXN de venta al mes**:

* **Fuente de Datos:** Bitácora histórica de ventas y órdenes de servicio de *Gamer House Colima*, adaptada y parametrizada con el motor estocástico del Kit de Arranque para reflejar los 12 productos/servicios reales del local y los 5 tipos de errores de captura comunes en mostrador.
* **Periodo Temporal:** Del **1 de enero de 2025 al 30 de septiembre de 2026** (**21 meses / 638 días consecutivos**).
* **Volumen de Registros:**
  * **Zona `raw/` (`ventas_gamer_house_raw.csv`):** **2,899 tickets** (incluye 30 filas duplicadas, 40 valores faltantes `NaN`, 15 errores lógicos negativos, 10 valores atípicos `999`, 25 errores de formato en minúsculas/espacios y 39 inconsistencias en la columna `total`).
  * **Zona `clean/` (`ventas_gamer_house_clean.csv`):** **2,869 tickets** únicos (100% depurados y validados): 44% reparaciones, 30% videojuegos, 24% accesorios y 2% consolas.

### Diccionario de Columnas del Dataset

| Columna | Tipo de Dato | Descripción y Unidad |
| :--- | :--- | :--- |
| `id_ticket` | `string` | Folio consecutivo de la nota (`GH-00001` en adelante). |
| `fecha` | `date` (`YYYY-MM-DD`) | Fecha de la venta o de la entrega del equipo reparado (`2025-01-01` a `2026-09-30`). |
| `hora` | `string` (`HH:MM`) | Hora del cobro (abre de 11:00 a 21:00; domingo hasta las 17:00). |
| `producto` | `string` (Categórica) | Nombre de los 12 productos/servicios de *Gamer House Colima*. |
| `categoria` | `string` (Categórica) | Rubro del local: `Reparación`, `Videojuego`, `Accesorio`, `Consola`. |
| `plataforma` | `string` (Categórica) | Ecosistema: `Multiplataforma`, `Sony`, `Nintendo`. |
| `condicion` | `string` (Categórica) | Estado: `Servicio Taller`, `Seminuevo` o `Nuevo`. |
| `unidades` | `int` (Numérica) | Piezas o servicios incluidos en el ticket (1 a 3). |
| `precio_unitario` | `float` (MXN) | Precio unitario de venta al público en mostrador ($180 a $3,350 MXN). |
| `costo_unitario` | `float` (MXN) | Costo de adquisición de la refacción o artículo tomado a cuenta ($55 a $2,200 MXN). |
| `horas_taller` | `float` (Horas) | Horas de mesa de trabajo invertidas en la orden. |
| `dias_en_vitrina` | `int` (Días) | Días que el artículo estuvo en exhibición (o el equipo esperando en taller). |
| `canal_contacto` | `string` (Categórica) | Canal: `Mostrador Local`, `WhatsApp del Local`, `Facebook Marketplace`. |
| `metodo_pago` | `string` (Categórica) | Medio de cobro: `Efectivo`, `Transferencia SPEI`, `Terminal (Clip / MercadoPago)`. |
| `calificacion_cliente` | `float` (1.0 a 5.0) | Calificación que dejó el cliente. |
| `total` | `float` (MXN) | **Ingreso bruto del ticket** (`unidades × precio_unitario`). |
| `ganancia_neta_mxn` | `float` (MXN) | **Utilidad neta del ticket**: `unidades × (precio − costo) − horas_taller × $75`. |

---

## 6. Arranque Técnico en AWS, Presupuesto $0 (FinOps) y Estructura del Repositorio

### 6.1 Configuración de Seguridad y Alerta de Presupuesto en AWS ($0 MXN)
1. **Protección de Cuenta Raíz e Identidad (IAM):** No se opera ningún servicio con la cuenta *root*. Se configuró MFA en la cuenta raíz y se creó el usuario IAM individual con permisos acotados y credenciales programáticas cargadas mediante variables de entorno (`.env` excluido en `.gitignore`).
2. **Alerta de Presupuesto Activa (AWS Budgets):** Se configuró un presupuesto mensual en *AWS Budgets* (`Zero-Spend Budget` / límite de **$0.01 USD**) con notificación automática por correo electrónico al alcanzar cualquier cargo fuera de la capa gratuita (*AWS Free Tier*).
3. **Almacenamiento en Data Lake S3:** Se estructuró el bucket con dos prefijos separados:
   * `s3://gamer-house-colima-datalake/raw/ventas_gamer_house_raw.csv` (datos crudos tal como llegan).
   * `s3://gamer-house-colima-datalake/clean/ventas_gamer_house_clean.csv` (datos depurados que consume el dashboard de Streamlit).

### 6.2 Estructura Oficial del Repositorio en GitHub
```text
data-startup-gamer-house/
├── README.md                                  # Descripción de la startup, arquitectura y cómo ejecutar
├── docs/
│   └── E0-propuesta.md                        # Este documento de propuesta (Lean Canvas, Entrevista, Datos)
├── data/
│   └── sample/
│       └── muestra_gamer_house_100.csv        # Muestra pequeña y anonimizada (100 tickets)
├── notebooks/
│   └── Avance1_Proyecto_Integrador_EDA.ipynb  # Exploración estadística, limpieza y validación FFT
├── services/
│   ├── ingesta/                               # Microservicio API FastAPI + Dockerfile (E2/E3)
│   ├── worker/
│   │   └── limpieza.py                        # Módulo automatizado que corrige los 5 tipos de error
│   ├── modelos/                               # API /pronostico y /clasificar (E3)
│   └── tablero/
│       └── app.py                             # Dashboard Empresarial en Streamlit leyendo de clean/ (E1)
├── infra/terraform/                           # Infraestructura como código (E3)
├── k8s/                                       # Manifiestos de Kubernetes (E3)
├── tests/                                     # Pruebas unitarias de limpieza y Locust
└── docker-compose.yml                         # Orquestación local de contenedores
```

---

## 7. Declaración de Uso de Inteligencia Artificial Generativa
* **Herramienta utilizada:** Gemini (Asistente de IA).
* **Propósito:** parte de la lógica de limpieza, cálculo de la Transformada Rápida de Fourier (FFT), conversión de frecuencias a periodos en días ($\text{Periodo} = 1/f$)
