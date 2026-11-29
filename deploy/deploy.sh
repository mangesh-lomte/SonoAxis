#!/usr/bin/env bash
# Safe, atomic deployment script strictly scoped to SonoAxis resources.
# Do NOT execute against unprovisioned hosts without completing deploy/README.md preflight setup.

set -euo pipefail
umask 027

APP_ROOT="/var/www/sonoaxis"
RELEASES_DIR="${APP_ROOT}/releases"
CURRENT_LINK="${APP_ROOT}/current"
PREVIOUS_RECORD="${APP_ROOT}/.previous_release"
DATA_ROOT="/var/lib/sonoaxis"
BACKUP_DIR="${DATA_ROOT}/backups"
ENV_FILE="/etc/sonoaxis/sonoaxis.env"
SERVICE_NAME="sonoaxis.service"
HEALTH_URL="http://127.0.0.1:8001/api/health"
KEEP_RELEASES=5

SOURCE_DIR="${1:-}"
if [[ -z "${SOURCE_DIR}" || ! -d "${SOURCE_DIR}/backend" || ! -d "${SOURCE_DIR}/frontend" ]]; then
    echo "Usage: $0 <path-to-staged-sonoaxis-source>" >&2
    exit 1
fi

for cmd in python3 npm systemctl curl; do
    if ! command -v "${cmd}" >/dev/null 2>&1; then
        echo "Missing required command: ${cmd}" >&2
        exit 1
    fi
done

if [[ ! -f "${ENV_FILE}" ]]; then
    echo "Missing configuration file: ${ENV_FILE}" >&2
    exit 1
fi

RELEASE_ID="$(date -u +%Y%m%d_%H%M%S)"
RELEASE_DIR="${RELEASES_DIR}/${RELEASE_ID}"
mkdir -p "${RELEASES_DIR}" "${BACKUP_DIR}"

echo "[1/7] Checking previous SonoAxis release..."
PREV_TARGET=""
if [[ -L "${CURRENT_LINK}" ]]; then
    PREV_TARGET="$(readlink -f "${CURRENT_LINK}")"
    if [[ -n "${PREV_TARGET}" && -d "${PREV_TARGET}" ]]; then
        printf '%s\n' "${PREV_TARGET}" > "${PREVIOUS_RECORD}"
    fi
fi

echo "[2/7] Creating pre-deploy SQLite online backup..."
set -a
# shellcheck source=/dev/null
source "${ENV_FILE}"
set +a
DB_PATH="${SONOVOICE_DATABASE_PATH:-${DATA_ROOT}/data/sonovoice.db}"
if [[ -f "${DB_PATH}" ]]; then
    PRE_BACKUP="${BACKUP_DIR}/sonovoice_predeploy_${RELEASE_ID}.db"
    python3 - "${DB_PATH}" "${PRE_BACKUP}" <<'PY'
import sqlite3, sys
src_path, dst_path = sys.argv[1], sys.argv[2]
src = sqlite3.connect(src_path)
dst = sqlite3.connect(dst_path)
try:
    with dst:
        src.backup(dst, pages=100)
    res = dst.execute("PRAGMA integrity_check;").fetchall()
    assert res and res[0][0] == "ok", f"Backup integrity failed: {res}"
finally:
    dst.close()
    src.close()
PY
    echo "Backup verified at ${PRE_BACKUP}"
fi

echo "[3/7] Staging release ${RELEASE_ID}..."
cp -a "${SOURCE_DIR}/." "${RELEASE_DIR}/"
rm -rf "${RELEASE_DIR}/.git" "${RELEASE_DIR}/data" "${RELEASE_DIR}/models" "${RELEASE_DIR}/references" "${RELEASE_DIR}/uploads"

echo "[4/7] Building isolated Python environment and frontend production bundle..."
python3 -m venv "${RELEASE_DIR}/.venv"
"${RELEASE_DIR}/.venv/bin/pip" install --no-cache-dir --upgrade pip
"${RELEASE_DIR}/.venv/bin/pip" install --no-cache-dir -r "${RELEASE_DIR}/requirements.txt"

pushd "${RELEASE_DIR}/frontend" >/dev/null
npm ci --no-audit --no-fund
npm run build
popd >/dev/null

if [[ ! -f "${RELEASE_DIR}/frontend/dist/index.html" ]]; then
    echo "Build verification failed: frontend/dist/index.html missing." >&2
    rm -rf "${RELEASE_DIR}"
    exit 1
fi

# Verify FastAPI app imports cleanly under target config before cutting traffic
PYTHONPATH="${RELEASE_DIR}" "${RELEASE_DIR}/.venv/bin/python" -c "from backend.app.main import app; assert app.title"

chown -R sonoaxis:sonoaxis "${RELEASE_DIR}"

echo "[5/7] Activating release ${RELEASE_ID}..."
ln -sfn "${RELEASE_DIR}" "${CURRENT_LINK}"

echo "[6/7] Restarting ${SERVICE_NAME}..."
if ! systemctl restart "${SERVICE_NAME}"; then
    echo "Service restart failed; initiating automatic rollback..." >&2
    "$(dirname "$0")/rollback.sh"
    exit 1
fi

echo "[7/7] Verifying SonoAxis health endpoint..."
HEALTH_OK=0
for _ in $(seq 1 15); do
    if curl -fsS --max-time 3 "${HEALTH_URL}" | grep -q '"status":"healthy"'; then
        HEALTH_OK=1
        break
    fi
    sleep 2
done

if [[ "${HEALTH_OK}" -ne 1 ]]; then
    echo "Health check failed after restart; rolling back to previous release..." >&2
    "$(dirname "$0")/rollback.sh"
    exit 1
fi

# Retain last N SonoAxis releases strictly inside /var/www/sonoaxis/releases
mapfile -t OLD_RELEASES < <(ls -1dt "${RELEASES_DIR}"/* 2>/dev/null | tail -n +"$((KEEP_RELEASES + 1))")
for old_dir in "${OLD_RELEASES[@]:-}"; do
    [[ -n "${old_dir}" && "${old_dir}" == "${RELEASES_DIR}/"* ]] || continue
    [[ "${old_dir}" == "${PREV_TARGET}" ]] && continue
    rm -rf "${old_dir}"
done

echo "SonoAxis release ${RELEASE_ID} deployed and healthy."
