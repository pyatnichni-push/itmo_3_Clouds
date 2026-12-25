# Лабораторная №2 со звёздочкой. Логи и замеры

Прогоны сделали 24 декабря 2026 (UTC+3) на Linux с 8 CPU и cgroup v2. Версии Docker и Compose - 29.4.2 и 5.1.2.
Проект `lab2_star`, порт фронтенда `18085`. Исходники `lab2/` не меняли.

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

## Что поменяли в стеке

| Файл | Изменение |
|---|---|
| `lab2_star/app.py` | Настройки БД из env. `get_db_connection()` делает до 10 попыток (`DB_RETRY_ATTEMPTS`) с паузой 0,5 с (`DB_RETRY_DELAY`) и таймаутом подключения 2 с (`DB_CONNECT_TIMEOUT`). `/api/health` выполняет `SELECT 1` и возвращает 200 `{"status":"ok","database":"up"}` или 503 с JSON. `psycopg2.Error` в `/api/notes` тоже даёт 503 с JSON `{"status":"error","error":"database unavailable","detail":"..."}`. Если в JSON-объекте POST нет непустой строки `text`, ответ будет 400. Для 500 тоже есть JSON-ответ. |
| `lab2_star/index.html` | без изменений из lab2. |
| `lab2_star/nginx_docker.conf` | Добавили `client_max_body_size 16m;` для крупных POST. При стандартном лимите 1 МБ Nginx возвращал 413 на запросы размером около 2 МБ. |
| `lab2_star/requirements.txt` | без изменений (`flask`, `psycopg2-binary==2.9.12`). |
| `lab2_star/.dockerignore` | без изменений из lab2. |
| `lab2_star/Dockerfile` | В Dockerfile из lab2 поменяли HEALTHCHECK на `/api/health` (interval 10s, timeout 10s, start-period 10s, retries 5). |
| `lab2_star/docker-compose.yml` | Healthcheck у всех трёх сервисов, `depends_on` с `condition: service_healthy`, `restart: unless-stopped`, том и сети из lab2, порт `18085:80`. Лимиты `cpus`, `mem_limit`, `memswap_limit` сверили через `NanoCpus`, `Memory`, `MemorySwap` в `docker inspect` и `cpu.max`, `memory.max` в cgroup (скриншоты 01 и 07). |
| `lab2_star/docker-compose.tight.yml` | Отдельный файл для прогона с низкими лимитами. Backend `0.05 CPU / 48m`, db `0.1 CPU / 96m`, frontend `0.05 CPU / 24m`. |
| `lab2_star/scripts/heal_check.sh` | Принимает `BASE DURATION INTERVAL`, пишет коды и задержки для `/api/health` и `/api/notes`, в конце считает ok/fail. При ошибке соединения выводит `000` (`curl ... -w '%{http_code}' \|\| true` и подстановка при пустом выводе). В `raw/19_heal_check_fixed_000.txt` по три `000` на эндпоинт, в `raw/19_heal_check_fixed_live.txt` по шесть ответов 200. |
| `lab2_star/scripts/heal_experiment.sh` | Запускает `heal_check.sh` в фоне, через заданную паузу останавливает PostgreSQL командой `docker exec -u postgres lab2_star-db-1 pg_ctl -D /var/lib/postgresql/data -m immediate stop`, записывает вывод `docker compose ps`, `docker inspect` и логи базы. |
| `lab2_star/scripts/load_test.py` | Нагрузочный тест на стандартной библиотеке. Аргументы `--url`, `-n`, `-c`, `--method GET\|POST`, `--text-size`, `--timeout`. Показывает число ответов по статусам, ошибки соединения, avg/p50/p95/p99/max задержки и RPS. |
| `lab2_star/scripts/cgroup_stats.sh` | по контейнерам lab2_star печатает `docker inspect` (RestartCount, OOMKilled, NanoCpus, Memory, MemorySwap), cgroup v2 `cpu.max`, `cpu.stat` (`nr_periods`, `nr_throttled`, `throttled_usec`), `memory.max/current/peak/events` и `docker stats --no-stream`. |
| `lab2_star/scripts/render_png.py` | Делает PNG из `raw/*.txt` с командой и её выводом (Pillow, Liberation Mono). Служебные метки `--- sample N ---` и заголовки в картинки не входят. |
| `lab2_star/raw/` | сырые выводы всех команд (см. ниже). |
| `lab2_star/screenshots/` | PNG-скриншоты, собранные из `raw/` скриптом `scripts/render_png.py` (см. ниже). |

## Команды из прогонов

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

- Сначала выполнили `docker kill lab2_star-db-1` на Docker 29 (`raw/05_heal_*`). Контейнер остался в `exited` с `RestartCount=0` и `ExitCode=137`. В основном прогоне остановили сам PostgreSQL внутри контейнера.
- В основном прогоне (`raw/final_heal_*`) запустили `heal_check.sh` на 30 с с интервалом 0,5 с. В 22:52:22 (UTC+3) остановили базу командой
  `docker exec -u postgres lab2_star-db-1 pg_ctl -D /var/lib/postgresql/data -m immediate stop` (`kill_exit=137`).
  - Через 2 с: `docker compose ps` → `lab2_star-db-1 Up 1 second (health: starting)`, `docker inspect` → `RestartCount=1`, `Status=running`, `ExitCode=0`, `OOMKilled=false`, `StartedAt=19:52:22.35Z`.
  - Логи postgres (`raw/final_heal_db_logs.txt`): `received immediate shutdown request` 19:52:22.158 UTC, `database system is shut down` 19:52:22.166 UTC → рестарт контейнера: `starting PostgreSQL` 19:52:22.557 UTC → `database system was not properly shut down; automatic recovery in progress` 19:52:22.601 UTC → `redo done` 19:52:22.605 UTC → `database system is ready to accept connections` 19:52:22.650 UTC. То есть от shutdown до готовности **0.484 с** (22.166 → 22.650); от старта процесса postgres после рестарта контейнера до готовности — 0.093 с (22.557 → 22.650).
  - `heal_check` записал `health: ok=55 fail=0` и `notes: ok=55 fail=0`. Обычно запросы занимали 15–23 мс. Во время перезапуска запрос к `/api/health` в строке 11 (22:52:23) занял **530 мс** и вернул 200.
  - Сохранность данных после краша/рестарта БД (`raw/final_notes_check_summary.txt`, отдельный контрольный прогон: `docker compose -p lab2_star up -d --wait` → curl → `down`): `GET /api/notes` → HTTP `200`, `notes_total=1631`, `oldest={"id": 1, "text": "hello stable"}`, `contains_first_note=True`; `/api/health` → 200 `{"database":"up","status":"ok"}`.
- Остановили базу вручную через `docker stop lab2_star-db-1` (`raw/18_503_check.txt`). Каждый из двух запросов, к `/api/health` и `/api/notes`, вернул `503 SERVICE UNAVAILABLE` через 4,52 с с JSON `{"detail":"OperationalError","error":"database unavailable","status":"error"}`. После `docker start` запрос к `/api/health` вернул 200.

## Нагрузка при разных лимитах

### Низкие лимиты (`docker-compose.tight.yml`)

Лимиты CPU и памяти - 0.05 / 48m у backend, 0.1 / 96m у db и 0.05 / 24m у frontend. `memswap_limit` равен `mem_limit` у всех трёх сервисов.

**Backend с лимитом 32m.** `up -d` завершился с `dependency failed to start: container lab2_star-backend-1 is unhealthy`. На двух снимках `RestartCount` равен 2 и 3. В логе healthcheck три запуска с `ExitCode=137`. Frontend остался в статусе `created` (`raw/08_tight_ps_initial.txt`, `raw/08_tight_inspect_initial.txt`, `raw/08_tight_backend_32m_failed_inspect.txt`). Для нагрузки взяли 48m.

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
В повторе с n=8, c=8 получили `502=8`, а `RestartCount` вырос с 1 до **2** (`raw/12_*`). В `raw/12_events_tight_oom.txt` записаны `oom` (1798141558), `exec_die`, `die`, `start` (1798141559), первый healthcheck (1798141564, `exec_die` 1798141574) и `kill` с повторным healthcheck (1798141584, `exec_die` 1798141590). Событие **`health_status: healthy` в 1798141590** даёт **32 с от OOM до статуса `healthy`**. Отдельный ручной ответ 200 от `/api/health` после восстановления в логах не сохранился.
После рестарта `docker inspect` показывает `OOMKilled=false` и `ExitCode=0` для нового запуска. В этом прогоне OOM виден в `docker events`, а рестарт - по росту `RestartCount`.

При тех же лимитах POST с короткими заметками (n=30, c=30, `raw/10_*`) дал `201=30` без OOM.

### Как подбирали лимиты CPU и памяти

Худшие пики памяти по всем стабильным прогонам: backend 54 583 296 B (52.1 MiB, `raw/final_cgroup_after.txt`), db 53 207 040 B (50.7 MiB, `raw/07_cgroup_stable_after_get.txt`), frontend 21 393 408 B (20.4 MiB, `raw/14_cgroup_stable_after_post.txt`; в финальном прогоне 14 671 872 B = 14.0 MiB). Лимиты 128m / 256m / 64m дают запас от худших пиков **×2.46 / ×5.04 / ×3.14** (для postgres 256m оставлено ещё и из-за `shared_buffers=128MB` по умолчанию).

| Прогон | backend CPU | db CPU | backend `nr_throttled` / `throttled_usec` | db `nr_throttled` / `throttled_usec` | GET n=300 c=20 | POST n=200 c=10 | raw |
|---|---|---|---|---|---|---|---|
| 1 | 1.0 | 1.0 | 20 / 2.71 c (после GET+POST) | 44 / 17.3 c (после GET+POST) | 107.9 rps, avg 178.0, p95 280.5 | 119.4 rps, avg 82.9, p95 108.0 | `raw/07_*` |
| 2 | 1.5 | 2.0 | 27 / 3.21 c | 27 / 2.71 c | 215.5 rps, avg 89.1, p95 126.9 | 233.1 rps, avg 42.3, p95 77.5 | `raw/14_*` |
| 3 | 2.0 | 2.0 | 5 / 0.31 c | 20 / 4.14 c | 221.8 rps, avg 87.8, p95 140.8 | 233.5 rps, avg 41.1, p95 68.1 | `raw/15_*` |
| 4 | 2.0 | 4.0 | 16 / 0.65 c | 0 / 0 | 261.3 rps, avg 73.6, p95 95.1 | 284.6 rps, avg 34.5, p95 54.0 | `raw/16_*` |
| 5 | 4.0 | 4.0 | 0 / 0 | 0 / 0 | 265.5 rps, avg 73.7, p95 94.5 | 322.5 rps, avg 30.3, p95 39.5 | `raw/17_*` |
| **финал** | **4.0** | **4.0** | **0 / 0** | **0 / 0** | **242.4 rps, avg 79.7, p95 102.7** | **334.2 rps, avg 29.1, p95 39.4** | `raw/final_*` |

При квоте 1 CPU `docker stats` показал 91.56% у backend и 95.80% у db (≈0.92 и 0.96 CPU, первый замер в `raw/07_stats_stable_get.txt`). В финальном прогоне первый замер дал 87.29% и 64.60% (0.87 и 0.65 CPU, `raw/final_stats_get.txt`). При квотах до 2 CPU включительно в замерах оставался троттлинг. При 4 CPU у backend и db в двух прогонах счётчики троттлинга были на нуле.
У frontend с квотой 0.5 CPU в финальном и большинстве стабильных прогонов `nr_throttled=0`. В прогоне 2 после POST было два срабатывания на 19,8 мс суммарно (`nr_throttled 2`, `throttled_usec 19771`, `raw/14_cgroup_stable_after_post.txt`). Пик в `docker stats` в стабильных прогонах - около 8%.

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

## Условия замеров

- На хосте 8 CPU, сумма квот в финальной конфигурации - 8,5 CPU. Квоты 4 CPU у backend и db оставили с запасом на короткие пики. При 1.5 / 2.0 CPU ответы тоже были 2xx, при этом cgroup зафиксировал троттлинг.
- `memswap_limit == mem_limit` отключает swap для контейнеров.
- Backend работает на встроенном сервере Flask с `threaded=True`, как в lab2.
- Десять попыток подключения дают 4,5 с пауз между ними. При остановленной базе ответ 503 занимал 4,52 с. Время самих попыток зависит от подключения.

## Файлы

- `lab2_star/app.py`, `index.html`, `nginx_docker.conf`, `requirements.txt`, `.dockerignore`, `Dockerfile`, `docker-compose.yml`, `docker-compose.tight.yml`, `evidence.md`
- `lab2_star/scripts/`: `heal_check.sh`, `heal_experiment.sh`, `load_test.py`, `cgroup_stats.sh`, `render_png.py`
- `lab2_star/raw/` - выводы команд. `final_*` - финальные прогоны, `07_*` и `14_*`–`17_*` - подбор квот, `08_*`–`12_*` - низкие лимиты и OOM, `05/06` - первая попытка с `docker kill` и промежуточный прогон, `18_503_check.txt` - ответы 503, `final_notes_check.txt` и `final_notes_check_summary.txt` - контроль заметок и состояния базы, `19_heal_check_fixed_000.txt` и `19_heal_check_fixed_live.txt` - проверка `heal_check.sh`.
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

На финальных лимитах все три сервиса были `healthy`, порт фронтенда - `18085`, `RestartCount=0` у всех (`raw/final_clean_*`). После контрольного запроса к `/api/notes` и короткого прогона `heal_check.sh` (`raw/final_notes_check_summary.txt`, `raw/19_heal_check_fixed_live.txt`) стек остановили через `docker compose -p lab2_star down`. Том `lab2_star_pgdata` сохранили. Для запуска из каталога `lab2_star` используется `docker compose -p lab2_star up -d --wait`.
