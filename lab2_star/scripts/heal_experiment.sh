#!/usr/bin/env bash
# Эксперимент по самовосстановлению: непрерывно проверяем /api/health и /api/notes,
# внутри контейнера db имитируем падение postgres (pg_ctl -m immediate stop).
# Docker restart policy (unless-stopped) должен поднять БД, а backend — пережить
# рестарт за счёт retry/backoff и вернуть 200 после восстановления.
# Использование (из каталога lab2_star): scripts/heal_experiment.sh [OUT_PREFIX] [DURATION] [CRASH_AT]
set -u
cd "$(dirname "$0")/.."

OUT_PREFIX="${1:-raw/heal}"
DURATION="${2:-35}"
CRASH_AT="${3:-6}"
BASE="${BASE_URL:-http://127.0.0.1:18085}"

docker inspect -f 'BEFORE db: RestartCount={{.RestartCount}} OOMKilled={{.State.OOMKilled}} ExitCode={{.State.ExitCode}} Status={{.State.Status}}' lab2_star-db-1 > "${OUT_PREFIX}_inspect_before.txt"

./scripts/heal_check.sh "$BASE" "$DURATION" 0.5 > "${OUT_PREFIX}_check.txt" 2>&1 &
HP=$!

sleep "$CRASH_AT"
{
  echo "action_time: $(date -Is)"
  echo "action: docker exec -u postgres lab2_star-db-1 pg_ctl -D /var/lib/postgresql/data -m immediate stop"
  docker exec -u postgres lab2_star-db-1 pg_ctl -D /var/lib/postgresql/data -m immediate stop 2>&1
  echo "kill_exit=$?"
} > "${OUT_PREFIX}_crash.txt"
cat "${OUT_PREFIX}_crash.txt"

sleep 2
{
  echo "--- 2s after crash: docker compose ps ---"
  docker compose -p lab2_star ps
  echo "--- 2s after crash: inspect db ---"
  docker inspect -f 'RestartCount={{.RestartCount}} Status={{.State.Status}} OOMKilled={{.State.OOMKilled}} ExitCode={{.State.ExitCode}}' lab2_star-db-1
} > "${OUT_PREFIX}_ps_after.txt"

wait "$HP"

docker inspect -f 'AFTER db: RestartCount={{.RestartCount}} OOMKilled={{.State.OOMKilled}} ExitCode={{.State.ExitCode}} Status={{.State.Status}} StartedAt={{.State.StartedAt}}' lab2_star-db-1 > "${OUT_PREFIX}_inspect_after.txt"
docker compose -p lab2_star ps > "${OUT_PREFIX}_ps_final.txt"
docker logs lab2_star-db-1 > "${OUT_PREFIX}_db_logs.txt" 2>&1 || true
docker logs lab2_star-backend-1 > "${OUT_PREFIX}_backend_logs.txt" 2>&1 || true
echo "done: files ${OUT_PREFIX}_*.txt"
