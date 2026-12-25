# Лабораторная работа №2 со звёздочкой. Самовосстанавливающийся compose-стек и эксперименты с лимитами

## Что нужно было сделать

Взять стек из второй лабы (nginx + Flask + PostgreSQL) и довести его до состояния, когда он сам переживает падения: контейнер умер — Docker его поднял, база моргнула — бэкенд подождал и ответил 200 вместо traceback клиенту. И отдельно — поиграть с лимитами CPU и памяти: сначала зажать сервисы так, чтобы они упёрлись в квоту CPU и словили OOM, потом подобрать лимиты, на которых всё стабильно, и подтвердить это замерами.

Всё делал в отдельном каталоге `lab2_star/`, исходники `lab2/` не трогал. Проект называется `lab2_star`, фронтенд висит на порту **18085**, чтобы не драться с 8085 из обычной второй лабы. Работает на Linux: Docker 29.4.2, Compose 5.1.2, хост на 8 CPU, cgroup v2. Все эксперименты — 24 декабря 2026.

## Что собрал

Архитектура та же, что в lab2, но с обвесом для живучести:

```
client --> frontend (nginx:alpine, 18085:80) --frontend_net--> backend (Flask, python:3.13-slim)
                                                                  |--backend_net--> db (postgres:16-alpine)
                                                                  |                 том pgdata
                                                                  +--frontend_net (только backend+frontend)
```

- **db** — `postgres:16-alpine`, именованный том `pgdata`, только сеть `backend_net`. Healthcheck: `pg_isready -U postgres -d postgres`.
- **backend** — многоэтапный Dockerfile из lab2, пользователь `appuser`, сети `frontend_net` + `backend_net`. Healthcheck переведён на `/api/health` (interval 10s, timeout 10s, start-period 10s, retries 5), то есть проверяется не «процесс жив», а «база отвечает».
- **frontend** — `nginx:alpine`, порт `18085:80`, bind-mount `index.html` и `nginx_docker.conf`, healthcheck `wget -q -O /dev/null http://127.0.0.1/`. Сеть только `frontend_net` — напрямую к базе не подберётся, как и задумано.
- У всех трёх сервисов `restart: unless-stopped` и `depends_on` с условием `service_healthy`: backend ждёт здоровую базу, frontend ждёт здоровый backend. При старте это видно прямо в логе `up --wait`: db → Healthy → backend → Healthy → frontend.

Что пришлось дописать в коде (`app.py` перенёс из lab2 и доработал):

- настройки БД берутся из env;
- `get_db_connection()` с retry/backoff: `DB_RETRY_ATTEMPTS=10`, `DB_RETRY_DELAY=0.5`, `DB_CONNECT_TIMEOUT=2` — итого примерно 4.5–5 секунд попыток на один запрос. Это цена того, чтобы пережить короткий рестарт базы без ошибки для клиента;
- `/api/health` делает `SELECT 1` и отдаёт 200 `{"status":"ok","database":"up"}` либо 503 JSON;
- любая `psycopg2.Error` в `/api/notes` превращается в 503 JSON `{"status":"error","error":"database unavailable","detail":"..."}` — без traceback;
- POST валидируется (`{"text": "..."}`, иначе 400), 500 тоже отдаётся JSON-ом. GET/POST `/api/notes` работают как раньше.

Ещё одна мелочь, которая всплыла позже: в `nginx_docker.conf` добавил `client_max_body_size 16m;`. Дефолтный nginx-лимит в 1m резал мои двухмегабайтные POST-заметки кодом 413 ещё до бэкенда, а мне нужно было давить именно память Flask, а не конфиг nginx.

Лимиты в базовом `docker-compose.yml` — стабильные, подобранные по замерам (ниже расскажу, как подбирал). Тесные лимиты живут в отдельном оверрайде `docker-compose.tight.yml`, базовый файл при этом не меняется.

Запуск:

```bash
cd lab2_star
docker compose -p lab2_star config
docker compose -p lab2_star up -d --build --wait
docker compose -p lab2_star ps
curl -s http://127.0.0.1:18085/api/health
curl -s -X POST -H 'Content-Type: application/json' -d '{"text":"hello stable"}' http://127.0.0.1:18085/api/notes
curl -s http://127.0.0.1:18085/api/notes
```

Compose реально применяет лимиты: `docker inspect` показывает `NanoCpus`, `Memory`, `MemorySwap`, а внутри контейнеров в cgroup v2 видны `cpu.max` и `memory.max`. Проверял и то, и другое.

![Разобранный compose config: healthcheck'и, depends_on service_healthy, restart unless-stopped, лимиты](screenshots/01_compose_config.png)

![Подъём стека через up --wait, ps со всеми healthy и inspect с применёнными лимитами](screenshots/02_compose_up_ps_inspect.png)

## Самовосстановление: роняем postgres изнутри

### Сначала грабли: docker kill не считается падением

Первым делом я сделал самое очевидное — `docker kill lab2_star-db-1`. И ничего не произошло: контейнер остался `exited`, `RestartCount=0`, `ExitCode=137`. Оказалось, на Docker 29 `docker kill` считается ручной остановкой, и restart policy на неё не срабатывает. То есть «убить контейнер и посмотреть, как он воскреснет» в лоб не работает — Docker специально защищает ручные остановки от автоперезапуска.

Пришлось ронять сам postgres внутри контейнера, чтобы контейнер завершился «по своей воле»:

```bash
docker exec -u postgres lab2_star-db-1 pg_ctl -D /var/lib/postgresql/data -m immediate stop
```

`-m immediate` — это аварийная остановка без корректного shutdown, как будто процессу прилетело по голове. Именно то, что нужно для проверки recovery.

### Основной прогон

Обернул всё в `scripts/heal_experiment.sh`: в фоне крутится `heal_check.sh` (30 секунд, запросы каждые 0.5 с к `/api/health` и `/api/notes`), через 5 секунд после старта — краш базы, дальше снимки `ps`, `inspect` и логов.

```bash
scripts/heal_experiment.sh raw/final_heal 30 5
```

Что получилось по логам postgres (время UTC, локальное было 22:52:22):

| Время (UTC) | Событие |
|---|---|
| 19:52:22.158 | `received immediate shutdown request` |
| 19:52:22.166 | `database system is shut down` |
| 19:52:22.557 | `starting PostgreSQL` — контейнер уже перезапущен политикой |
| 19:52:22.601 | `database system was not properly shut down; automatic recovery in progress` |
| 19:52:22.605 | `redo done` |
| 19:52:22.650 | `database system is ready to accept connections` |

То есть от завершения shutdown до готовности базы прошло **0.484 с** (22.166 → 22.650), а от старта процесса postgres после рестарта контейнера до готовности — вообще **0.093 с** (22.557 → 22.650). Recovery отработал почти мгновенно.

Через 2 секунды после краша `docker compose ps` показывал `lab2_star-db-1 Up 1 second (health: starting)`, а `docker inspect` — `RestartCount=1`, `Status=running`, `OOMKilled=false`. До краша было `RestartCount=0`. Политика `unless-stopped` сделала своё дело без моего участия.

А что видел клиент? `heal_check` за 30 секунд сделал 55 проверок каждого эндпоинта: **health ok=55 fail=0, notes ok=55 fail=0**. Задержки держались в районе 15–23 мс, и только одна строка выбилась: проверка №11 в 22:52:23 — `/api/health` ответил 200, но за **530 мс** вместо обычных ~16. Это и есть окно рестарта базы: запрос попал в момент, когда postgres умирал/поднимался, retry/backoff подождал и вернул успех. Ни одной ошибки наружу не ушло.

![heal_check: 55/55 health и 55/55 notes = 200, единственный всплеск 530 мс в окне рестарта](screenshots/03_self_healing_check.png)

![Краш postgres, RestartCount 0→1, ps через 2 секунды и логи recovery с таймингами](screenshots/04_self_healing_restart_recovery.png)

Данные после краша тоже проверил отдельным контрольным прогоном (поднял стек, потыкал API, погасил): `GET /api/notes` вернул 200, всего заметок 1631, самая старая — `{"id": 1, "text": "hello stable"}`, та самая первая тестовая заметка. Том `pgdata` пережил и краш, и рестарт, ничего не потерялось.

### Ветка 503: когда база лежит по-настоящему

Retry спасает от короткого моргания, но если базу остановить руками и не поднимать — клиент должен получить 503 JSON вместо вечного ожидания. Проверил:

```bash
docker stop lab2_star-db-1
curl -s -i http://127.0.0.1:18085/api/health
curl -s -i http://127.0.0.1:18085/api/notes
docker start lab2_star-db-1
```

Оба эндпоинта вернули `503 SERVICE UNAVAILABLE` с JSON `{"detail":"OperationalError","error":"database unavailable","status":"error"}` через **4.52 с** — это те самые 10 попыток переподключения. Без traceback, без HTML-простыни. После `docker start` — снова 200 `{"database":"up","status":"ok"}`.

![Ручной docker stop db: 503 JSON через 4.52 с, после старта снова 200](screenshots/05_db_down_503_json.png)

Плата за это — те самые до ~4.5–5 секунд к запросу при полностью лежащей базе. Осознанный размен: лучше подождать и ответить, чем упасть на первом же коннекте.

## Тесные лимиты: смотрим, как оно ломается

Оверрайд `docker-compose.tight.yml`:

| Сервис | CPU | mem_limit / memswap_limit |
|---|---|---|
| backend | 0.05 | 48m / 48m |
| db | 0.1 | 96m / 96m |
| frontend | 0.05 | 24m / 24m |

```bash
docker compose -p lab2_star -f docker-compose.yml -f docker-compose.tight.yml up -d
```

### 32 MiB на backend — даже не стартует

Сначала попробовал ещё жаднее: 32m на backend. Не взлетело вообще. `up -d` упал с `dependency failed to start: container lab2_star-backend-1 is unhealthy`, `RestartCount` дорос до 3 (в первом снимке было 2), в healthcheck log — три запуска подряд с `ExitCode=137`. Frontend так и остался в статусе `created`, потому что ждал здоровый backend и не дождался. Flask не хватает памяти даже на старт и healthcheck. Минимальный стартующий вариант для тесного теста — **48m**.

![32m: up падает на unhealthy, RestartCount растёт, healthcheck ExitCode=137, frontend застрял в created](screenshots/10_tight_32m_not_starting.png)

### GET под нагрузкой: троттлинг во всей красе

Нагрузочный тест написал сам на стандартной библиотеке Python (`scripts/load_test.py`, ThreadPoolExecutor, считает статусы, transport errors, avg/p50/p95/p99/max и RPS). Прогнал GET `/api/notes`, n=100, c=10:

```bash
scripts/load_test.py --url http://127.0.0.1:18085/api/notes -n 100 -c 10 --timeout 40 --label tight-get
```

Все 100 запросов вернули 200, ошибок нет — но какой ценой: elapsed 16.86 с, **RPS 5.9**, avg **1630.3 ms**, p95 **2695.2 ms**, max 3097.6 ms. Для сравнения, на стабильных лимитах тот же эндпоинт выдаёт ~242 rps — падение примерно в 40 раз.

Метрики cgroup до и после прогона (`scripts/cgroup_stats.sh`):

| Метрика | backend | db | frontend |
|---|---|---|---|
| лимит CPU / память | 0.05 / 48m | 0.1 / 96m | 0.05 / 24m |
| `nr_throttled` до → после | 308 → **737** (+429) | 68 → 158 (+90) | 32 → 132 (+100) |
| `throttled_usec` до → после | 43.9 c → **151.7 c** (+107.8 c) | 5.0 c → 15.0 c | 3.0 c → 13.5 c |
| `memory.peak` | 50 331 648 B — потолок 48 MiB (`memory.events max 1`) | 36.7 MB | 22.5 MB при лимите 24 MiB |
| `oom_kill` | 0 | 0 | 0 |

Троттлились все трое, но backend — больше всех: 429 периодов троттлинга за один прогон и почти 108 секунд суммарного «стояния в очереди за CPU». Память backend уперлась в потолок (peak == limit), но OOM на GET не случилось. `docker stats` под нагрузкой показывал backend на 29.39–43.18 MiB из 48, db на 19.43–30.19 MiB из 96, frontend на 12.23–17.31 MiB из 24.

![Тесный GET: cgroup до/после, nr_throttled +429 у backend, 5.9 rps и p95 2.7 с](screenshots/08_tight_load_throttling.png)

### Крупные POST: OOM, 502 и автоперезапуск

Дальше надавил на память: POST `/api/notes` с телом 2 MB, n=16, c=8:

```bash
scripts/load_test.py --url http://127.0.0.1:18085/api/notes -n 16 -c 8 --method POST --text-size 2000000 --label tight-oom
```

Результат: **502=16**, все запросы получили Bad Gateway от nginx, elapsed 3.83 s. `docker stats` во время прогона ловил backend на `40MiB / 48MiB`, а `RestartCount` backend вырос с 0 до **1** — контейнер убило по памяти и перезапустила restart-политика.

Повторил с n=8, c=8 и параллельной записью `docker events --filter container=lab2_star-backend-1`, чтобы увидеть всю цепочку: снова `502=8`, `RestartCount` 1 → **2**. События по эпохам:

```
1798141558 oom
1798141558 exec_die
1798141558 die
1798141559 start          <- контейнер поднят политикой через секунду
1798141564 exec_create/exec_start  <- первый healthcheck нового запуска
1798141574 exec_die       <- не прошёл
1798141584 kill + повторный healthcheck
1798141590 exec_die
1798141590 health_status: healthy   <- через 32 с после oom
```

То есть полный цикл «OOM → смерть → автоперезапуск → healthy» занял **~32 секунды** (1798141590 − 1798141558). Сам контейнер Docker поднял за секунду, остальное время ушло на старт Flask и успешный healthcheck. Тут есть нюанс, на котором я сам чуть не споткнулся: после авто-рестарта `docker inspect` показывает `OOMKilled=false` и `ExitCode=0` — но это состояние уже *нового* запуска контейнера, старый счётчик обнуляется. Факт OOM подтверждают событие `oom` в `docker events` и рост `RestartCount`, а не флаг в inspect.

Для контраста: POST с короткими заметками (n=30, c=30) на тех же 48m прошёл `201=30` без единого OOM. Значит, убивает не сам факт записи, а пик памяти на больших телах и параллельных соединениях. Память — основной ограничитель, CPU-лимит — основной источник задержек.

![OOM на 2MB POST: 502, RestartCount 0→1→2, события oom→die→start и healthy через 32 с](screenshots/09_tight_oom_restart.png)

## Подбор стабильных лимитов: лестница CPU

Тесные лимиты показали, где пол. Дальше искал потолок разумного: поднимал CPU ступеньками и смотрел, когда исчезнет троттлинг. Память сразу поставил с запасом от замеренных пиков (худшие пики по всем стабильным прогонам: backend 52.1 MiB, db 50.7 MiB, frontend 20.4 MiB). Лимиты 128m / 256m / 64m дают запас **×2.46 / ×5.04 / ×3.14** от худших пиков; для postgres 256m оставил ещё и потому, что у него по умолчанию `shared_buffers=128MB`.

Каждая ступень — свежий `down` + `up`, чтобы счётчики cgroup считались с нуля, потом GET n=300 c=20 и POST n=200 c=10:

| Прогон | backend CPU | db CPU | backend `nr_throttled` / `throttled_usec` | db `nr_throttled` / `throttled_usec` | GET rps / avg / p95 (ms) | POST rps / avg / p95 (ms) |
|---|---|---|---|---|---|---|
| 1 | 1.0 | 1.0 | 20 / 2.71 c | 44 / 17.3 c | 107.9 / 178.0 / 280.5 | 119.4 / 82.9 / 108.0 |
| 2 | 1.5 | 2.0 | 27 / 3.21 c | 27 / 2.71 c | 215.5 / 89.1 / 126.9 | 233.1 / 42.3 / 77.5 |
| 3 | 2.0 | 2.0 | 5 / 0.31 c | 20 / 4.14 c | 221.8 / 87.8 / 140.8 | 233.5 / 41.1 / 68.1 |
| 4 | 2.0 | 4.0 | 16 / 0.65 c | 0 / 0 | 261.3 / 73.6 / 95.1 | 284.6 / 34.5 / 54.0 |
| 5 | 4.0 | 4.0 | 0 / 0 | 0 / 0 | 265.5 / 73.7 / 94.5 | 322.5 / 30.3 / 39.5 |
| **финал** | **4.0** | **4.0** | **0 / 0** | **0 / 0** | **242.4 / 79.7 / 102.7** | **334.2 / 29.1 / 39.4** |

Что видно из лестницы:

- На 1 CPU backend и db упирались в квоту почти носом: `docker stats` в первом прогоне показал backend 91.56% и db 95.80% (это ≈0.92 и ≈0.96 CPU при лимите 1.0). Отсюда и 107.9 rps вместо 240+.
- Burst-троттлинг жил вплоть до 2 CPU: даже когда средняя загрузка была далека от лимита, короткие пики всё равно резались квотой (5–27 событий на прогон). Это неприятная штука: «вроде CPU свободен, а запросы тормозят».
- 4 CPU на backend и db дали **нулевой троттлинг** при том же профиле нагрузки. В финальном прогоне пики по `docker stats` — backend 87.29%, db 64.60% (0.87 и 0.65 CPU): то есть в среднем нужно меньше одного ядра, но запас до 4 нужен именно под burst, чтобы квота не обрезала пики.

4 CPU здесь — запас под burst-троттлинг: в среднем приложению нужно меньше ядра. Хост на 8 CPU, суммарно квоты 8.5 CPU (4 + 4 + 0.5), одновременно все сервисы в пик не упираются. Если нужна экономная конфигурация — 1.5/2.0 тоже дают все 2xx, но с единичным троттлингом (ступень 2 в таблице). Я выбрал вариант с нулём, потому что цель лабы — стабильность.

Frontend на 0.5 CPU чувствовал себя отлично: пик по `docker stats` в стабильных прогонах ~8%, `nr_throttled=0` почти везде. Единственное исключение — прогон 2 (backend 1.5 / db 2.0): после POST-нагрузки у frontend зафиксированы **2 срабатывания троттлинга**, `throttled_usec 19771` (≈19.8 мс суммарно). Два периода из 68, меньше 20 мс простоя — на ответы это не повлияло (все 200/201), но скрывать не буду: идеального нуля во *всех* прогонах не получилось, ноль — в финальном и большинстве остальных.

## Финальные стабильные лимиты и контрольный прогон

Итоговый `docker-compose.yml`:

| Сервис | CPU | mem_limit / memswap_limit | memory.peak (финал) | пик CPU (docker stats) | nr_throttled | oom_kill | RestartCount |
|---|---|---|---|---|---|---|---|
| backend | 4.0 | 128m / 128m | 54 583 296 B (52.1 MiB) | 87.29% | 0 | 0 | 0 |
| db | 4.0 | 256m / 256m | 50 212 864 B (47.9 MiB) | 64.60% | 0 | 0 | 0 |
| frontend | 0.5 | 64m / 64m | 14 671 872 B (14.0 MiB; худший стабильный пик 20.4 MiB) | до 8.17% | 0 | 0 | 0 |

`memswap_limit == mem_limit` — swap для контейнеров отключён. Это осознанный выбор: при реальном переполнении будет предсказуемый OOM и рестарт вместо медленной деградации через swap.

Финальный прогон сделал после `down` + `up -d --wait`, чтобы все счётчики cgroup были с нуля:

```bash
docker compose -p lab2_star down && docker compose -p lab2_star up -d --wait
scripts/load_test.py --url http://127.0.0.1:18085/api/notes -n 300 -c 20 --label final-get
scripts/load_test.py --url http://127.0.0.1:18085/api/notes -n 200 -c 10 --method POST --label final-post
scripts/cgroup_stats.sh
```

- **GET n=300 c=20**: `200=300`, 0 ошибок, elapsed 1.24 s, **242.4 rps**, avg 79.7 ms, p95 102.7 ms, p99 118.6 ms, max 128.0 ms.
- **POST n=200 c=10**: `201=200`, 0 ошибок, elapsed 0.60 s, **334.2 rps**, avg 29.1 ms, p95 39.4 ms, p99 49.8 ms, max 51.7 ms.
- `docker compose ps`: все три `healthy`, порт `0.0.0.0:18085->80/tcp`; `/api/health` 200, `/` 200.
- `docker inspect`: `OOMKilled=false`, `RestartCount=0`, `NanoCpus` = 4e9 / 4e9 / 5e8, `Memory` = 128 / 256 / 64 MiB — как в compose.
- cgroup: `nr_throttled=0`, `throttled_usec=0`, `oom_kill=0` у всех трёх.

![Финальная нагрузка: GET 300/300 и POST 200/200, rps и перцентили, docker stats](screenshots/06_stable_load_results.png)

![cgroup после финального прогона: лимиты применены, троттлинга и OOM нет, пики памяти с запасом](screenshots/07_stable_limits_cgroup.png)

И сводная таблица тесных против стабильных, одним взглядом:

![Сводка: тесные лимиты (троттлинг, OOM, 502) против стабильных (нули по всем счётчикам)](screenshots/11_tight_vs_stable_summary.png)

## Что сломалось не с первого раза (список граблей)

1. **`docker kill` не перезапускает контейнер** на Docker 29 — считается ручной остановкой. Пришлось ронять postgres изнутри через `pg_ctl -m immediate stop`.
2. **32m на backend не стартуют** — три healthcheck-запуска с ExitCode=137, `up --wait` падает, frontend зависает в `created`. Минимум для тесного теста — 48m.
3. **nginx резал 2MB POST кодом 413** до того, как запрос доходил до Flask. Починил `client_max_body_size 16m;` — и OOM-эксперимент наконец смог состояться.
4. **`OOMKilled=false` после авто-рестарта сбивал с толку** — пока не понял, что inspect показывает состояние нового запуска. Доказательства OOM — событие `oom` в `docker events` и рост `RestartCount`.
5. **`heal_check.sh` при transport error печатал пустую строку вместо кода** — curl при ошибке соединения не выводил `%{http_code}`. Поправил: `curl ... -w '%{http_code}' || true` плюс проверка на пустоту с подстановкой `000`. Проверил фикс на заведомо мёртвом порту 18099 (три строки `000`, fail=3) и живым коротким прогоном (6/6 ok).

## Итог

Стек реально самовосстанавливается, и это подтверждено счётчиками: краш postgres изнутри → `RestartCount` 0→1, recovery по логам за 0.484 с (0.093 с от старта процесса), клиент за всё время получил 55/55 успешных health и 55/55 notes, максимум — один запрос подождал 530 мс. OOM на тесных лимитах → событие `oom`, автоперезапуск, `healthy` через 32 с, данные в томе целы. А когда база лежит долго и сознательно — 503 JSON через 4.52 с вместо traceback.

Лимиты подобраны экспериментами: тесные (0.05 CPU / 48m) дали 5.9 rps, +429 троттлингов и OOM на крупных POST; лестница 1 → 1.5 → 2 → 4 CPU показала, где уходит burst-троттлинг; финальные 4 CPU / 128m (backend), 4 CPU / 256m (db), 0.5 CPU / 64m (frontend) дали 500 запросов всех 2xx, нули по `nr_throttled`, `oom_kill` и `RestartCount`, и запас памяти минимум ×2.46 от худшего пика. Единственный нюанс: в одном промежуточном POST-прогоне frontend поймал 2 троттлинга на ~19.8 мс — в финальной конфигурации такого нет, но абсолютной гарантии «никогда ни одного периода» burst-квоты не дают.

Ограничения: backend крутится на встроенном dev-сервере Flask (`threaded=True`), как в lab2 — для прод-нагрузок нужен gunicorn, но это уже за рамками лабы. 4 CPU — запас под burst; в среднем сервисы потребляют меньше ядра.

Стек на момент финальных замеров был поднят на стабильных лимитах, после контрольных проверок остановлен через `docker compose -p lab2_star down` (том `lab2_star_pgdata` сохранён). Поднять заново: `docker compose -p lab2_star up -d --wait` из каталога `lab2_star`. Все сырые логи — в `raw/`, любую цифру выше можно перепроверить по исходнику.