#!/usr/bin/env bash
# PostgreSQL backup template. Run only for SonoAxis with its private environment.
set -euo pipefail
umask 077

ENV_FILE="${1:-/etc/sonoaxis/sonoaxis.env}"
if [[ -f "${ENV_FILE}" ]]; then
    set -a
    # shellcheck source=/dev/null
    source "${ENV_FILE}"
    set +a
fi

: "${SONOVOICE_DATABASE_URL:?SONOVOICE_DATABASE_URL is required}"
BACKUP_DIR="${SONOVOICE_BACKUP_DIR:-/var/lib/sonoaxis/backups}"
RETENTION_DAYS="${SONOVOICE_BACKUP_RETENTION_DAYS:-14}"
TIMESTAMP="$(date -u +%Y%m%d_%H%M%S)"
mkdir -p "${BACKUP_DIR}"
TARGET="${BACKUP_DIR}/sonoaxis_postgresql_${TIMESTAMP}.dump"

pg_dump --format=custom --no-owner --file "${TARGET}" "${SONOVOICE_DATABASE_URL}"
pg_restore --list "${TARGET}" >/dev/null
find "${BACKUP_DIR}" -maxdepth 1 -type f -name 'sonoaxis_postgresql_*.dump' -mtime "+${RETENTION_DAYS}" -delete
echo "PostgreSQL backup created and catalog-verified."
