# E0: Propuesta de Negocio y Definición del Problema

**Startup:** Data Retail Analytics  
**Integrantes:** Garibay Hernández Ángel Eduardo | De La Cruz Ibañez Samanta Vanessa
**Giro:** Tienda de Abarrotes y Comercio Minorista Local 

---

## 1. Lean Canvas (9 Bloques)

1. **Problema:**
   * Desabasto recurrente de productos clave en fines de semana y quincenas.
   * Pérdida económica por merma de productos perecederos o baja rotación.
   * Decisiones de compra basadas en intuición empírica sin análisis histórico.
2. **Segmento de Clientes:** Tienditas de abarrotes, minisúpers familiares y microcomercios de conveniencia.
3. **Propuesta de Valor:** Plataforma web en la nube que analiza automáticamente las ventas diarias para pronosticar qué comprar y cuándo resurtir con 7 días de anticipación.
4. **Solución:** Dashboard centralizado con indicadores de rotación, detección de picos de quincena y servicio de pronóstico automatizado.
5. **Canales:** Contacto presencial directo en puntos de venta y demostración del tablero con datos históricos del propio negocio.
6. **Fuentes de Ingreso:** Suscripción mensual fija (SaaS) de $350 MXN mensuales por negocio tras un periodo de prueba inicial.
7. **Estructura de Costos:** Operación bajo arquitecturas serverless en capas gratuitas ($0 MXN inicial); almacenamiento de objetos y cómputo bajo demanda.
8. **Métricas Clave:** Porcentaje de reducción de producto agotado, incremento en el ticket promedio y porcentaje de precisión en pronóstico de ventas semanales.
9. **Ventaja Injusta:** Modelo predictivo adaptado a patrones de consumo locales (ciclos quincenales mexicanos y temporalidades climáticas) con costo de despliegue accesible.

---

## 2. Entrevista de Validación (15 minutos)

* **Negocio:** Abarrotes "La Esquina"
* **Entrevistado:** Encargado de almacén y mostrador
* **Preguntas y Respuestas:**
  1. *¿Cómo decide qué mercancía surtir cada semana?* "A ojo; reviso lo que ya casi no se ve en los anaqueles los domingos por la tarde."
  2. *¿Con qué frecuencia se queda sin productos cuando un cliente los pide?* "Seguido en fines de semana, sobre todo refrescos grandes, cerveza y botanas."
  3. *¿Lleva registro formal de las ventas del día?* "Tenemos las notas de compra del proveedor y el corte diario de caja en un cuaderno."
  4. *¿Qué impacto tiene la quincena en sus ventas?* "Del 15 al 18 y a fin de mes las ventas aumentan notablemente, pero a veces no nos alcanza el pedido para cubrir la demanda."
  5. *¿Pagaría una cuota mensual si una aplicación le dijera con exactitud cuánto producto pedir para no quedarse corto?* "Sí, si la aplicación es sencilla de revisar desde el teléfono y el costo no supera lo que perdemos en mercancía que se nos echa a perder o no vendemos."
* **Aprendizajes principales:** El cuello de botella no es la falta de clientes, sino el desajuste de inventario en los días de mayor flujo.

---

## 3. Cadena de Preguntas

* **Pregunta de Negocio:** ¿Cuántas unidades de refresco y productos de alta demanda se deben comprar al proveedor para surtir la próxima semana sin generar merma ni desabasto?
* **Pregunta Analítica:** ¿Cuál es la demanda diaria esperada por producto para los próximos 7 días considerando estacionalidad semanal y efecto de quincena?
* **Variable a Predecir:** `unidades_vendidas` diarias por categoría de producto (horizonte: 7 a 30 días).

---

## 4. Inventario de Datos

* **Fuente:** Historial de transacciones de venta diarias (simulado con `generar_ventas.py` validado con patrones de retail mexicano).
* **Volumen:** 7,686 registros diarios.
* **Periodo:** Del 01 de enero de 2025 al 30 de septiembre de 2026 (21 meses continuos).
* **Columnas:**
  * `fecha`: Fecha en formato YYYY-MM-DD.
  * `producto`: Nombre del artículo.
  * `unidades`: Cantidad vendida por transacción.
  * `precio_unitario`: Precio en MXN.
  * `total`: Monto económico total del registro.

---

## 5. Configuración de Nube y Presupuesto

* **Proveedor seleccionado:** AWS (Capa gratuita).
* **Alerta de presupuesto:** Alerta configurada para emitir notificaciones por correo a $0.01 USD de consumo proyectado.
* **Evidencia:**

![Alerta de Presupuesto](captura_alerta.png)