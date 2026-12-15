#!/bin/sh
# Runs once, when the Postgres volume is created (docker-entrypoint-initdb.d).
# Creates the role the app connects as: not a superuser and no BYPASSRLS, so the
# row-level security policies (FORCEd in migration 0001) really filter rows.
# Tables are created later by Alembic as $POSTGRES_USER; default privileges
# give upi_app plain data access to them, nothing else.
set -e
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
  -v app_pw="${UPI_APP_DB_PASSWORD:-upi_app_dev_password}" <<'SQL'
CREATE ROLE upi_app LOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE PASSWORD :'app_pw';
GRANT CONNECT ON DATABASE :"DBNAME" TO upi_app;
GRANT USAGE ON SCHEMA public TO upi_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO upi_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA public
  GRANT USAGE, SELECT ON SEQUENCES TO upi_app;
SQL
