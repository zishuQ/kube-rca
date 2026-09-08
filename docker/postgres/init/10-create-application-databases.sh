#!/usr/bin/env bash
set -Eeuo pipefail

# This script runs once for a new PostgreSQL volume. The application roles own
# only their database and schema; the bootstrap superuser remains internal to
# the database container.
psql --set ON_ERROR_STOP=1 \
  --username "$POSTGRES_USER" \
  --dbname "$POSTGRES_DB" \
  --set cloud_diag_password="$CLOUD_DIAG_DB_PASSWORD" \
  --set lightrag_password="$LIGHTRAG_DB_PASSWORD" <<'SQL'
CREATE ROLE cloud_diag_app
  LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION
  PASSWORD :'cloud_diag_password';
CREATE ROLE lightrag_app
  LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION
  PASSWORD :'lightrag_password';

CREATE DATABASE cloud_diag OWNER cloud_diag_app;
CREATE DATABASE lightrag OWNER lightrag_app;

REVOKE ALL ON DATABASE cloud_diag FROM PUBLIC;
REVOKE ALL ON DATABASE lightrag FROM PUBLIC;
SQL

psql --set ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname cloud_diag <<'SQL'
CREATE EXTENSION IF NOT EXISTS pg_search;
ALTER SCHEMA public OWNER TO cloud_diag_app;
REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT USAGE, CREATE ON SCHEMA public TO cloud_diag_app;
CREATE SCHEMA IF NOT EXISTS agentic AUTHORIZATION cloud_diag_app;
GRANT USAGE, CREATE ON SCHEMA agentic TO cloud_diag_app;
SQL

psql --set ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname lightrag <<'SQL'
CREATE EXTENSION IF NOT EXISTS vector;
ALTER SCHEMA public OWNER TO lightrag_app;
REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT USAGE, CREATE ON SCHEMA public TO lightrag_app;
SQL
