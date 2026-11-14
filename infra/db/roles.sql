-- =============================================================================
-- Usuarios de base de datos con mínimo privilegio                          E2
-- Las contraseñas se pasan como variables de psql: NUNCA se escriben en este archivo.
--   psql "host=<endpoint-rds> dbname=gamerhouse user=<admin> sslmode=require" \
--        -v worker_pwd="$WORKER_PWD" -v lectura_pwd="$LECTURA_PWD" -f infra/db/roles.sql
-- =============================================================================

-- Worker: escribe ventas/cargas y mantiene el catálogo. No puede borrar ni cambiar el esquema.
CREATE ROLE gh_worker LOGIN PASSWORD :'worker_pwd';
GRANT CONNECT ON DATABASE gamerhouse TO gh_worker;
GRANT USAGE ON SCHEMA public TO gh_worker;
GRANT SELECT, INSERT, UPDATE ON productos, cargas, ventas TO gh_worker;

-- Lectura: para el tablero, los notebooks y el servicio de modelos (E3). Solo consulta.
CREATE ROLE gh_lectura LOGIN PASSWORD :'lectura_pwd';
GRANT CONNECT ON DATABASE gamerhouse TO gh_lectura;
GRANT USAGE ON SCHEMA public TO gh_lectura;
GRANT SELECT ON productos, cargas, ventas, venta_diaria, venta_diaria_categoria TO gh_lectura;
