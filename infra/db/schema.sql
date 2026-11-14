-- =============================================================================
-- Gamer House Colima · Esquema PostgreSQL (Amazon RDS)                      E2
-- Ejecutar una vez como usuario administrador:
--   psql "host=<endpoint-rds> port=5432 dbname=gamerhouse user=<admin> sslmode=require" -f infra/db/schema.sql
-- =============================================================================

-- Catálogo de los 12 productos/servicios del local (lo mantiene el worker desde limpieza.CATALOGO)
CREATE TABLE IF NOT EXISTS productos (
    producto          TEXT PRIMARY KEY,
    categoria         TEXT          NOT NULL CHECK (categoria IN ('Reparación', 'Videojuego', 'Accesorio', 'Consola')),
    plataforma        TEXT          NOT NULL,
    condicion         TEXT          NOT NULL CHECK (condicion IN ('Servicio Taller', 'Seminuevo', 'Nuevo')),
    precio_unitario   NUMERIC(10,2) NOT NULL CHECK (precio_unitario > 0),
    costo_unitario    NUMERIC(10,2) NOT NULL CHECK (costo_unitario >= 0),
    horas_por_unidad  NUMERIC(4,2)  NOT NULL CHECK (horas_por_unidad >= 0)
);

-- Bitácora de cada archivo que entra por la API (auditoría de la tubería)
CREATE TABLE IF NOT EXISTS cargas (
    carga_id         TEXT PRIMARY KEY,                -- UUID que genera la API
    s3_key_raw       TEXT        NOT NULL,             -- s3://<bucket>/raw/... tal como llegó
    archivo          TEXT,
    recibido_en      TIMESTAMPTZ NOT NULL DEFAULT now(),
    procesado_en     TIMESTAMPTZ,
    estado           TEXT        NOT NULL CHECK (estado IN ('procesada', 'fallida')),
    registros_raw    INTEGER     CHECK (registros_raw >= 0),
    registros_clean  INTEGER     CHECK (registros_clean >= 0),
    reporte          JSONB                              -- conteo de cada tipo de error corregido
);

-- Una fila por venta u orden de reparación ya limpia
CREATE TABLE IF NOT EXISTS ventas (
    id_ticket             TEXT PRIMARY KEY,                               -- folio GH-00001: evita duplicados
    fecha                 DATE          NOT NULL,
    hora                  TIME          NOT NULL,
    producto              TEXT          NOT NULL REFERENCES productos (producto),
    unidades              INTEGER       NOT NULL CHECK (unidades >= 0 AND unidades < 50),
    precio_unitario       NUMERIC(10,2) NOT NULL CHECK (precio_unitario > 0),
    costo_unitario        NUMERIC(10,2) NOT NULL CHECK (costo_unitario >= 0),
    horas_taller          NUMERIC(5,2)  NOT NULL CHECK (horas_taller >= 0),
    dias_en_vitrina       INTEGER       CHECK (dias_en_vitrina >= 0),
    canal_contacto        TEXT,
    metodo_pago           TEXT,
    calificacion_cliente  NUMERIC(2,1)  CHECK (calificacion_cliente BETWEEN 1 AND 5),
    total                 NUMERIC(12,2) NOT NULL,
    ganancia_neta_mxn     NUMERIC(12,2) NOT NULL,
    carga_id              TEXT REFERENCES cargas (carga_id),
    CHECK (total = unidades * precio_unitario)                             -- coherencia lógica en la propia BD
);

-- Índices para las consultas del tablero y de los modelos (por fecha y por producto en el tiempo)
CREATE INDEX IF NOT EXISTS ventas_fecha_idx          ON ventas (fecha);
CREATE INDEX IF NOT EXISTS ventas_producto_fecha_idx ON ventas (producto, fecha);
CREATE INDEX IF NOT EXISTS ventas_carga_idx          ON ventas (carga_id);

-- Vista para la serie de tiempo de E2/E3: venta diaria (los días sin venta se rellenan en Python)
CREATE OR REPLACE VIEW venta_diaria AS
SELECT fecha,
       COUNT(*)                 AS tickets,
       SUM(unidades)            AS unidades,
       SUM(total)               AS total,
       SUM(ganancia_neta_mxn)   AS ganancia_neta_mxn
FROM ventas
GROUP BY fecha;

-- Vista por categoría y día (para el clasificador de días de alta demanda en E3)
CREATE OR REPLACE VIEW venta_diaria_categoria AS
SELECT v.fecha, p.categoria, COUNT(*) AS tickets, SUM(v.total) AS total
FROM ventas v JOIN productos p USING (producto)
GROUP BY v.fecha, p.categoria;
