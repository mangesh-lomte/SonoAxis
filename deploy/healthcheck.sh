#!/usr/bin/env bash
# Read-only SonoAxis runtime health, readiness, disk space, and backup freshness check.
# Zero external paid SaaS telemetry; logs status codes without PHI or secrets.

set -euo pipefail

HEALTH_URL="${SONOAXIS_HEALTH_URL:-http://127.0.0.1:8001/api/health}"
DATA_ROOT="${SONOAXIS_DATA_ROOT:-/var/lib/sonoaxis}"
BACKUP_DIR="${DATA_ROOT}/backups"
MAX_DISK_PCT="${SONOAXIS_MAX_DISK_PCT:-85}"
MAX_BACKUP_AGE_HOURS="${SONOAXIS_MAX_BACKUP_AGE_HOURS:-26}"

PAYLOAD="$(curl -fsS --max-time 5 "${HEALTH_URL}")"
DATABASE_BACKEND="$(python3 -c 'import json,sys; print(json.loads(sys.argv[1]).get("database_backend", "unknown"))' "${PAYLOAD}")"

python3 - "${PAYLOAD}" <<'PY'
import json, sys

data = json.loads(sys.argv[1])
if data.get("status") != "healthy" or not data.get("database_reachable"):
    print(f"UNHEALTHY status={data.get('status')} db={data.get('database_reachable')}", file=sys.stderr)
    sys.exit(2)

print(
    "READINESS "
    f"status={data.get('status')} "
    f"db={data.get('database_reachable')} "
    f"backend={data.get('database_backend')} "
    f"whisper={data.get('whisper_ready')} "
    f"tesseract={data.get('tesseract_ready')} "
    f"pdf={data.get('pdf_ready')}"
)
PY

if [[ -d "${DATA_ROOT}" ]]; then
    USED_PCT="$(df -P "${DATA_ROOT}" | awk 'NR==2 {gsub("%", "", $5); print $5}')"
    if [[ -n "${USED_PCT}" && "${USED_PCT}" -ge "${MAX_DISK_PCT}" ]]; then
        echo "DISK_WARNING partition usage ${USED_PCT}% >= ${MAX_DISK_PCT}% on ${DATA_ROOT}" >&2
        exit 3
    fi
    echo "DISK_OK usage=${USED_PCT}% on ${DATA_ROOT}"
fi

if [[ -d "${BACKUP_DIR}" ]]; then
    if [[ "${DATABASE_BACKEND}" == "postgresql" ]]; then
        BACKUP_PATTERN='sonoaxis_postgresql_*.dump'
        BACKUP_LABEL='PostgreSQL'
    else
        BACKUP_PATTERN='sonovoice_*.db*'
        BACKUP_LABEL='SQLite'
    fi
    LATEST_BACKUP="$(find "${BACKUP_DIR}" -maxdepth 1 -type f -name "${BACKUP_PATTERN}" | sort -r | head -n 1 || true)"
    if [[ -z "${LATEST_BACKUP}" ]]; then
        echo "BACKUP_WARNING no verified ${BACKUP_LABEL} backup found in ${BACKUP_DIR}" >&2
        exit 4
    fi
    AGE_HOURS="$(python3 -c 'import os,sys,time; print(int((time.time()-os.path.getmtime(sys.argv[1]))/3600))' "${LATEST_BACKUP}")"
    if [[ "${AGE_HOURS}" -gt "${MAX_BACKUP_AGE_HOURS}" ]]; then
        echo "BACKUP_WARNING latest backup age ${AGE_HOURS}h exceeds ${MAX_BACKUP_AGE_HOURS}h" >&2
        exit 5
    fi
    echo "BACKUP_OK latest=$(basename "${LATEST_BACKUP}") age_hours=${AGE_HOURS}h"
fi
