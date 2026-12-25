# Лаба 3*. Прогоны в GitHub Actions

Дата прогонов: 2026-12-24. Репозиторий: `pyatnichni-push/itmo_3_Clouds`.
Runner: GitHub-hosted `ubuntu-latest` (Ubuntu 26.04.1, образ `ubuntu-26.04` по логам).
Реестр GHCR: `ghcr.io/pyatnichni-push/itmo-clouds-backend` и `ghcr.io/pyatnichni-push/itmo-clouds-frontend`.

Выдержки из логов лежат в `raw/github/`, полные логи доступны по ссылкам на запуски. Скрины 06-08 в `screenshots/` собрали через `scripts/render_png.py` из выдержек с отметками времени `raw/github/06_rollback_log_excerpt.txt`, `07_bad_release_log_excerpt.txt`, `08a_setup_trivy_log_excerpt.txt`, `08b_trivy_127_log_excerpt.txt`, `08c_trivy_129_log_excerpt.txt` (строки получены из логов `gh run view --log | grep ... | cut -f3-`).

## Сводка запусков

| Run | Ветка / коммит | Результат | Что произошло |
|---|---|---|---|
| [51659825067](https://github.com/pyatnichni-push/itmo_3_Clouds/actions/runs/51659825067) | `lab3-star-demo` / `16313c03` | failure | `lint-and-test` прошёл, `build-scan-push` упал: `trivy-action@v0.28.0` ссылался на несуществующий `aquasecurity/setup-trivy@v0.2.1`. Обновили `trivy-action` до `v0.36.0` (`cf696e3`). |
| [51660058822](https://github.com/pyatnichni-push/itmo_3_Clouds/actions/runs/51660058822) | `lab3-star-demo` / `cf696e30` | failure | Trivy нашёл 3 CRITICAL во frontend-образе на `nginx:1.27-alpine` (Alpine 3.21.3): `brotli-libs` CVE-2026-111497, `libcrypto3` и `libssl3` CVE-2026-31789. Push не выполнялся, `deploy-and-verify` skipped. |
| [51660660052](https://github.com/pyatnichni-push/itmo_3_Clouds/actions/runs/51660660052) | `lab3-star-demo` / `00add61d` | failure | Перешли на `nginx:1.29-alpine` (Alpine 3.23.4), но Trivy нашёл 1 CRITICAL: `brotli-libs` CVE-2026-111497 (1.2.0-r0 → 1.2.1-r0). Добавили `apk upgrade --no-cache` (`0493e7b6`). |
| [51660908036](https://github.com/pyatnichni-push/itmo_3_Clouds/actions/runs/51660908036) | `lab3-star-demo` / `0493e7b6` | success | Прошли тесты, сборка, сканирование, публикация SHA-тегов, деплой и проверка API через curl. |
| [51661807970](https://github.com/pyatnichni-push/itmo_3_Clouds/actions/runs/51661807970) | `main` / `0493e7b6` | success | Все три джобы на `main` прошли. |
| [51661408253](https://github.com/pyatnichni-push/itmo_3_Clouds/actions/runs/51661408253) | `lab3-star-demo` / `cbb49a77` | failure | Сломанный `DB_HOST=wrong-db` в compose: build/scan/push прошли, деплой упал на `backend is unhealthy`. |
| [51662276041](https://github.com/pyatnichni-push/itmo_3_Clouds/actions/runs/51662276041) | `lab3-star-demo` / `2f75a333` | failure | Сломанный health-запрос в образе (`SELECT 1 FROM missing_health_table;`): lint/test, build, Trivy и push прошли, упал `deploy-and-verify`. Образы с тегом `2f75a333…` опубликованы в GHCR. |
| [51662782595](https://github.com/pyatnichni-push/itmo_3_Clouds/actions/runs/51662782595) | `main` / `workflow_dispatch` | success | Финальное демо отката: `bad_tag=2f75a333…` → health 503 и unhealthy backend, затем `target_tag=0493e7b6…` → health 200, заметка сохраняется, `ROLLBACK_TIME=23.49s`. |
| [51661831228](https://github.com/pyatnichni-push/itmo_3_Clouds/actions/runs/51661831228) | `main` / `workflow_dispatch` | success | Первая попытка отката с `bad_tag=cbb49a77…`: образ сам по себе здоров, скрипт вывел `WARN: bad version unexpectedly healthy; rolling back anyway` (см. ниже). |

Демо-коммиты `cbb49a77` и `2f75a333` остались только в ветке `lab3-star-demo` и в `main` не мержились. `main` содержит хороший коммит `0493e7b6`.

## Как Trivy остановил публикацию

Первый запуск упал, потому что Actions не нашёл `aquasecurity/setup-trivy@v0.2.1` внутри `trivy-action@v0.28.0`:

```text
##[error]Unable to resolve action `aquasecurity/setup-trivy@v0.2.1`, unable to find version `v0.2.1`
```

После обновления до `trivy-action@v0.36.0` Trivy запустился и нашёл три критические уязвимости во фронтенде на `nginx:1.27-alpine` (Alpine 3.21.3).

```text
Total: 3 (CRITICAL: 3)
brotli-libs        CVE-2026-111497  CRITICAL  1.1.0-r2 → 1.1.1-r0
libcrypto3         CVE-2026-31789   CRITICAL  3.3.3-r0 → 3.3.7-r0
libssl3            (та же CVE-2026-31789 в таблице Trivy)
```

После перехода на `nginx:1.29-alpine` (Alpine 3.23.4) остался один CRITICAL:

```text
Total: 1 (CRITICAL: 1)
brotli-libs  CVE-2026-111497  CRITICAL  1.2.0-r0 → 1.2.1-r0
```

В обоих случаях job `build-scan-push` завершился с exit code 1 до входа в GHCR и публикации. Джоба `deploy-and-verify` была пропущена. После добавления `RUN apk update && apk upgrade --no-cache` в `Dockerfile.frontend` оба скана (backend и frontend) прошли, и образы опубликовали. Выдержки из логов: `raw/github/01_trivy_gate_and_actions_fix.txt`, скрин `screenshots/08_github_trivy_gate.png`.

## Успешный релиз на main (`0493e7b6`)

Run [51661807970](https://github.com/pyatnichni-push/itmo_3_Clouds/actions/runs/51661807970):

| Job | Результат | Время |
|---|---|---|
| `lint-and-test` | success | 15 с |
| `build-scan-push` | success | 1 мин 20 с |
| `deploy-and-verify` | success | 45 с |

Образы собраны с GHA-кэшем, просканированы Trivy и запушены с SHA-тегами:

```text
Pushed ghcr.io/pyatnichni-push/itmo-clouds-backend:0493e7b6bd396942344e4d10460612f179bae768
   and ghcr.io/pyatnichni-push/itmo-clouds-frontend:0493e7b6bd396942344e4d10460612f179bae768
backend  digest: sha256:fa8c7532cd952cfabf54f9ff5693af698eebe4e80fb2f1b19c713a5c61ab0848
frontend digest: sha256:becb51777bf5f965b466574760108ef7e082196dd0cff6da17cadd17acd1797e
```

Деплой на runner'е поднял `lab3_star` (проект compose `lab3_star`, порт `18086`) из GHCR по SHA-тегам и проверил API через frontend:

```text
GET  /api/health -> {"database":"ok","status":"ok"}
POST /api/notes  -> {"id":1,"status":"ok","text":"deploy verification note"}
GET  /api/notes  -> [{"id":1,"text":"deploy verification note"}]
DEPLOY_OK backend=ghcr.io/...-backend:0493e7b6... frontend=ghcr.io/...-frontend:0493e7b6...
```

Шаг `Live API check through frontend` дополнительно создал вторую заметку (`id=2`, `workflow live check`) и прочитал обе. После проверки стек останавливается шагом `Tear down stack`. Выдержки из логов: `raw/github/02_good_release_main.txt`.

## Сломанный релиз

В коммите `cbb49a77` указали `DB_HOST: wrong-db` в Compose демо-ветки. Тесты, сборка, сканирование и публикация прошли, а `deploy-and-verify` упал.

```text
Container lab3_star-backend-1 Error dependency backend failed to start
dependency failed to start: container lab3_star-backend-1 is unhealthy
##[error]Process completed with exit code 1.
```

При первом откате workflow взял `docker-compose.yml` из `main`, где указан `DB_HOST: db`. Контейнер поднялся, проверка вернула 200.

```text
BEFORE_ROLLBACK compose_up_rc=0 health_http_code=200 backend_running=yes
WARN: bad version unexpectedly healthy; rolling back anyway
ROLLBACK_TIME=23.03s
```

Для второго прогона заменили запрос проверки в `app.py` на `SELECT 1 FROM missing_health_table;` (коммит `2f75a333`, ветка `lab3-star-demo`). Юнит-тесты используют мок курсора и такую ошибку SQL не ловят, поэтому конвейер снова прошёл `lint-and-test`, сборку, Trivy и push:

```text
lint-and-test: success
build-scan-push: success
deploy-and-verify: failure
Pushed ghcr.io/...-backend:2f75a333a0eca34ac8ad70c741636c5883373f97
Pushed ghcr.io/...-frontend:2f75a333a0eca34ac8ad70c741636c5883373f97
```

В run [51662276041](https://github.com/pyatnichni-push/itmo_3_Clouds/actions/runs/51662276041) деплой упал на healthcheck бэкенда. Шаг `Live API check through frontend` пропустился, стек убрали. Выдержка из лога: `raw/github/03_bad_release_demo.txt`, скрин `screenshots/07_github_bad_release_failed_deploy.png`.

В демо-ветке сохранился `DB_HOST: wrong-db`, поэтому в логах деплоя есть ошибка разрешения имени `wrong-db`. Откат запустили на `main` с правильным адресом базы. Там образ `2f75a333` вернул 503 из-за SQL-запроса.

## Откат одной джобой

Ручной запуск `lab3-star-rollback.yml` на `main` ([run 51662782595](https://github.com/pyatnichni-push/itmo_3_Clouds/actions/runs/51662782595)):

- `target_tag=0493e7b6bd396942344e4d10460612f179bae768` (хороший SHA);
- `bad_tag=2f75a333a0eca34ac8ad70c741636c5883373f97` (сломанный SHA).

Джоба `rollback` прошла за 2 мин 5 с. Вывод скрипта:

```text
=== Step 1/2: deploying BAD version 2f75a333a0eca34ac8ad70c741636c5883373f97 ===
container lab3_star-backend-1 is unhealthy
BEFORE_ROLLBACK compose_up_rc=1 health_http_code=503 backend_running=yes
lab3_star-backend-1 ... 2f75a333...  Up About a minute (unhealthy)
CONFIRMED: bad version is deployed but unhealthy (health_http_code=503, compose_up_rc=1)
=== Step 2/2: rolling back to target 0493e7b6bd396942344e4d10460612f179bae768 ===
--- POST-ROLLBACK GET /api/health ---
{"database":"ok","status":"ok"}
--- POST-ROLLBACK GET /api/notes ---
[{"id":1,"text":"rollback verification note"}]
ROLLBACK_OK target_tag=0493e7b6bd396942344e4d10460612f179bae768 bad_tag=2f75a333a0eca34ac8ad70c741636c5883373f97
ROLLBACK_TIME=23.49s
```

Шаг `Post-rollback live API check` отдельно проверил `/api/health` и `/api/notes` через frontend и напечатал `ROLLBACK_LIVE_CHECK_OK`. Скрипт замерил `23.49s` от переключения на `target` до конца проверок. Время включает `docker compose pull` обоих образов из GHCR, `compose up --wait`, проверку health и чтение, создание и повторное чтение заметок. Локально с `SKIP_PULL=1` вышло `22.58s`. Выдержки из логов: `raw/github/04_rollback_demo.txt`, скрин `screenshots/06_github_rollback_bad_to_good.png`.

## Окружение и доступ к GHCR

- `deploy-and-verify` и `rollback` поднимают стек на временном GitHub-hosted runner (порт `18086`), проверяют через curl и затем останавливают через `docker compose down`.
- Для GHCR используется `GITHUB_TOKEN`. У `build-scan-push` есть `packages: write`, у `deploy-and-verify` и `rollback` есть `packages: read`. В Compose заданы пароли Postgres для тестового стенда.
- Пакеты GHCR создали через тот же `GITHUB_TOKEN`. Теги видны в логах публикации. Список версий через API не сверяли: у токена `gh` нет `read:packages`.
