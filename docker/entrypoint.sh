#!/bin/sh
# Migrate, optionally load the demo data, then start the server (CMD).
#
# MIGRATION_DATABASE_URL: the schema owner (runs Alembic). Defaults to DATABASE_URL.
# DATABASE_URL:           what the app connects as. In docker compose this is
#                         upi_app, a role that is NOT a superuser, so the FORCEd
#                         row-level security really applies (ADR-018).
set -e
cd /app
: "${DATABASE_URL:?set DATABASE_URL}"
echo "upi: running migrations"
DATABASE_URL="${MIGRATION_DATABASE_URL:-$DATABASE_URL}" alembic upgrade head
if [ "${UPI_SEED_DEMO:-0}" = "1" ]; then
  echo "upi: loading demo data (SIMULATED) if missing"
  python scripts/seed_demo.py
fi
exec "$@"
