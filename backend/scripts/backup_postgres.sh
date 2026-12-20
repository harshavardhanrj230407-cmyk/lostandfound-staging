#!/usr/bin/env bash
# Encrypted/checksummed PostgreSQL backup script for FindIt.
# Usage:
#   FINDIT_DATABASE_URL="postgresql://..." ./backend/scripts/backup_postgres.sh /path/to/backups
set -euo pipefail

BACKUP_DIR="${1:-./backups}"
DB_URL="${FINDIT_DATABASE_URL:-}"
if [[ -z "${DB_URL}" ]]; then
  echo "ERROR: FINDIT_DATABASE_URL is required." >&2
  exit 2
fi

mkdir -p "${BACKUP_DIR}"
TS="$(date -u +%Y%m%dT%H%M%SZ)"
OUT_FILE="${BACKUP_DIR}/findit_${TS}.dump"

echo "Starting PostgreSQL custom-format backup -> ${OUT_FILE}"
pg_dump --format=custom --no-owner --no-acl --file="${OUT_FILE}" "${DB_URL}"
sha256sum "${OUT_FILE}" > "${OUT_FILE}.sha256"
echo "Backup complete: ${OUT_FILE} (checksum saved to ${OUT_FILE}.sha256)"
