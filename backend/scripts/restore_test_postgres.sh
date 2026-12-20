#!/usr/bin/env bash
# Restore-test a FindIt PostgreSQL backup into a temporary database and verify row counts.
# Usage:
#   FINDIT_ADMIN_DB_URL="postgresql://postgres:..." ./backend/scripts/restore_test_postgres.sh backups/findit_XXXX.dump
set -euo pipefail

DUMP_FILE="${1:-}"
ADMIN_URL="${FINDIT_ADMIN_DB_URL:-}"
if [[ -z "${DUMP_FILE}" || ! -f "${DUMP_FILE}" ]]; then
  echo "ERROR: Valid backup dump file path is required." >&2
  exit 2
fi
if [[ -z "${ADMIN_URL}" ]]; then
  echo "ERROR: FINDIT_ADMIN_DB_URL (pointing to maintenance DB, e.g. /postgres) is required." >&2
  exit 2
fi

if [[ -f "${DUMP_FILE}.sha256" ]]; then
  echo "Verifying SHA-256 checksum..."
  sha256sum -c "${DUMP_FILE}.sha256"
fi

TMP_DB="findit_restore_test_$(date -u +%s)"
cleanup() {
  echo "Dropping temporary database ${TMP_DB}..."
  psql "${ADMIN_URL}" -v ON_ERROR_STOP=1 -c "DROP DATABASE IF EXISTS ${TMP_DB};" >/dev/null || true
}
trap cleanup EXIT

echo "Creating temporary database ${TMP_DB}..."
psql "${ADMIN_URL}" -v ON_ERROR_STOP=1 -c "CREATE DATABASE ${TMP_DB};"
TARGET_URL="${ADMIN_URL%/*}/${TMP_DB}"

echo "Enabling PostGIS and pgvector extensions..."
psql "${TARGET_URL}" -v ON_ERROR_STOP=1 -c "CREATE EXTENSION IF NOT EXISTS postgis; CREATE EXTENSION IF NOT EXISTS vector;"

echo "Restoring ${DUMP_FILE}..."
pg_restore --no-owner --no-acl --dbname="${TARGET_URL}" "${DUMP_FILE}"

echo "Checking core table counts..."
psql "${TARGET_URL}" -v ON_ERROR_STOP=1 -c "
SELECT 'users' AS tbl, COUNT(*) FROM users
UNION ALL SELECT 'lost_reports', COUNT(*) FROM lost_reports
UNION ALL SELECT 'found_reports', COUNT(*) FROM found_reports
UNION ALL SELECT 'audit_logs', COUNT(*) FROM audit_logs;"

echo "Restore verification SUCCEEDED."
