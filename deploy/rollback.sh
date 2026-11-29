#!/usr/bin/env bash
# Safe rollback script strictly scoped to SonoAxis (/var/www/sonoaxis & sonoaxis.service).

set -euo pipefail

APP_ROOT="/var/www/sonoaxis"
RELEASES_DIR="${APP_ROOT}/releases"
CURRENT_LINK="${APP_ROOT}/current"
PREVIOUS_RECORD="${APP_ROOT}/.previous_release"
SERVICE_NAME="sonoaxis.service"
HEALTH_URL="http://127.0.0.1:8001/api/health"

TARGET_RELEASE="${1:-}"
if [[ -z "${TARGET_RELEASE}" ]]; then
    if [[ ! -f "${PREVIOUS_RECORD}" ]]; then
        echo "No previous release pointer found at ${PREVIOUS_RECORD}." >&2
        exit 1
    fi
    TARGET_RELEASE="$(<"${PREVIOUS_RECORD}")"
fi

TARGET_REAL="$(readlink -f "${TARGET_RELEASE}")"
if [[ "${TARGET_REAL}" != "${RELEASES_DIR}/"* || ! -d "${TARGET_REAL}" ]]; then
    echo "Refusing rollback: target must exist inside ${RELEASES_DIR} (got: ${TARGET_RELEASE})." >&2
    exit 1
fi

if [[ ! -x "${TARGET_REAL}/.venv/bin/uvicorn" || ! -f "${TARGET_REAL}/frontend/dist/index.html" ]]; then
    echo "Target release ${TARGET_REAL} appears incomplete." >&2
    exit 1
fi

CURRENT_REAL=""
if [[ -L "${CURRENT_LINK}" ]]; then
    CURRENT_REAL="$(readlink -f "${CURRENT_LINK}")"
fi

echo "Rolling back ${CURRENT_LINK} -> ${TARGET_REAL}..."
ln -sfn "${TARGET_REAL}" "${CURRENT_LINK}"

if [[ -n "${CURRENT_REAL}" && "${CURRENT_REAL}" != "${TARGET_REAL}" && "${CURRENT_REAL}" == "${RELEASES_DIR}/"* ]]; then
    printf '%s\n' "${CURRENT_REAL}" > "${PREVIOUS_RECORD}"
fi

systemctl restart "${SERVICE_NAME}"

for _ in $(seq 1 15); do
    if curl -fsS --max-time 3 "${HEALTH_URL}" | grep -q '"status":"healthy"'; then
        echo "Rollback verified healthy at ${TARGET_REAL}."
        exit 0
    fi
    sleep 2
done

echo "Rollback service restarted, but health check timed out at ${HEALTH_URL}." >&2
exit 1
