#!/usr/bin/env bash
# Roll back lab3_star to a known-good image tag.
# Usage:
#   rollback.sh <target_tag> [bad_tag]
# If bad_tag is given, the bad version is deployed first (for the demo),
# its broken health is shown, and then the stack is rolled back to target_tag.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
PROJECT_NAME="${COMPOSE_PROJECT_NAME:-lab3_star}"
IMAGE_PREFIX="${IMAGE_PREFIX:-ghcr.io/pyatnichni-push}"
BACKEND_REPO="${BACKEND_REPO:-${IMAGE_PREFIX}/itmo-clouds-backend}"
FRONTEND_REPO="${FRONTEND_REPO:-${IMAGE_PREFIX}/itmo-clouds-frontend}"
PORT="${FRONTEND_PORT:-18086}"
BASE_URL="http://localhost:${PORT}"
if [[ "${SKIP_PULL:-0}" == "1" ]]; then
  PULL_IMAGES="${PULL_IMAGES:-0}"
else
  PULL_IMAGES="${PULL_IMAGES:-1}"
fi
WAIT_TIMEOUT="${WAIT_TIMEOUT:-180}"
BAD_WAIT_TIMEOUT="${BAD_WAIT_TIMEOUT:-45}"

TARGET_TAG="${1:-${TARGET_TAG:-}}"
BAD_TAG="${2:-${BAD_TAG:-}}"

if [[ -z "${TARGET_TAG}" ]]; then
  echo "ERROR: target tag is required" >&2
  echo "Usage: $0 <target_tag> [bad_tag]" >&2
  exit 2
fi

compose() {
  docker compose -p "${PROJECT_NAME}" -f "${PROJECT_DIR}/docker-compose.yml" "$@"
}

wait_http() {
  local url="$1"
  local attempts="${2:-30}"
  local i
  for ((i = 1; i <= attempts; i++)); do
    if curl -fsS --max-time 5 "${url}" >/dev/null 2>&1; then
      return 0
    fi
    sleep 2
  done
  return 1
}

http_code() {
  local code
  code="$(curl -sS -o /dev/null -w '%{http_code}' --max-time 5 "$1" 2>/dev/null || true)"
  echo "${code:-000}"
}

if [[ -n "${BAD_TAG}" ]]; then
  echo "=== Step 1/2: deploying BAD version ${BAD_TAG} ==="
  export BACKEND_IMAGE="${BACKEND_REPO}:${BAD_TAG}"
  export FRONTEND_IMAGE="${FRONTEND_REPO}:${BAD_TAG}"

  if [[ "${PULL_IMAGES}" == "1" ]]; then
    if ! compose pull backend frontend; then
      echo "ERROR: failed to pull bad version images (${BACKEND_IMAGE}, ${FRONTEND_IMAGE})." >&2
      echo "Check that tag '${BAD_TAG}' exists in the registry and login is valid; aborting before rollback." >&2
      exit 1
    fi
  fi

  MISSING_IMAGE=0
  for img in "${BACKEND_IMAGE}" "${FRONTEND_IMAGE}"; do
    if ! docker image inspect "${img}" >/dev/null 2>&1; then
      echo "ERROR: bad version image is not available locally: ${img}" >&2
      MISSING_IMAGE=1
    fi
  done
  if [[ "${MISSING_IMAGE}" == "1" ]]; then
    echo "ERROR: cannot deploy bad version (image missing); aborting before rollback." >&2
    exit 1
  fi

  set +e
  compose up -d --no-build --wait --wait-timeout "${BAD_WAIT_TIMEOUT}"
  BAD_UP_RC=$?
  set -e

  BAD_BACKEND_RUNNING="$(compose ps --status running -q backend || true)"
  BAD_CODE="$(http_code "${BASE_URL}/api/health")"
  echo "BEFORE_ROLLBACK compose_up_rc=${BAD_UP_RC} health_http_code=${BAD_CODE} backend_running=${BAD_BACKEND_RUNNING:+yes}"
  compose ps || true

  if [[ -z "${BAD_BACKEND_RUNNING}" ]]; then
    echo "ERROR: bad version backend container is not running (image or startup failure); aborting before rollback." >&2
    compose logs --tail=20 backend || true
    exit 1
  fi

  if [[ "${BAD_CODE}" != "200" ]]; then
    echo "CONFIRMED: bad version is deployed but unhealthy (health_http_code=${BAD_CODE}, compose_up_rc=${BAD_UP_RC})"
  elif [[ "${BAD_UP_RC}" != "0" ]]; then
    echo "WARN: bad version health is 200 but compose up --wait rc=${BAD_UP_RC}; rolling back anyway"
  else
    echo "WARN: bad version unexpectedly healthy; rolling back anyway"
  fi
fi

echo "=== Step 2/2: rolling back to target ${TARGET_TAG} ==="
export BACKEND_IMAGE="${BACKEND_REPO}:${TARGET_TAG}"
export FRONTEND_IMAGE="${FRONTEND_REPO}:${TARGET_TAG}"

START_TS="$(date +%s.%N)"

if [[ "${PULL_IMAGES}" == "1" ]]; then
  compose pull backend frontend
else
  echo "Skipping docker compose pull (PULL_IMAGES=${PULL_IMAGES})"
fi

compose up -d --no-build --wait --wait-timeout "${WAIT_TIMEOUT}"

for endpoint in /api/health /api/notes; do
  if ! wait_http "${BASE_URL}${endpoint}" 30; then
    echo "ERROR: ${endpoint} is still unhealthy after rollback" >&2
    compose ps || true
    exit 1
  fi
done

curl -fsS -X POST \
  -H 'Content-Type: application/json' \
  -d '{"text":"rollback verification note"}' \
  "${BASE_URL}/api/notes" >/dev/null
if ! wait_http "${BASE_URL}/api/notes" 15; then
  echo "ERROR: GET /api/notes failed after rollback POST" >&2
  exit 1
fi

END_TS="$(date +%s.%N)"
ROLLBACK_TIME="$(awk -v s="${START_TS}" -v e="${END_TS}" 'BEGIN { printf "%.2f", e - s }')"

echo "--- POST-ROLLBACK GET /api/health ---"
curl -fsS "${BASE_URL}/api/health"
echo
echo "--- POST-ROLLBACK GET /api/notes ---"
curl -fsS "${BASE_URL}/api/notes"
echo
compose ps
echo "ROLLBACK_OK target_tag=${TARGET_TAG} bad_tag=${BAD_TAG:-none}"
echo "ROLLBACK_TIME=${ROLLBACK_TIME}s"
