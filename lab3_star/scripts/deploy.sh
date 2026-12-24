#!/usr/bin/env bash
# Deploy lab3_star stack with the given image tag (or explicit BACKEND/FRONTEND_IMAGE env).
# Usage:
#   deploy.sh [tag]
#   BACKEND_IMAGE=... FRONTEND_IMAGE=... deploy.sh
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

TAG="${1:-${IMAGE_TAG:-}}"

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

if [[ -n "${TAG}" ]]; then
  if [[ -n "${BACKEND_IMAGE:-}" && "${BACKEND_IMAGE}" != *":${TAG}" ]]; then
    echo "ERROR: BACKEND_IMAGE (${BACKEND_IMAGE}) does not match positional tag '${TAG}'" >&2
    exit 2
  fi
  if [[ -n "${FRONTEND_IMAGE:-}" && "${FRONTEND_IMAGE}" != *":${TAG}" ]]; then
    echo "ERROR: FRONTEND_IMAGE (${FRONTEND_IMAGE}) does not match positional tag '${TAG}'" >&2
    exit 2
  fi
  export BACKEND_IMAGE="${BACKEND_IMAGE:-${BACKEND_REPO}:${TAG}}"
  export FRONTEND_IMAGE="${FRONTEND_IMAGE:-${FRONTEND_REPO}:${TAG}}"
fi

if [[ -z "${BACKEND_IMAGE:-}" || -z "${FRONTEND_IMAGE:-}" ]]; then
  echo "ERROR: pass an image tag or set BACKEND_IMAGE and FRONTEND_IMAGE" >&2
  echo "Usage: $0 [tag]" >&2
  exit 2
fi
export BACKEND_IMAGE FRONTEND_IMAGE

echo "=== Deploying lab3_star ==="
echo "BACKEND_IMAGE=${BACKEND_IMAGE}"
echo "FRONTEND_IMAGE=${FRONTEND_IMAGE}"

if [[ "${PULL_IMAGES}" == "1" ]]; then
  compose pull backend frontend
else
  echo "Skipping docker compose pull (PULL_IMAGES=${PULL_IMAGES})"
fi

compose up -d --no-build --wait --wait-timeout "${WAIT_TIMEOUT}"

for endpoint in /api/health /api/notes; do
  if ! wait_http "${BASE_URL}${endpoint}" 30; then
    echo "ERROR: ${endpoint} is not healthy after deploy" >&2
    compose ps || true
    exit 1
  fi
done

echo "--- GET /api/health ---"
curl -fsS "${BASE_URL}/api/health"
echo
echo "--- POST /api/notes ---"
curl -fsS -X POST \
  -H 'Content-Type: application/json' \
  -d '{"text":"deploy verification note"}' \
  "${BASE_URL}/api/notes"
echo
echo "--- GET /api/notes ---"
curl -fsS "${BASE_URL}/api/notes"
echo

compose ps
echo "DEPLOY_OK backend=${BACKEND_IMAGE} frontend=${FRONTEND_IMAGE}"
