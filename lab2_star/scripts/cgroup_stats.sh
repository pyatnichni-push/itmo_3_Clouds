#!/usr/bin/env bash
# Снимает cgroup v2 метрики (cpu.stat / memory.current / memory.max / memory.events / cpu.max)
# и docker-метаданные (RestartCount, OOMKilled, лимиты) по контейнерам проекта lab2_star.
# Использование: scripts/cgroup_stats.sh [container_name ...]
set -u

if [ "$#" -gt 0 ]; then
  containers=("$@")
else
  mapfile -t containers < <(docker ps -a --filter "label=com.docker.compose.project=lab2_star" --format '{{.Names}}' | sort)
fi

if [ "${#containers[@]}" -eq 0 ]; then
  echo "no lab2_star containers found" >&2
  exit 1
fi

echo "=== cgroup_stats $(date -Is) ==="
for c in "${containers[@]}"; do
  echo
  echo "--- ${c} ---"
  state=$(docker inspect -f '{{.State.Status}}' "$c" 2>/dev/null || echo "absent")
  echo "status: ${state}"
  if [ "$state" != "running" ]; then
    echo "not running; skip cgroup metrics"
    continue
  fi
  docker inspect -f 'inspect: RestartCount={{.RestartCount}} OOMKilled={{.State.OOMKilled}} ExitCode={{.State.ExitCode}} NanoCpus={{.HostConfig.NanoCpus}} Memory={{.HostConfig.Memory}} MemorySwap={{.HostConfig.MemorySwap}}' "$c"

  echo "[cpu.max]        $(docker exec "$c" cat /sys/fs/cgroup/cpu.max 2>/dev/null || echo n/a)"
  echo "[cpu.stat]"
  docker exec "$c" cat /sys/fs/cgroup/cpu.stat 2>/dev/null | sed 's/^/  /' || echo "  n/a"
  echo "[memory.max]     $(docker exec "$c" cat /sys/fs/cgroup/memory.max 2>/dev/null || echo n/a)"
  echo "[memory.current] $(docker exec "$c" cat /sys/fs/cgroup/memory.current 2>/dev/null || echo n/a)"
  echo "[memory.events]"
  docker exec "$c" cat /sys/fs/cgroup/memory.events 2>/dev/null | sed 's/^/  /' || echo "  n/a"
  echo "[memory.peak]    $(docker exec "$c" cat /sys/fs/cgroup/memory.peak 2>/dev/null || echo n/a)"
done

echo
echo "=== docker stats --no-stream ==="
docker stats --no-stream --format 'table {{.Name}}\t{{.CPUPerc}}\t{{.MemUsage}}\t{{.MemPerc}}\t{{.PIDs}}' "${containers[@]}"
