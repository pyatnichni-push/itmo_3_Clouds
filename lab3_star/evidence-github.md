# Lab 3* — живые прогоны в GitHub Actions (ubuntu-latest)

Дата прогонов: 2026-12-24. Репозиторий: `pyatnichni-push/itmo_3_Clouds`.
Runner: GitHub-hosted `ubuntu-latest` (в логах — Ubuntu 26.04.1, образ `ubuntu-26.04`).
Registry: GHCR, `ghcr.io/pyatnichni-push/itmo-clouds-backend` и `ghcr.io/pyatnichni-push/itmo-clouds-frontend`.

Сырые выдержки из логов Actions лежат в `raw/github/` (полные логи доступны по ссылкам на запуски), скрины — в `screenshots/06`–`08`. Они собраны `scripts/render_png.py` из timestamped-выдержек `raw/github/06_rollback_log_excerpt.txt`, `07_bad_release_log_excerpt.txt`, `08a_setup_trivy_log_excerpt.txt`, `08b_trivy_127_log_excerpt.txt`, `08c_trivy_129_log_excerpt.txt` (строки получены из логов `gh run view --log | grep ... | cut -f3-`).

## Сводка запусков

| Run | Ветка / коммит | Результат | Что произошло |
|---|---|---|---|
| [51659825067](https://github.com/pyatnichni-push/itmo_3_Clouds/actions/runs/51659825067) | `lab3-star-demo` / `16313c03` | failure | `lint-and-test` ок; `build-scan-push` упал: `trivy-action@v0.28.0` ссылался на несуществующий `aquasecurity/setup-trivy@v0.2.1`. Обновил `trivy-action` до `v0.36.0` (`cf696e3`). |
| [51660058822](https://github.com/pyatnichni-push/itmo_3_Clouds/actions/runs/51660058822) | `lab3-star-demo` / `cf696e30` | failure | Trivy нашёл 3 CRITICAL во frontend-образе на `nginx:1.27-alpine` (Alpine 3.21.3): `brotli-libs` CVE-2026-111497, `libcrypto3` и `libssl3` CVE-2026-31789. Push не выполнялся, `deploy-and-verify` skipped. |
| [51660660052](https://github.com/pyatnichni-push/itmo_3_Clouds/actions/runs/51660660052) | `lab3-star-demo` / `00add61d` | failure | Перешёл на `nginx:1.29-alpine` (Alpine 3.23.4), но Trivy нашёл 1 CRITICAL: `brotli-libs` CVE-2026-111497 (1.2.0-r0 → 1.2.1-r0). Добавил `apk upgrade --no-cache` (`0493e7b6`). |
| [51660908036](https://github.com/pyatnichni-push/itmo_3_Clouds/actions/runs/51660908036) | `lab3-star-demo` / `0493e7b6` | success | Полный зелёный прогон: lint/test → build/scan/push SHA-тегов → deploy и live curl. |
| [51661807970](https://github.com/pyatnichni-push/itmo_3_Clouds/actions/runs/51661807970) | `main` / `0493e7b6` | success | Хороший релиз на `main`: все три job зелёные. |
| [51661408253](https://github.com/pyatnichni-push/itmo_3_Clouds/actions/runs/51661408253) | `lab3-star-demo` / `cbb49a77` | failure | Сломанный `DB_HOST=wrong-db` в compose: build/scan/push прошли, деплой упал на `backend is unhealthy`. |
| [51662276041](https://github.com/pyatnichni-push/itmo_3_Clouds/actions/runs/51662276041) | `lab3-star-demo` / `2f75a333` | failure | Сломанный health-запрос в образе (`SELECT 1 FROM missing_health_table;`): lint/test, build, Trivy и push прошли, упал `deploy-and-verify`. Образы с тегом `2f75a333…` опубликованы в GHCR. |
| [51662782595](https://github.com/pyatnichni-push/itmo_3_Clouds/actions/runs/51662782595) | `main` / `workflow_dispatch` | success | Финальное демо отката: `bad_tag=2f75a333…` → health 503 и unhealthy backend, затем `target_tag=0493e7b6…` → health 200, заметка сохраняется, `ROLLBACK_TIME=23.49s`. |
| [51661831228](https://github.com/pyatnichni-push/itmo_3_Clouds/actions/runs/51661831228) | `main` / `workflow_dispatch` | success | Первая попытка отката с `bad_tag=cbb49a77…`: образ сам по себе здоров, скрипт честно напечатал `WARN: bad version unexpectedly healthy; rolling back anyway` (см. ниже). |

Демо-коммиты `cbb49a77` и `2f75a333` остались только в ветке `lab3-star-demo` и в `main` не мержились. `main` содержит хороший коммит `0493e7b6`.

## Security gate: Trivy реально остановил сборку

Первый запуск упал на резолве `aquasecurity/setup-trivy@v0.2.1` внутри `trivy-action@v0.28.0`:

```text
##[error]Unable to resolve action `aquasecurity/setup-trivy@v0.2.1`, unable to find version `v0.2.1`
```

После обновления до `trivy-action@v0.36.0` сканирование пошло, и гейт сработал по делу. Frontend на `nginx:1.27-alpine` (Alpine 3.21.3):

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

В обоих случаях job `build-scan-push` завершился с exit code 1 до логина и пуша: `deploy-and-verify` пропущен, в GHCR ничего не уехало. После добавления `RUN apk update && apk upgrade --no-cache` в `Dockerfile.frontend` оба скана (backend и frontend) прошли, и только тогда образы были запушены. Сырые выдержки: `raw/github/01_trivy_gate_and_actions_fix.txt`, скрин `screenshots/08_github_trivy_gate.png`.

## Хороший релиз на main (`0493e7b6`)

Run [51661807970](https://github.com/pyatnichni-push/itmo_3_Clouds/actions/runs/51661807970):

| Job | Результат | Время |
|---|---|---|
| `lint-and-test` | success | 15 с |
| `build-scan-push` | success | 1 мин 20 с |
| `deploy-and-verify` | success | 45 с |

Образы собраны с GHA-кэшем, просканированы Trivy и запушены только с SHA-тегами (без `latest`):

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

Шаг `Live API check through frontend` дополнительно создал вторую заметку (`id=2`, `workflow live check`) и прочитал обе. После проверки стек останавливается шагом `Tear down stack`. Сырые выдержки: `raw/github/02_good_release_main.txt`.

## Осознанно сломанный релиз

Первый вариант «поломки» — `cbb49a77` (`DB_HOST: wrong-db` в compose демо-ветки): lint/test, build, Trivy и push прошли, а `deploy-and-verify` упал:

```text
Container lab3_star-backend-1 Error dependency backend failed to start
dependency failed to start: container lab3_star-backend-1 is unhealthy
##[error]Process completed with exit code 1.
```

Но в образе приложение было рабочим: при откате workflow берёт `docker-compose.yml` из `main`, где `DB_HOST: db`, поэтому контейнер с «плохим» образом поднялся здоровым. Это честно видно в первой попытке отката:

```text
BEFORE_ROLLBACK compose_up_rc=0 health_http_code=200 backend_running=yes
WARN: bad version unexpectedly healthy; rolling back anyway
ROLLBACK_TIME=23.03s
```

Поэтому для финального демо я сломал сам образ: в `app.py` health-запрос заменён на `SELECT 1 FROM missing_health_table;` (коммит `2f75a333`, ветка `lab3-star-demo`). Юнит-тесты используют мок курсора и такую ошибку SQL не ловят, поэтому конвейер снова прошёл `lint-and-test`, сборку, Trivy и push:

```text
lint-and-test: success
build-scan-push: success
deploy-and-verify: failure
Pushed ghcr.io/...-backend:2f75a333a0eca34ac8ad70c741636c5883373f97
Pushed ghcr.io/...-frontend:2f75a333a0eca34ac8ad70c741636c5883373f97
```

В run [51662276041](https://github.com/pyatnichni-push/itmo_3_Clouds/actions/runs/51662276041) деплой ожидаемо упал на нездоровом backend; шаг `Live API check through frontend` не выполнялся, стек был убран. Сырая выдержка: `raw/github/03_bad_release_demo.txt`, скрин `screenshots/07_github_bad_release_failed_deploy.png`.

Отдельно отмечу: в демо-ветке остался и `DB_HOST: wrong-db` из предыдущего коммита, поэтому в логах упавшего деплоя видна ошибка резолва `wrong-db`. Для демонстрации отката это не помешало: workflow отката запускается на `main` с правильным compose, и там сломанный health-запрос образа `2f75a333` даёт честный 503 (ниже).

## Финальное демо отката одной джобой

Ручной запуск `lab3-star-rollback.yml` на `main` ([run 51662782595](https://github.com/pyatnichni-push/itmo_3_Clouds/actions/runs/51662782595)):

- `target_tag=0493e7b6bd396942344e4d10460612f179bae768` (хороший SHA);
- `bad_tag=2f75a333a0eca34ac8ad70c741636c5883373f97` (сломанный SHA).

Job `rollback` завершился успешно за 2 мин 5 с. Реальный вывод скрипта:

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

Шаг `Post-rollback live API check` независимо от скрипта снова дёрнул `/api/health` и `/api/notes` через frontend и напечатал `ROLLBACK_LIVE_CHECK_OK`. Время `23.49s` — это таймер внутри `rollback.sh` от переключения на `target` до завершения `compose up --wait`, проверки health/notes, POST и повторного GET; на GitHub-раннере он включает реальный `docker compose pull` обоих target-образов из GHCR (в локальном прогоне с `SKIP_PULL=1` было `22.58s`). Сырые выдержки: `raw/github/04_rollback_demo.txt`, скрин `screenshots/06_github_rollback_bad_to_good.png`.

## Ограничения и честные оговорки

- `deploy-and-verify` и `rollback` поднимают стек на самом GitHub-hosted runner'е (порт `18086`), проверяют его curl'ом и затем делают `down`. Это не удалённый прод-сервер, а воспроизводимый деплой на эфемерном runner'е — как и требуется в лабе.
- Секретов в репозитории и workflow нет: используется `GITHUB_TOKEN` (`packages: write` только у `build-scan-push`, `packages: read` у `deploy-and-verify`/`rollback`), dev-пароли Postgres захардкожены только для локального стенда.
- Пакеты GHCR созданы тем же `GITHUB_TOKEN`; их теги подтверждаются логами push'а (выше). Через API список версий пакета не смотрел — токену `gh` не хватает scope `read:packages`.
- Зелёный прогон `main` после добавления этого файла и READMEs будет отдельным запуском; на момент записи evidence финальный зелёный run на `0493e7b6` — [51661807970](https://github.com/pyatnichni-push/itmo_3_Clouds/actions/runs/51661807970).
