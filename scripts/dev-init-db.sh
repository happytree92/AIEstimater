#!/usr/bin/env bash
# Development only: create the two databases and their owners on first start of the
# local postgres container (docker-entrypoint-initdb.d). Production roles follow
# DEVELOPER_PLAN §8.1 and are created in M3.
set -euo pipefail

: "${ESTIMATOR_DB_PASSWORD:?ESTIMATOR_DB_PASSWORD must be set}"
: "${OPENWEBUI_DB_PASSWORD:?OPENWEBUI_DB_PASSWORD must be set}"

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname postgres \
  -v estimator_pw="$ESTIMATOR_DB_PASSWORD" -v openwebui_pw="$OPENWEBUI_DB_PASSWORD" <<'SQL'
CREATE ROLE estimator LOGIN PASSWORD :'estimator_pw';
CREATE DATABASE estimator OWNER estimator;
CREATE ROLE openwebui LOGIN PASSWORD :'openwebui_pw';
CREATE DATABASE openwebui OWNER openwebui;
REVOKE ALL ON DATABASE estimator FROM PUBLIC;
REVOKE ALL ON DATABASE openwebui FROM PUBLIC;
SQL
