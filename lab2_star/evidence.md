# lab2_star — evidence: устойчивый compose-стек и эксперименты с лимитами

Дата экспериментов: 2026-12-24 (UTC+3). Docker 29.4.2, Docker Compose 5.1.2, Linux, 8 CPU, cgroup v2.
Compose-проект: `lab2_star`, порт фронтенда: `18085`. Исходники `lab2/` не изменялись.

## Архитектура

```
client --> frontend (nginx:alpine, 18085:80) --frontend_net--> backend (Flask, python:3.13-slim)
                                                                  |--backend_net--> db (postgres:16-alpine)
                                                                  |                 volume pgdata
                                                                  +--frontend_net (только backend+frontend)
```

- `db`: `postgres:16-alpine`, том `pgdata`, сеть `backend_net` только. Healthcheck `pg_isready -U postgres -d postgres`.
- `backend`: многоэтапный `Dockerfile` (из lab2), пользователь `appuser`, healthcheck `GET /api/health`. Сети `frontend_net` + `backend_net`. `depends_on: db: service_healthy`.
- `frontend`: `nginx:alpine`, порт `18085:80`, bind-mount `index.html` + `nginx_docker.conf`, healthcheck `wget -q -O /dev/null http://127.0.0.1/`. Сеть `frontend_net`. `depends_on: backend: service_healthy`.
- `restart: unless-stopped` у всех трёх сервисов.
- Именованный том `pgdata`, раздельные сети `frontend_net` / `backend_net` — как в lab2.

## Что изменено относительно lab2

| Файл | Изменение |
|---|---|
| `lab2_star/app.py` | перенесён из `lab2/app.py`, добавлены: настройки БД из env; `get_db_connection()` с retry/backoff (env `DB_RETRY_ATTEMPTS=10`, `DB_RETRY_DELAY=0.5`, `DB_CONNECT_TIMEOUT=2`, итого ~4.5–5 с ожидания на запрос); `/api/health` с `SELECT 1` → 200 `{"status":"ok","database":"up"}` или 503 JSON; обработка `psycopg2.Error` в `/api/notes` → 503 JSON `{"status":"error","error":"database unavailable","detail":"..."}` (без traceback); валидация POST (`{"text": "..."}` → иначе 400); 500 → JSON. `GET/POST /api/notes` сохранены. |
| `lab2_star/index.html` | без изменений из lab2. |
| `lab2_star/nginx_docker.conf` | из lab2 + `client_max_body_size 16m;` (для нагрузочного теста с крупными POST-заметками; дефолт nginx 1m резал 2MB запросы 413). |
| `lab2_star/requirements.txt` | без изменений (`flask`, `psycopg2-binary==2.9.12`). |
| `lab2_star/.dockerignore` | без изменений из lab2. |
| `lab2_star/Dockerfile` | из lab2; HEALTHCHECK переведён на `/api/health` (interval 10s, timeout 10s, start-period 10s, retries 5). |
| `lab2_star/docker-compose.yml` | новый: healthcheck у db/backend/frontend, `depends_on: condition: service_healthy`, `restart: unless-stopped`, том/сети как в lab2, порт `18085:80`, стабильные лимиты (`cpus`, `mem_limit`, `memswap_limit`). Compose реально применяет их: `docker inspect` → `NanoCpus`, `Memory`, `MemorySwap`; внутри cgroup `cpu.max` и `memory.max` (см. скрины 01 и 07). |
| `lab2_star/docker-compose.tight.yml` | оверрайд с тесными лимитами для эксперимента: backend `0.05 CPU / 48m`, db `0.1 CPU / 96m`, frontend `0.05 CPU / 24m`. Базовый compose остаётся со стабильными значениями. |
| `lab2_star/scripts/heal_check.sh` | цикл curl к `/api/health` и `/api/notes` с кодами и задержками, итоговая сводка ok/fail. Args: `BASE DURATION INTERVAL`. При transport error печатает один `000` (исправлено: `curl ... -w '%{http_code}' \|\| true`, затем проверка на пустоту; проверка — `raw/19_heal_check_fixed_000.txt`, живой прогон — `raw/19_heal_check_fixed_live.txt`). |
| `lab2_star/scripts/heal_experiment.sh` | оркестрация эксперимента: heal_check в фоне → через N сек `docker exec -u postgres lab2_star-db-1 pg_ctl -D /var/lib/postgresql/data -m immediate stop` (имитация падения postgres внутри контейнера) → снимки `docker compose ps`/`docker inspect`/логов. |
| `lab2_star/scripts/load_test.py` | нагрузочный тест только на стандартной библиотеке: `--url`, `-n`, `-c`, `--method GET|POST`, `--text-size`, `--timeout`; вывод — распределение статусов, transport errors, avg/p50/p95/p99/max задержки, RPS. |
| `lab2_star/scripts/cgroup_stats.sh` | по контейнерам lab2_star печатает `docker inspect` (RestartCount, OOMKilled, NanoCpus, Memory, MemorySwap), cgroup v2 `cpu.max`, `cpu.stat` (`nr_periods`, `nr_throttled`, `throttled_usec`), `memory.max/current/peak/events` и `docker stats --no-stream`. |
| `lab2_star/scripts/render_png.py` | собирает PNG-скриншоты из реальных логов `raw/*.txt` в виде фрагментов терминальной сессии (Pillow, Liberation Mono, приглашение shell с командой и реальный вывод; служебные метки `--- sample N ---` и поясняющие заголовки в кадр не попадают). |
| `lab2_star/raw/` | сырые выводы всех команд (см. ниже). |
| `lab2_star/screenshots/` | PNG-скриншоты, собранные из `raw/` скриптом `scripts/render_png.py` (см. ниже). |

## Ключевые команды

```bash
cd lab2_star
docker compose -p lab2_star config
docker compose -p lab2_star up -d --build --wait
docker compose -p lab2_star ps
curl -s http://127.0.0.1:18085/api/health
curl -s -X POST -H 'Content-Type: application/json' -d '{"text":"hello stable"}' http://127.0.0.1:18085/api/notes
curl -s http://127.0.0.1:18085/api/notes

# самовосстановление (падение postgres внутри контейнера, не compose stop)
scripts/heal_experiment.sh raw/final_heal 30 5

# ручная проверка 503 при недоступной БД
docker stop lab2_star-db-1
curl -s -i http://127.0.0.1:18085/api/health     # 503 JSON через ~4.5 c
curl -s -i http://127.0.0.1:18085/api/notes
docker start lab2_star-db-1

# нагрузка (стабильные лимиты)
scripts/load_test.py --url http://127.0.0.1:18085/api/notes -n 300 -c 20 --label final-get
scripts/load_test.py --url http://127.0.0.1:18085/api/notes -n 200 -c 10 --method POST --label final-post

# тесные лимиты
docker compose -p lab2_star -f docker-compose.yml -f docker-compose.tight.yml up -d
scripts/load_test.py --url http://127.0.0.1:18085/api/notes -n 100 -c 10 --timeout 40 --label tight-get
scripts/load_test.py --url http://127.0.0.1:18085/api/notes -n 16 -c 8 --method POST --text-size 2000000 --label tight-oom
docker events --filter container=lab2_star-backend-1   # ловили событие "oom"

# метрики
scripts/cgroup_stats.sh
docker stats --no-stream --format '{{.Name}}\t{{.CPUPerc}}\t{{.MemUsage}}\t{{.MemPerc}}' lab2_star-backend-1 lab2_star-db-1 lab2_star-frontend-1

# вернуться к стабильному стеку
docker compose -p lab2_star down && docker compose -p lab2_star up -d --wait

# собрать все PNG-скриншоты из реальных логов raw/ (терминальные сессии)
python3 scripts/render_png.py
```

## Самовосстановление

- Попытка №1 (`raw/05_heal_*`): `docker kill lab2_star-db-1` на Docker 29 **не** привёл к рестарту — контейнер остался `exited`, `RestartCount=0`, `ExitCode=137` (Docker считает `docker kill` ручной остановкой, restart policy не срабатывает). Поэтому использована разрешённая альтернатива — остановка postgres изнутри контейнера.
- Основной прогон (`raw/final_heal_*`): при работающем `heal_check.sh` (30 с, интервал 0.5 с) в 22:52:22 выполнено
  `docker exec -u postgres lab2_star-db-1 pg_ctl -D /var/lib/postgresql/data -m immediate stop` (`kill_exit=137`).
  - Через 2 с: `docker compose ps` → `lab2_star-db-1 Up 1 second (health: starting)`, `docker inspect` → `RestartCount=1`, `Status=running`, `ExitCode=0`, `OOMKilled=false`, `StartedAt=19:52:22.35Z`.
  - Логи postgres (`raw/final_heal_db_logs.txt`): `received immediate shutdown request` 19:52:22.158 UTC, `database system is shut down` 19:52:22.166 UTC → рестарт контейнера: `starting PostgreSQL` 19:52:22.557 UTC → `database system was not properly shut down; automatic recovery in progress` 19:52:22.601 UTC → `redo done` 19:52:22.605 UTC → `database system is ready to accept connections` 19:52:22.650 UTC. То есть от shutdown до готовности **0.484 с** (22.166 → 22.650); от старта процесса postgres после рестарта контейнера до готовности — 0.093 с (22.557 → 22.650).
  - `heal_check`: `health: ok=55 fail=0`, `notes: ok=55 fail=0`; задержки 15–23 мс на всём интервале, кроме единичного всплеска **530 мс** на `/api/health` в строке 11 (22:52:23) — это окно рестарта БД, которое поглотил retry/backoff 10×0.5 с; кратковременных ошибок в этом прогоне не было.
  - Сохранность данных после краша/рестарта БД (`raw/final_notes_check_summary.txt`, отдельный контрольный прогон: `docker compose -p lab2_star up -d --wait` → curl → `down`): `GET /api/notes` → HTTP `200`, `notes_total=1631`, `oldest={"id": 1, "text": "hello stable"}`, `contains_first_note=True`; `/api/health` → 200 `{"database":"up","status":"ok"}`.
- Отдельная проверка ветки 503 (`raw/18_503_check.txt`): ручной `docker stop lab2_star-db-1` → `/api/health` и `/api/notes` вернули `503 SERVICE UNAVAILABLE` с JSON `{"detail":"OperationalError","error":"database unavailable","status":"error"}` через 4.52 с (10 попыток переподключения), без traceback; после `docker start` → `/api/health` 200.

## Нагрузка и метрики: тесные vs стабильные

### Тесные лимиты (`docker-compose.tight.yml`)

Лимиты: backend `0.05 CPU / 48m / swap 48m`, db `0.1 CPU / 96m`, frontend `0.05 CPU / 24m`.

**Попытка с памятью 32m (backend).** 32m не стартует: `up -d` упал с `dependency failed to start: container lab2_star-backend-1 is unhealthy`; `docker inspect` → `RestartCount=3` (на момент снимка; в `raw/08_tight_inspect_initial.txt` — `RestartCount=2`), healthcheck log — три запуска с `ExitCode=137`; frontend остался в статусе `created` (не запущен) (`raw/08_tight_ps_initial.txt`, `raw/08_tight_inspect_initial.txt`, `raw/08_tight_backend_32m_failed_inspect.txt`). Поэтому минимальный стартующий для тесного теста — **48m**.

**GET /api/notes, n=100, c=10** (`raw/09_*`):

| Метрика | backend | db | frontend |
|---|---|---|---|
| лимит CPU / память | 0.05 / 48m | 0.1 / 96m | 0.05 / 24m |
| `nr_throttled` до → после | 308 → **737** (+429) | 68 → 158 (+90) | 32 → 132 (+100) |
| `throttled_usec` до → после | 43.9 c → **151.7 c** (+107.8 c) | 5.0 c → 15.0 c | 3.0 c → 13.5 c |
| `memory.peak` | 50 331 648 B (48 MiB — потолок, `memory.events max 1`) | 36.7 MB | 22.5 MB (лимит 24 MiB) |
| `oom_kill` | 0 | 0 | 0 |

HTTP: `200=100`, transport errors 0, elapsed 16.86 s, **RPS 5.9**, avg 1630.3 ms, p50 1597.8 ms, p95 2695.2 ms, p99 2999.2 ms, max 3097.6 ms. `docker stats` под нагрузкой (`raw/09_stats_tight_get.txt`, min–max по всем замерам): backend CPU 0.01–5.13%, память **29.39–43.18 MiB** / 48 MiB; db CPU 0.00–9.52%, память **19.43–30.19 MiB** / 96 MiB; frontend CPU 0.00–2.69%, память **12.23–17.31 MiB** / 24 MiB.

**OOM / перезапуск.** POST `/api/notes` с телом 2 MB, n=16, c=8 (`raw/11_*`):
`502=16`, transport errors 0, elapsed 3.83 s, RPS 4.2, avg 1627.8 ms, p95 2162.1 ms; `RestartCount` backend 0 → **1** (авто-рестарт). `docker stats` во время прогона: backend `40MiB / 48MiB` (`raw/11_tight_oom_watch.txt`), `memory.peak` нового запуска после рестарта 49 512 448 B (47.2 MiB, `raw/11_cgroup_tight_oom_after.txt`).
Повтор n=8, c=8 с записью `docker events` (`raw/12_*`): `502=8`, `RestartCount` 1 → **2**; события (`raw/12_events_tight_oom.txt`): `oom` (epoch 1798141558) → `exec_die` → `die` → `start` (1798141559) → `healthcheck exec` (1798141564, `exec_die` 1798141574) → `kill` (1798141584) → повторный healthcheck `exec_die` (1798141590) → **`health_status: healthy` в 1798141590, т.е. через 32 с после `oom`**. Отдельный `curl /api/health` после восстановления давал 200 в терминале, но в raw этот ручной вызов без timestamp не сохранён — опираемся на событие `health_status: healthy` из `raw/12_events_tight_oom.txt`.
Примечание: `docker inspect .State.OOMKilled=false/ExitCode=0` после авто-рестарта — это состояние уже нового запуска контейнера; факт OOM подтверждают событие `docker events: oom` и рост `RestartCount`.

Дополнительно: POST с короткими заметками (n=30, c=30, `raw/10_*`) прошёл `201=30`, OOM не случился; память — основной ограничитель, а CPU-лимит — основной источник задержек.

### Подбор стабильных лимитов (лестница CPU)

Худшие пики памяти по всем стабильным прогонам: backend 54 583 296 B (52.1 MiB, `raw/final_cgroup_after.txt`), db 53 207 040 B (50.7 MiB, `raw/07_cgroup_stable_after_get.txt`), frontend 21 393 408 B (20.4 MiB, `raw/14_cgroup_stable_after_post.txt`; в финальном прогоне 14 671 872 B = 14.0 MiB). Лимиты 128m / 256m / 64m дают запас от худших пиков **×2.46 / ×5.04 / ×3.14** (для postgres 256m оставлено ещё и из-за `shared_buffers=128MB` по умолчанию).

| Прогон | backend CPU | db CPU | backend `nr_throttled` / `throttled_usec` | db `nr_throttled` / `throttled_usec` | GET n=300 c=20 | POST n=200 c=10 | raw |
|---|---|---|---|---|---|---|---|
| 1 | 1.0 | 1.0 | 20 / 2.71 c (после GET+POST) | 44 / 17.3 c (после GET+POST) | 107.9 rps, avg 178.0, p95 280.5 | 119.4 rps, avg 82.9, p95 108.0 | `raw/07_*` |
| 2 | 1.5 | 2.0 | 27 / 3.21 c | 27 / 2.71 c | 215.5 rps, avg 89.1, p95 126.9 | 233.1 rps, avg 42.3, p95 77.5 | `raw/14_*` |
| 3 | 2.0 | 2.0 | 5 / 0.31 c | 20 / 4.14 c | 221.8 rps, avg 87.8, p95 140.8 | 233.5 rps, avg 41.1, p95 68.1 | `raw/15_*` |
| 4 | 2.0 | 4.0 | 16 / 0.65 c | 0 / 0 | 261.3 rps, avg 73.6, p95 95.1 | 284.6 rps, avg 34.5, p95 54.0 | `raw/16_*` |
| 5 | 4.0 | 4.0 | 0 / 0 | 0 / 0 | 265.5 rps, avg 73.7, p95 94.5 | 322.5 rps, avg 30.3, p95 39.5 | `raw/17_*` |
| **финал** | **4.0** | **4.0** | **0 / 0** | **0 / 0** | **242.4 rps, avg 79.7, p95 102.7** | **334.2 rps, avg 29.1, p95 39.4** | `raw/final_*` |

При 1 CPU backend/db упирались в квоту: в прогоне 1 `docker stats` (sample 1, `raw/07_stats_stable_get.txt`) показал backend 91.56% и db 95.80% (≈0.92 и 0.96 CPU); в финальном прогоне (`raw/final_stats_get.txt`, sample 1) — backend 87.29% и db 64.60% (0.87 и 0.65 CPU). Burst-троттлинг сохранялся вплоть до 2 CPU; 4 CPU на backend и db дают нулевой троттлинг.
Frontend на 0.5 CPU: в финальном прогоне и большинстве стабильных прогонов `nr_throttled=0`; в прогоне 2 (backend 1.5 / db 2.0) после POST-нагрузки зафиксированы единичные 2 срабатывания — `nr_throttled 2`, `throttled_usec 19771` (≈19.8 мс), `raw/14_cgroup_stable_after_post.txt`. Пик CPU frontend по `docker stats` в стабильных прогонах ~8%.

### Финальные стабильные лимиты (`docker-compose.yml`)

| Сервис | CPU | mem_limit / memswap_limit | memory.peak (финал) | пик CPU (docker stats) | nr_throttled | oom_kill | RestartCount |
|---|---|---|---|---|---|---|---|
| backend | 4.0 | 128m / 128m | 54 583 296 B (52.1 MiB) | 87.29% | 0 | 0 | 0 |
| db | 4.0 | 256m / 256m | 50 212 864 B (47.9 MiB) | 64.60% | 0 | 0 | 0 |
| frontend | 0.5 | 64m / 64m | 14 671 872 B (14.0 MiB; худший стабильный пик 20.4 MiB) | до 8.17% | 0 | 0 | 0 |

Финальный прогон (`raw/final_*`, после `down` + `up -d --wait`, счётчики cgroup с нуля):
- GET `/api/notes` n=300 c=20: `200=300`, 0 ошибок, elapsed 1.24 s, RPS 242.4, avg 79.7 ms, p95 102.7 ms, p99 118.6 ms, max 128.0 ms.
- POST `/api/notes` n=200 c=10: `201=200`, 0 ошибок, elapsed 0.60 s, RPS 334.2, avg 29.1 ms, p95 39.4 ms, p99 49.8 ms, max 51.7 ms.
- `docker compose ps`: все три `healthy`, порт `0.0.0.0:18085->80/tcp`; `/api/health` 200, `/` 200.
- `docker inspect`: `OOMKilled=false`, `RestartCount=0`, `NanoCpus` = 4e9 / 4e9 / 5e8, `Memory` = 128MiB / 256MiB / 64MiB (как в compose).

## Что именно сломалось на тесных лимитах

1. **32 MiB на backend** — контейнер не жизнеспособен: `up --wait` падает с `unhealthy`, `RestartCount` 2→3, healthcheck log — три запуска с `ExitCode=137`; frontend остался в статусе `created` (`raw/08_tight_*`). Минимальный стартующий — 48m.
2. **0.05 CPU** — throughput упал с ~242 до 5.9 RPS (в ~40 раз), avg latency 1.63 c, p95 2.7 c; `nr_throttled` backend 308 → 737 (+429), `throttled_usec` 43.9 c → 151.7 c; троттлились все три сервиса (db +90 событий, frontend +100).
3. **48 MiB + крупные POST (2 MB, c=8)** — `memory.max` исчерпан: событие `docker events: oom`, все 16/8 запросов получили 502 от nginx, backend перезапущен restart-политикой (`RestartCount` 0→1→2), по событиям контейнер снова `health_status: healthy` через 32 с после OOM (`raw/12_events_tight_oom.txt`: `oom` 1798141558 → `health_status: healthy` 1798141590). На 48m при коротких заметках и c≤30 OOM не наступал — сработал именно пик на больших телах/параллельных соединениях.
4. На стабильных лимитах (финальный прогон): 500 запросов всех 2xx, `nr_throttled=0`, `oom_kill=0`, `RestartCount=0`, память с запасом ≥2.46× от худшего пика.

## Риски / оговорки

- Лимиты CPU 4.0 у backend и db — это запас на burst-троттлинг (host 8 CPU, суммарно 8.5 CPU квоты; одновременно все сервисы в пик не упираются). Если нужна более экономная конфигурация — 1.5/2.0 дают те же ответы 2xx, но с единичным троттлингом (таблица выше).
- `memswap_limit == mem_limit` отключает swap для контейнеров — при реальном переполнении будет OOM, а не деградация через swap (осознанный выбор для предсказуемости).
- Backend запускается встроенным dev-сервером Flask (`threaded=True`), как в lab2; для прод-нагрузок лучше gunicorn (вне рамок лабы).
- `docker kill` на Docker 29 не проверяет restart policy (считается ручной остановкой); для демонстрации самовосстановления использован краш postgres изнутри контейнера.
- В `app.py` retry/backoff добавляет до ~4.5–5 с к запросу при полностью лежащей БД (подтверждено таймингом 503); это плата за переживание коротких рестартов.

## Файлы

- `lab2_star/app.py`, `index.html`, `nginx_docker.conf`, `requirements.txt`, `.dockerignore`, `Dockerfile`, `docker-compose.yml`, `docker-compose.tight.yml`, `evidence.md`
- `lab2_star/scripts/`: `heal_check.sh`, `heal_experiment.sh`, `load_test.py`, `cgroup_stats.sh`, `render_png.py`
- `lab2_star/raw/`: все сырые выводы (`final_*` — финальные прогоны, `07_*`–`17_*` — лестница лимитов, `08_*`–`12_*` — тесные лимиты/OOM, `05/06` — первая попытка с `docker kill` и прогон на промежуточной конфигурации, `18_503_check.txt` — 503-ветка, `final_notes_check.txt`/`final_notes_check_summary.txt` — контрольный `GET /api/notes` и `/api/health` после ревью-правок, `19_heal_check_fixed_000.txt`/`19_heal_check_fixed_live.txt` — проверка исправленного `heal_check.sh`)
- `lab2_star/screenshots/`:
  - `01_compose_config.png` ← `raw/final_compose_config.txt`
  - `02_compose_up_ps_inspect.png` ← `raw/final_clean_up.txt` + `raw/final_clean_ps.txt` + `raw/final_clean_inspect.txt`
  - `03_self_healing_check.png` ← `raw/final_heal_check.txt`
  - `04_self_healing_restart_recovery.png` ← `raw/final_heal_inspect_before.txt`, `..._crash.txt`, `..._ps_after.txt`, `..._inspect_after.txt`, `..._db_logs.txt`
  - `05_db_down_503_json.png` ← `raw/18_503_check.txt`
  - `06_stable_load_results.png` ← `raw/final_load_get.txt`, `raw/final_load_post.txt`, `raw/final_stats_*.txt`
  - `07_stable_limits_cgroup.png` ← `raw/final_cgroup_after.txt`
  - `08_tight_load_throttling.png` ← `raw/09_cgroup_tight_before.txt`, `raw/09_load_tight_get.txt`, `raw/09_cgroup_tight_after_get.txt`
  - `09_tight_oom_restart.png` ← `raw/11_load_tight_oom.txt`, `raw/12_load_tight_oom.txt`, `raw/12_events_tight_oom.txt`, `raw/12_tight_oom_inspect.txt`, `raw/11_tight_oom_watch.txt`
  - `10_tight_32m_not_starting.png` ← `raw/08_tight_up.txt`, `raw/08_tight_ps_initial.txt`, `raw/08_tight_inspect_initial.txt`, `raw/08_tight_backend_32m_failed_inspect.txt`
  - `11_tight_vs_stable_summary.png` ← `raw/summary_table.txt`

## Финальное состояние стека

На момент финальных замеров стек был запущен с базовым `docker-compose.yml` (стабильные лимиты): `docker compose -p lab2_star ps` — db/backend/frontend `Up ... (healthy)`, порт `18085`, `RestartCount=0` у всех (`raw/final_clean_*`). После ревью-правок стек поднимался для контрольного `curl /api/notes` и короткого прогона `heal_check.sh` (`raw/final_notes_check_summary.txt`, `raw/19_heal_check_fixed_live.txt`) и затем остановлен командой `docker compose -p lab2_star down` (том `lab2_star_pgdata` сохранён). Поднять заново: `docker compose -p lab2_star up -d --wait` из каталога `lab2_star`.
