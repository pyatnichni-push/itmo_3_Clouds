# Лабораторная работа №3*. Версионирование образов, деплой и откат

## Что нужно было сделать

Собрать CI/CD, в котором каждая версия приложения — это конкретный SHA-коммит, а не безымянный `latest`: образы собираются и пушатся в реестр, проверяются сканером, деплоятся на GitHub-hosted runner, а если релиз оказался битым — откатываются одной джобой или командой с замером времени. И всё это должно быть не на словах, а с живым сломанным релизом и реальным откатом.

## Что я собрал

Взял наш стек с заметками и разложил его на три сервиса в `lab3_star/`:

- **backend** — Flask-приложение (`flask==3.1.0`, `psycopg2-binary==2.9.12`) на `python:3.13-slim`, запускается не от root (`appuser`). Есть `/api/health` с реальным `SELECT 1` в Postgres (200/503 JSON) и `/api/notes` с `GET`/`POST` и валидацией.
- **db** — `postgres:16-alpine` с healthcheck `pg_isready` и именованным томом `pgdata`.
- **frontend** — отдельный образ `nginx:1.29-alpine`, отдаёт статику и проксирует `/api` на `backend:5000`. Снаружи торчит на `18086`.

Compose-проект называется `lab3_star`, у сервисов есть healthcheck’и, `depends_on: service_healthy`, `restart: unless-stopped` и отдельные сети. Старый `lab3/` я не трогал.

Образы версионируются только SHA-тегами:

```text
ghcr.io/pyatnichni-push/itmo-clouds-backend:<github.sha>
ghcr.io/pyatnichni-push/itmo-clouds-frontend:<github.sha>
```

Никакого `latest` в пайплайне нет.

### Два workflow

**`.github/workflows/lab3-star.yml`** — основной конвейер, запускается на push в `main`/`lab3-star-demo` по путям `lab3_star/**` и вручную:

1. `lint-and-test` — `flake8` и `pytest` (зависимости ставятся явно, `PYTHONPATH=lab3_star`).
2. `build-scan-push` — сборка backend и frontend через Buildx с GHA-кэшем (`scope=backend`/`frontend`), Trivy-скан обоих локально загруженных образов с `exit-code: 1` на `CRITICAL`, и только после успешного скана — логин в GHCR и push SHA-тегов. `packages: write` выдан только этому job’у.
3. `deploy-and-verify` — тянет образы по SHA из GHCR, поднимает стек через `scripts/deploy.sh` (`docker compose up -d --no-build --wait`), дёргает живой API через frontend, печатает логи при падении и в конце убирает контейнеры.

**`.github/workflows/lab3-star-rollback.yml`** — ручной `workflow_dispatch` с двумя входами: обязательным `target_tag` (хороший SHA) и опциональным `bad_tag` (сломанный SHA для демо). Он логинится в GHCR, запускает `scripts/rollback.sh`, затем независимо проверяет живой API через frontend. Запускается на `ubuntu-latest`, без self-hosted.

## Локальная проверка

Сначала прогнал статику: `py_compile`, парсинг YAML обоих workflow, `docker compose -p lab3_star config`, `bash -n` скриптов — всё зелёное.

Потом собрал и поднял стек локально:

```bash
BACKEND_IMAGE=lab3-star-backend:local FRONTEND_IMAGE=lab3-star-frontend:local \
  docker compose -p lab3_star -f lab3_star/docker-compose.yml build
```

Образы получились такие:

| Образ | Размер |
|---|---|
| `lab3-star-backend:local` | 135 MB |
| `lab3-star-frontend:local` | 48.2 MB |
| `python:3.13-slim` (база) | 118 MB |
| `postgres:16-alpine` (база) | 307 MB |

![Локальные образы](screenshots/05_local_images.png)

После `up -d --no-build --wait` все три контейнера стали `Healthy`, а через frontend прошли живые запросы:

```text
GET  /api/health -> 200 {"database":"ok","status":"ok"}
POST /api/notes  -> 201 {"id":1,"status":"ok","text":"локальная проверка lab3_star"}
GET  /api/notes  -> 200 [{"id":1,"text":"локальная проверка lab3_star"}]
HEAD /           -> HTTP/1.1 200 OK (nginx)
```

![Контейнеры и healthcheck](screenshots/01_compose_ps_health.png)
![Живые запросы к API и фронту](screenshots/02_curl_notes_and_frontend.png)

Локальный откат я проверял с тегами `good`/`bad` и `SKIP_PULL=1`, чтобы не ходить в GHCR:

```bash
SKIP_PULL=1 BAD_WAIT_TIMEOUT=20 \
  BACKEND_REPO=lab3-star-backend FRONTEND_REPO=lab3-star-frontend \
  bash lab3_star/scripts/rollback.sh good bad
```

Плохой образ отвечал 503 на healthcheck, поэтому `compose up --wait` падал, а скрипт честно печатал:

```text
BEFORE_ROLLBACK compose_up_rc=1 health_http_code=000 backend_running=yes
CONFIRMED: bad version is deployed but unhealthy (health_http_code=000, compose_up_rc=1)
```

После переключения на `good` все контейнеры снова стали `Healthy`, health вернул 200, а тестовая заметка сохранилась. Локальный `ROLLBACK_TIME=22.58s` (таймер стартует перед переключением на target и останавливается после `compose up --wait`, проверки health/notes и POST/GET заметки).

![До отката: плохая версия](screenshots/03_rollback_before_bad.png)
![После отката: здоровый стек и время](screenshots/04_rollback_after_time.png)

## Что пошло не так в GitHub Actions (и это было полезно)

Первый блин вышел комом: `trivy-action@v0.28.0` внутри себя ссылался на несуществующий `aquasecurity/setup-trivy@v0.2.1`, и job `build-scan-push` упал ещё до сборки:

```text
##[error]Unable to resolve action `aquasecurity/setup-trivy@v0.2.1`, unable to find version `v0.2.1`
```

Обновил `trivy-action` до `v0.36.0` — и тут же выяснилось, что Trivy не зря ест свой хлеб. Frontend на `nginx:1.27-alpine` (Alpine 3.21.3) получил **3 CRITICAL**:

```text
Total: 3 (CRITICAL: 3)
brotli-libs        CVE-2026-111497  CRITICAL  1.1.0-r2 → 1.1.1-r0
libcrypto3         CVE-2026-31789   CRITICAL  3.3.3-r0 → 3.3.7-r0
libssl3            (та же CVE-2026-31789 в таблице Trivy)
```

Пуш при этом не выполнялся, `deploy-and-verify` был пропущен — гейт сработал ровно так, как задумано. Перешёл на `nginx:1.29-alpine` (Alpine 3.23.4), но там остался ещё один CRITICAL:

```text
Total: 1 (CRITICAL: 1)
brotli-libs  CVE-2026-111497  CRITICAL  1.2.0-r0 → 1.2.1-r0
```

Пришлось добавить в `Dockerfile.frontend` обновление пакетов:

```dockerfile
RUN apk update && apk upgrade --no-cache && rm -rf /var/cache/apk/*
```

После этого оба скана стали чистыми, и пошёл зелёный прогон. На `main` с коммитом `0493e7b6bd396942344e4d10460612f179bae768` ([run 51661807970](https://github.com/pyatnichni-push/itmo_3_Clouds/actions/runs/51661807970)):

| Job | Результат | Время |
|---|---|---|
| `lint-and-test` | success | 15 с |
| `build-scan-push` | success | 1 мин 20 с |
| `deploy-and-verify` | success | 45 с |

В GHCR уехали только SHA-теги:

```text
Pushed ghcr.io/pyatnichni-push/itmo-clouds-backend:0493e7b6bd396942344e4d10460612f179bae768
   and ghcr.io/pyatnichni-push/itmo-clouds-frontend:0493e7b6bd396942344e4d10460612f179bae768
backend  digest: sha256:fa8c7532cd952cfabf54f9ff5693af698eebe4e80fb2f1b19c713a5c61ab0848
frontend digest: sha256:becb51777bf5f965b466574760108ef7e082196dd0cff6da17cadd17acd1797e
```

А деплой на runner’е поднял стек и проверил его через frontend:

```text
GET  /api/health -> {"database":"ok","status":"ok"}
POST /api/notes  -> {"id":1,"status":"ok","text":"deploy verification note"}
GET  /api/notes  -> [{"id":1,"text":"deploy verification note"}]
DEPLOY_OK backend=ghcr.io/...-backend:0493e7b6... frontend=ghcr.io/...-frontend:0493e7b6...
```

![Trivy-гейт реально остановил сборку](screenshots/08_github_trivy_gate.png)

## Осознанно сломанный релиз и откат

Тут я наступил на грабли, о которых стоит рассказать честно. Сначала я сломал в демо-ветке `lab3-star-demo` только `DB_HOST: wrong-db` в compose (коммит `cbb49a77`). CI ожидаемо упал на деплое (`dependency failed to start: container lab3_star-backend-1 is unhealthy`), но когда я запустил откат с `bad_tag=cbb49a77`, скрипт напечатал:

```text
BEFORE_ROLLBACK compose_up_rc=0 health_http_code=200 backend_running=yes
WARN: bad version unexpectedly healthy; rolling back anyway
ROLLBACK_TIME=23.03s
```

Почему? Потому что workflow отката запускается на `main`, а там в compose `DB_HOST: db`. Образ сам по себе был рабочим, ломался только compose из демо-ветки. Для отката нужен образ, который сломан внутри себя.

Поэтому я сделал второй демо-коммит `2f75a333a0eca34ac8ad70c741636c5883373f97`: в `app.py` health-запрос стал `SELECT 1 FROM missing_health_table;`. Юнит-тесты на моках такую ошибку SQL не видят, поэтому конвейер снова прошёл `lint-and-test`, сборку, Trivy и push, а на деплое backend ожидаемо стал `unhealthy`:

```text
lint-and-test: success
build-scan-push: success
deploy-and-verify: failure
Pushed ghcr.io/...-backend:2f75a333a0eca34ac8ad70c741636c5883373f97
Pushed ghcr.io/...-frontend:2f75a333a0eca34ac8ad70c741636c5883373f97
```

([run 51662276041](https://github.com/pyatnichni-push/itmo_3_Clouds/actions/runs/51662276041), `Live API check` пропущен, стек убран.)

![Сломанный релиз: сборка и скан прошли, деплой упал](screenshots/07_github_bad_release_failed_deploy.png)

Теперь финальное демо отката одной джобой — `workflow_dispatch` на `main` ([run 51662782595](https://github.com/pyatnichni-push/itmo_3_Clouds/actions/runs/51662782595)):

```bash
gh workflow run lab3-star-rollback.yml --repo pyatnichni-push/itmo_3_Clouds --ref main \
  -f target_tag=0493e7b6bd396942344e4d10460612f179bae768 \
  -f bad_tag=2f75a333a0eca34ac8ad70c741636c5883373f97
```

Job `rollback` занял 2 мин 5 с и прошёл успешно. Сначала скрипт поднял плохую версию и зафиксировал её нездоровье:

```text
=== Step 1/2: deploying BAD version 2f75a333a0eca34ac8ad70c741636c5883373f97 ===
container lab3_star-backend-1 is unhealthy
BEFORE_ROLLBACK compose_up_rc=1 health_http_code=503 backend_running=yes
lab3_star-backend-1 ... 2f75a333...  Up About a minute (unhealthy)
CONFIRMED: bad version is deployed but unhealthy (health_http_code=503, compose_up_rc=1)
```

Потом переключился на хороший SHA и вернул всё на место:

```text
=== Step 2/2: rolling back to target 0493e7b6bd396942344e4d10460612f179bae768 ===
--- POST-ROLLBACK GET /api/health ---
{"database":"ok","status":"ok"}
--- POST-ROLLBACK GET /api/notes ---
[{"id":1,"text":"rollback verification note"}]
ROLLBACK_OK target_tag=0493e7b6bd396942344e4d10460612f179bae768 bad_tag=2f75a333a0eca34ac8ad70c741636c5883373f97
ROLLBACK_TIME=23.49s
```

Отдельный шаг `Post-rollback live API check` ещё раз дёрнул `/api/health` и `/api/notes` через frontend и напечатал `ROLLBACK_LIVE_CHECK_OK`. Здесь `23.49s` — это честный таймер от переключения на target до конца проверок, включая реальный `docker compose pull` обоих target-образов из GHCR, пересоздание контейнеров, ожидание health и проверку сохранения заметки. Локально с `SKIP_PULL=1` было `22.58s`.

![GitHub Actions: откат с 503 на 200](screenshots/06_github_rollback_bad_to_good.png)

Демо-коммиты `cbb49a77` и `2f75a333` так и остались в ветке `lab3-star-demo`, в `main` я их не мержил — там лежит зелёный `0493e7b6`.

## Ограничения и что бы я поправил для прода

- Деплой идёт на эфемерном GitHub-hosted runner’е: workflow поднимает стек на порту `18086`, проверяет curl’ом и тут же делает `down`. Это воспроизводимый деплой в CI, а не удалённый прод-сервер.
- Пароль Postgres (`postgres`/`postgres`) — это dev-дефолт для локального стенда; для прода его нужно вынести в secrets или отдельный секрет-стор.
- Для настоящего прода ещё понадобились бы внешний сервер/self-hosted runner, TLS, нормальный reverse proxy и мониторинг. Для лабы же главное — версионированные SHA-образы, настоящий security-gate, воспроизводимый деплой и откат одной кнопкой с замером времени — работает.

Полные сырые логи и выдержки из GitHub Actions лежат в `lab3_star/evidence-local.md`, `lab3_star/evidence-github.md`, `lab3_star/raw/`, `lab3_star/raw/github/` и `lab3_star/screenshots/`.
