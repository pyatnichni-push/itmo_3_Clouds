#!/usr/bin/env bash
# Цикл проверки доступности /api/health и /api/notes.
# Использование: scripts/heal_check.sh [BASE_URL] [DURATION_SEC] [INTERVAL_SEC]
# Пример:         scripts/heal_check.sh http://127.0.0.1:18085 30 0.5
set -u

BASE="${1:-http://127.0.0.1:18085}"
DURATION="${2:-30}"
INTERVAL="${3:-0.5}"

start=$(date +%s.%N)
end=$(date -d "+${DURATION} seconds" +%s.%N 2>/dev/null || echo $(( $(date +%s) + DURATION )))

ok_health=0; fail_health=0
ok_notes=0; fail_notes=0
seq=0

echo "=== heal_check start $(date -Is) base=${BASE} duration=${DURATION}s interval=${INTERVAL}s ==="
printf "%-4s %-24s %-10s %-8s %-10s %-8s\n" "#" "time" "health" "t_ms" "notes" "t_ms"

while :; do
  now=$(date +%s.%N)
  awk -v a="$now" -v b="$end" 'BEGIN{exit !(a>=b)}' && break
  seq=$((seq + 1))

  t0=$(date +%s%3N)
  h=$(curl -s -m 12 -o /tmp/heal_health.$$ -w '%{http_code}' "${BASE}/api/health" || true)
  [ -z "$h" ] && h=000
  t1=$(date +%s%3N)
  n=$(curl -s -m 12 -o /tmp/heal_notes.$$ -w '%{http_code}' "${BASE}/api/notes" || true)
  [ -z "$n" ] && n=000
  t2=$(date +%s%3N)

  hms=$((t1 - t0)); nms=$((t2 - t1))
  printf "%-4d %-24s %-10s %-8s %-10s %-8s\n" "$seq" "$(date -Is | cut -d+ -f1)" "$h" "$hms" "$n" "$nms"

  if [ "$h" = "200" ]; then ok_health=$((ok_health + 1)); else fail_health=$((fail_health + 1)); fi
  if [ "$n" = "200" ]; then ok_notes=$((ok_notes + 1)); else fail_notes=$((fail_notes + 1)); fi

  sleep "$INTERVAL"
done

rm -f /tmp/heal_health.$$ /tmp/heal_notes.$$
echo "=== heal_check summary $(date -Is) ==="
echo "health: ok=${ok_health} fail=${fail_health}"
echo "notes:  ok=${ok_notes} fail=${fail_notes}"
