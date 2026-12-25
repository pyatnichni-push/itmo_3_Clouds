# Лаба 3*. Локальные проверки

Дата: 2026-12-24
Окружение: Linux, Python 3.13.13, Docker Compose v5.1.2.

## Проверки перед запуском Docker

1. Синтаксис Python:

```
python3 -m py_compile lab3_star/app.py lab3_star/test_app.py
```
Результат: exit code 0 (`PY_COMPILE_OK`). Проверка длины строк через awk ничего не вывела: в `app.py` и `test_app.py` нет строк длиннее 120 символов.

2. YAML обоих workflow:

```
python3 -c 'import yaml; yaml.safe_load(open(".github/workflows/lab3-star.yml")); yaml.safe_load(open(".github/workflows/lab3-star-rollback.yml")); print("YAML_OK")'
```
Результат: `YAML_OK` (exit code 0).

3. Проверка конфига `docker-compose.yml`:

```
BACKEND_IMAGE=ghcr.io/pyatnichni-push/itmo-clouds-backend:testsha \
FRONTEND_IMAGE=ghcr.io/pyatnichni-push/itmo-clouds-frontend:testsha \
docker compose -p lab3_star -f lab3_star/docker-compose.yml config
```
Результат: exit code 0 (`COMPOSE_CONFIG_OK`). В выводе команды:
- `backend` использует `ghcr.io/pyatnichni-push/itmo-clouds-backend:testsha`
- `db` использует `postgres:16-alpine`
- `frontend` использует `ghcr.io/pyatnichni-push/itmo-clouds-frontend:testsha`
- Внешний порт фронта `18086` (`18086:80`)

4. Синтаксис bash-скриптов:

```
bash -n lab3_star/scripts/deploy.sh
bash -n lab3_star/scripts/rollback.sh
```
Результат: exit code 0 (`BASH_N_OK`). На хосте не было `shellcheck`.

5. Зафиксированные версии GitHub Actions:
`actions/checkout@v4`, `actions/setup-python@v5`, `docker/setup-buildx-action@v3`, `docker/login-action@v3`, `docker/build-push-action@v6`, `aquasecurity/trivy-action@v0.36.0`. Изначально был закреплён `v0.28.0`, но первый прогон в Actions упал: зависимость `aquasecurity/setup-trivy@v0.2.1` не нашлась. Обновили action до `v0.36.0`. Подробности в [отчёте по GitHub Actions](evidence-github.md).

## Прогон Docker после замеров lab2*

Вывод команд лежит в `lab3_star/raw/`, скрины в `lab3_star/screenshots/`. Скрипт `scripts/render_png.py` собрал скрины 01-05 из `raw/*.log`, а скрины 06-08 из выдержек с отметками времени в `raw/github/`.

### Сборка и размеры образов

```
BACKEND_IMAGE=lab3-star-backend:local FRONTEND_IMAGE=lab3-star-frontend:local \
  docker compose -p lab3_star -f lab3_star/docker-compose.yml build
```
Результат: exit code 0, `lab3-star-backend:local` и `lab3-star-frontend:local` собраны (`raw/01_build.log`).

| Образ | Размер |
|---|---|
| `lab3-star-backend:local` | 135 MB |
| `lab3-star-frontend:local` | 48.2 MB |
| `python:3.13-slim` (база) | 118 MB |
| `postgres:16-alpine` (база) | 307 MB |

Лог: `raw/02_images.log`, скрин `screenshots/05_local_images.png`.

### Запуск стека и ответы API

```
BACKEND_IMAGE=lab3-star-backend:local FRONTEND_IMAGE=lab3-star-frontend:local \
  docker compose -p lab3_star -f lab3_star/docker-compose.yml up -d --no-build --wait --wait-timeout 180
```
Результат: exit code 0; все три контейнера `Healthy`: `lab3_star-db-1`, `lab3_star-backend-1`, `lab3_star-frontend-1` (порт `0.0.0.0:18086->80/tcp`) — `raw/03_up.log`, `raw/04_ps.log`, скрин `screenshots/01_compose_ps_health.png`.

Запросы через фронт (порт 18086):
- `GET /api/health` → `200`, `{"database":"ok","status":"ok"}` (`raw/05_health.log`)
- `POST /api/notes` с `{"text":"локальная проверка lab3_star"}` → `201`, `{"id":1,"status":"ok",...}` (`raw/06_post_note.log`)
- `GET /api/notes` → `200`, заметка `id=1` присутствует (`raw/07_get_notes.log`)
- `HEAD /` (через `curl -I`) → `HTTP/1.1 200 OK`, `Server: nginx/1.27.5`, `Content-Type: text/html` (`raw/08_index_head.log`; прогон до обновления базового образа. В Actions Trivy нашёл 3 CRITICAL в Alpine 3.21.3 у `nginx:1.27-alpine`, затем ещё 1 CRITICAL (`brotli-libs`) в `nginx:1.29-alpine`. В итоге перешли на `nginx:1.29-alpine` с `apk upgrade --no-cache`)

Скрин `screenshots/02_curl_notes_and_frontend.png`.

### Локальный сценарий отката (good/bad)

В `deploy.sh` и `rollback.sh` параметр `SKIP_PULL=1` равнозначен `PULL_IMAGES=0`. Он позволяет использовать локальные образы. Их имена задаются через `BACKEND_REPO` и `FRONTEND_REPO`.

Локальные теги:
- `lab3-star-backend:good` / `lab3-star-frontend:good` — текущие рабочие образы;
- `lab3-star-backend:bad` — временная сборка через `scripts/build-local-bad-image.sh` (создаёт временный контекст в `mktemp -d` вне репозитория, подменяет в копии `app.py` ответ `/api/health` на 503 `simulated bad release`, собирает тег и удаляет контекст; основной `app.py` не меняется), healthcheck падает; `lab3-star-frontend:bad` — копия рабочего frontend-тега (`raw/09_build_bad.log`, `raw/10_local_tags.log`).

Запуск:
```
SKIP_PULL=1 BAD_WAIT_TIMEOUT=20 \
BACKEND_REPO=lab3-star-backend FRONTEND_REPO=lab3-star-frontend \
  bash lab3_star/scripts/rollback.sh good bad
```
Результат (exit code 0, `raw/11_rollback.log`):
- Шаг 1 (bad): `compose up --wait` вернул `1` (`Error dependency backend failed to start`), health через frontend — `000`; строка `BEFORE_ROLLBACK compose_up_rc=1 health_http_code=000 backend_running=yes`, `CONFIRMED: bad version is deployed but unhealthy (health_http_code=000, compose_up_rc=1)` (скрин `screenshots/03_rollback_before_bad.png`).
- Шаг 2 (target=good): образы переключены на `:good`, `up -d --no-build --wait` — все контейнеры `Healthy`; `GET /api/health` → 200 `{"database":"ok","status":"ok"}`, `POST` + `GET /api/notes` → новая заметка `rollback verification note` сохранена.
- Время отката: **`ROLLBACK_TIME=22.58s`** (на первом прогоне было `22.55s`). Замер начинается перед переключением на `target` и включает пересоздание контейнеров через `compose up --wait`, проверку `/api/health` и `/api/notes`, создание заметки и повторное чтение. Образы взяли из локального кэша (`raw/11_rollback.log`, скрин `screenshots/04_rollback_after_time.png`).

### Очистка

```
docker compose -p lab3_star -f lab3_star/docker-compose.yml down --remove-orphans
```
Результат: exit code 0, контейнеры и сети проекта удалены; том `lab3_star_pgdata` оставлен; порт 18086 свободен (`raw/12_down.log`). Чужие контейнеры и prune не затрагивались.

## Проверки после правок

- `scripts/rollback.sh`: при включённом pull ошибка `docker compose pull` для bad-образа завершает скрипт с кодом 1; перед bad-up проверяется наличие обоих образов (`docker image inspect`); если backend-контейнер не запущен — ошибка и выход, `CONFIRMED ... deployed but unhealthy` печатается только когда контейнер запущен, но health не 200. В локальном режиме `SKIP_PULL=1`/`PULL_IMAGES=0` поведение сохранено.
  - Проверка отсутствующего bad-образа в локальном режиме: `SKIP_PULL=1 ... rollback.sh good missing-bad-tag` → exit 1, `ERROR: bad version image is not available locally: lab3-star-backend:missing-bad-tag`, строки `CONFIRMED` нет (`raw/13_rollback_missing_bad.log`).
  - Повторный полный прогон `good`/`bad` после правок: успешен, `ROLLBACK_TIME=22.58s`, заметки сохраняются (`raw/11_rollback.log`, обновлённые скрины `03`/`04`).
- `scripts/deploy.sh`: при одновременных env `BACKEND_IMAGE`/`FRONTEND_IMAGE` и позиционном `TAG` проверяется суффикс `:<TAG>`, при расхождении — exit 2 (`raw/14_deploy_tag_mismatch.log`: `ERROR: BACKEND_IMAGE (lab3-star-backend:other) does not match positional tag 'good'`). Финальная строка: `DEPLOY_OK backend=<...> frontend=<...>`.
- `scripts/build-local-bad-image.sh`: необязательный короткий скрипт для локального bad-образа (временный контекст в `mktemp -d`, `trap`-очистка, основной `app.py` не трогается); проверен запуском — образ `lab3-star-backend:bad` собран.
- `app.py`: из ответов 503 убран `str(exc)`; исключение пишется в лог приложения (`app.logger.exception`), клиент получает `detail: "database unavailable"`; тест `test_health_db_unavailable` дополнен проверкой отсутствия деталей подключения.
- `.github/workflows/lab3-star.yml`: workflow-level `permissions: contents: read`; `packages: write` только у job `build-scan-push`, `packages: read` у `deploy-and-verify`; удалены неиспользуемые переменные (`IMAGE_OWNER`, `BACKEND_IMAGE_NAME`, `FRONTEND_IMAGE_NAME`, `REGISTRY`); имена образов заданы один раз в workflow-level `env` (`BACKEND_IMAGE`/`FRONTEND_IMAGE` с `${{ github.sha }}`) и наследуются job'ами; curl-проверки используют `${FRONTEND_PORT}` в обоих workflow.
- После правок статические проверки повторно пройдены: `python3 -m py_compile ...` (exit 0), `bash -n lab3_star/scripts/*.sh` (exit 0), `yaml.safe_load` обоих workflow (exit 0), `docker compose -p lab3_star config` с env (exit 0).

## Проверки в GitHub Actions

- На хосте не было `flake8` и `pytest`. Обе проверки прошли в джобе `lint-and-test` workflow `lab3-star.yml`.
- Trivy-скан, push в GHCR, работа самих workflow на `ubuntu-latest` и pull образов по SHA-тегам из GHCR проверили в GitHub Actions. Срабатывание Trivy, сломанный релиз и откат за 23,49 с описаны в [отчёте по GitHub Actions](evidence-github.md).

## Команды для повторной локальной Docker-проверки

Сборка образов (фиксированные локальные теги, без `latest`):

```bash
cd lab3_star
docker build -f Dockerfile -t lab3-star-backend:local .
docker build -f Dockerfile.frontend -t lab3-star-frontend:local .
```

Запуск стека с локальными образами (без pull из GHCR):

```bash
cd lab3_star
PULL_IMAGES=0 BACKEND_IMAGE=lab3-star-backend:local FRONTEND_IMAGE=lab3-star-frontend:local \
  bash scripts/deploy.sh
# либо вручную:
BACKEND_IMAGE=lab3-star-backend:local FRONTEND_IMAGE=lab3-star-frontend:local \
  docker compose -p lab3_star up -d --no-build --wait
```

Запросы к API через фронт (порт 18086):

```bash
curl -fsS http://localhost:18086/api/health
curl -fsS http://localhost:18086/api/notes
curl -fsS -X POST -H 'Content-Type: application/json' -d '{"text":"локальная проверка"}' http://localhost:18086/api/notes
curl -fsS http://localhost:18086/api/notes
```

Демо отката локально с локальными тегами (после `docker tag ... :good` и сборки `:bad`):

```bash
SKIP_PULL=1 BAD_WAIT_TIMEOUT=20 \
  BACKEND_REPO=lab3-star-backend FRONTEND_REPO=lab3-star-frontend \
  bash scripts/rollback.sh good bad
```

Остановка и очистка:

```bash
docker compose -p lab3_star -f lab3_star/docker-compose.yml down --remove-orphans
```

## Настройки стека и workflow

- Бэкенд: Flask (`flask==3.1.0`), `psycopg2-binary==2.9.12`, `python:3.13-slim`, non-root пользователь `appuser`, HEALTHCHECK на `/api/health` (проверка БД `SELECT 1`, 200/503 JSON).
- Фронтенд: `nginx:1.29-alpine` + `apk upgrade` (изначально был `1.27-alpine`; база и пакеты обновлены после CRITICAL от Trivy в старой Alpine), отдельный образ (`Dockerfile.frontend`), статика `index.html` + reverse proxy `/api` -> `backend:5000`; публикуется на `${FRONTEND_PORT:-18086}:80`.
- БД: `postgres:16-alpine`, healthcheck `pg_isready`, volume `pgdata`.
- Образы версионируются только SHA-тегами: `ghcr.io/pyatnichni-push/itmo-clouds-backend:<sha>` и `ghcr.io/pyatnichni-push/itmo-clouds-frontend:<sha>`; `latest` не используется.
- Workflow `lab3-star.yml`: `lint-and-test` -> `build-scan-push` (buildx + GHA cache scope `backend`/`frontend`, Trivy CRITICAL `exit-code: 1`, `ignore-unfixed: true`, push только после успешного скана) -> `deploy-and-verify` (pull + `up -d --no-build --wait`, curl, логи при падении, teardown).
- Workflow `lab3-star-rollback.yml`: `workflow_dispatch` с `target_tag` (обязательный) и `bad_tag` (опциональный); поднимает bad-версию, записывает результат проверки (`BEFORE_ROLLBACK ... health_http_code`), откатывает на target и печатает `ROLLBACK_TIME=...s`.
- Локальные настройки Postgres, как в lab2/lab3: `postgres/postgres/postgres`.
