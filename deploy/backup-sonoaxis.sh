#!/usr/bin/env bash
# Automated SonoAxis SQLite online backup + private runtime state archival + retention script.
# Uses Python sqlite3.Connection.backup() so WAL-mode writes remain safe while service runs.

set -euo pipefail
umask 027

ENV_FILE="${1:-/etc/sonoaxis/sonoaxis.env}"
if [[ -f "${ENV_FILE}" ]]; then
    set -a
    # shellcheck source=/dev/null
    source "${ENV_FILE}"
    set +a
fi

if [[ "${SONOVOICE_DATABASE_BACKEND:-sqlite}" == "postgresql" ]]; then
    exec "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/backup-postgresql.sh" "${ENV_FILE}"
fi

DATA_ROOT="${SONOAXIS_DATA_ROOT:-/var/lib/sonoaxis}"
DB_PATH="${SONOVOICE_DATABASE_PATH:-${DATA_ROOT}/data/sonovoice.db}"
BACKUP_DIR="${SONOVOICE_BACKUP_DIR:-${DATA_ROOT}/backups}"
RETENTION_DAYS="${SONOVOICE_BACKUP_RETENTION_DAYS:-14}"
TIMESTAMP="$(date -u +%Y%m%d_%H%M%S)"

mkdir -p "${BACKUP_DIR}"

if [[ ! -f "${DB_PATH}" ]]; then
    echo "Database file not found at ${DB_PATH}" >&2
    exit 1
fi

DB_BACKUP="${BACKUP_DIR}/sonovoice_${TIMESTAMP}.db"
ASSETS_ARCHIVE="${BACKUP_DIR}/sonoaxis_assets_${TIMESTAMP}.tar.gz"

python3 - "${DB_PATH}" "${DB_BACKUP}" <<'PY'
import sqlite3, sys
src_path, dst_path = sys.argv[1], sys.argv[2]
src = sqlite3.connect(src_path)
dst = sqlite3.connect(dst_path)
try:
    with dst:
        src.backup(dst, pages=100)
    check = dst.execute("PRAGMA integrity_check;").fetchall()
    if not check or check[0][0] != "ok":
        raise RuntimeError(f"PRAGMA integrity_check failed: {check}")
finally:
    dst.close()
    src.close()
PY

# Archive private runtime assets (excluding transient temp/exports unless required)
tar -czf "${ASSETS_ARCHIVE}" -C "${DATA_ROOT}" \
    $(for d in config references uploads audio ocr_uploads; do [[ -d "${DATA_ROOT}/${d}" ]] && echo "${d}"; done) \
    2>/dev/null || true

# Retention cleanup strictly inside BACKUP_DIR
find "${BACKUP_DIR}" -maxdepth 1 -type f \( -name 'sonovoice_*.db' -o -name 'sonoaxis_assets_*.tar.gz' \) \
    -mtime "+${RETENTION_DAYS}" -delete

echo "Backup completed: ${DB_BACKUP}"
# Off-server sync hook (configure encrypted rsync/restic/rclone off-host backup in Phase 4):
# restic backup "${DB_BACKUP}" "${ASSETS_ARCHIVE}" /etc/sonoaxis/sonoaxis.env
