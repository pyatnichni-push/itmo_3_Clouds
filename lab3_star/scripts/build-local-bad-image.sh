#!/usr/bin/env bash
# Build a local "bad release" backend image for the rollback demo.
# The temporary build context lives outside the repository and is removed on exit;
# the repository app.py is never modified.
# Usage: build-local-bad-image.sh [image_tag]   (default: lab3-star-backend:bad)
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
BAD_IMAGE="${1:-lab3-star-backend:bad}"
CTX="$(mktemp -d)"
trap 'rm -rf "${CTX}"' EXIT

cp "${PROJECT_DIR}/app.py" "${PROJECT_DIR}/requirements.txt" "${PROJECT_DIR}/Dockerfile" "${CTX}/"

python3 - "${CTX}/app.py" <<'PY'
import sys

path = sys.argv[1]
with open(path, encoding="utf-8") as f:
    src = f.read()
old = 'return jsonify({"status": "ok", "database": "ok"}), 200'
new = (
    'return jsonify({"status": "error", "database": "broken", '
    '"detail": "simulated bad release"}), 503'
)
assert old in src, "health OK return not found in app.py"
with open(path, "w", encoding="utf-8") as f:
    f.write(src.replace(old, new))
PY

docker build -f "${CTX}/Dockerfile" -t "${BAD_IMAGE}" "${CTX}"
echo "Built bad backend image: ${BAD_IMAGE}"
