#!/bin/sh
# Runs once on first PostgreSQL init (superuser). Creates the separate
# migration (table owner) and runtime (RLS-bound) roles. Passwords come
# from environment; change them outside local dev.
set -e
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<SQL
CREATE ROLE codelab_migrator LOGIN PASSWORD '${MIGRATOR_PASSWORD:-migrator-dev-password}'
  NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE;
CREATE ROLE codelab_app LOGIN PASSWORD '${APP_DB_PASSWORD:-app-dev-password}'
  NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE;
ALTER DATABASE ${POSTGRES_DB:-codelab} OWNER TO codelab_migrator;
GRANT CONNECT ON DATABASE ${POSTGRES_DB:-codelab} TO codelab_app;
SQL
