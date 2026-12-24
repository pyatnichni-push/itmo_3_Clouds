# Лабораторная работа №1*. Безопасные проверки внешнего сайта

## Что нужно было сделать

Провести несколько классов безопасных проверок на внешнем небольшом сайте: посмотреть заголовки и методы, аккуратно поискать скрытые пути и служебные файлы, проверить path traversal — но без DDoS, брутфорса, эксплуатации и без попыток сделать больно. Реальную уязвимость искать не запрещалось, но использовать её или что-то ломать — нельзя. Если уязвимости нет, так и написать, а не натягивать «критическую дыру» на отсутствие security-заголовков.

## Выбор цели и правила игры

Цель — `https://tk-riverhouse.ru/`. Небольшой сайт, не наша инфраструктура, снаружи отдаёт обычный веб-стек, по заголовкам видно nginx и PHP. Проверял 24 декабря 2026 года, примерно с 22:33 до 22:42 по Москве.

Сразу договорился с собой о рамках:

- только публичные HTTP/HTTPS-запросы к целевому хосту;
- только методы `GET`, `HEAD`, `OPTIONS` — никаких `POST`, `PUT`, `DELETE`;
- без подбора паролей, без логина в админку, без эксплуатации найденных версий;
- `ffuf` с очень скромной скоростью: `-t 2 -rate 3`, словарь из 39 базовых слов;
- всего получилось **244 HTTP-запроса**, из них 195 — это `ffuf`, остальные — последовательные `curl` с паузами 0.35–0.5 с.

Отдельно про cookie и скрины: значения `Set-Cookie` в сырых логах и на скриншотах заменены на `...`, имя cookie оставил. Сами скриншоты — это рендер реальных логов из `raw/` скриптом `scripts/render_text_png.py` (тёмный фон, моноширинный шрифт, в заголовке команда/лог), а не нарисованные картинки. Сырые тексты лежат рядом, любую строчку можно сверить.

## Сводка: что нашли, а что нет

| # | Проверка | Итог |
|---|---|---|
| 1 | HTTP-заголовки, методы, версии | Нашлись конфигурационные недочёты: раскрыты версии nginx/PHP, не хватает части security-заголовков, HSTS неполный, cookie без `Secure`/`SameSite`. Эксплуатируемой уязвимости нет. |
| 2 | Скрытые пути через `ffuf` | Не сработало: из 195 запросов 174 — `404`, секретных файлов, бэкапов и архивов не нашлось. Зато получилась карта публичной поверхности. |
| 3 | Служебные файлы и резервные копии | Не сработало: `.env`, `.git/*`, `configuration.php.bak/.old/~`, архивы, `nginx.conf` — `404`; `joomla.xml` — `403`. Но публично лежат стандартные текстовые файлы Joomla. |
| 4 | Path traversal | Не сработало: nginx отвечает `400` на `../` и URL-encoded варианты либо `404`; признаков чтения `/etc/passwd` нет. |
| 5 | Дополнительно: редиректы, `/administrator`, `/login`, `/api` | Нашлись HTTPS→HTTP редиректы для каталогов, `/administrator` закрыт Basic Auth (`401`), `/login` отдаёт `303` сам на себя. |

Главный честный вывод: **реальной эксплуатируемой уязвимости, чтения секретов, обхода аутентификации или path traversal я не нашёл**. Всё, что нашлось, — это слабости конфигурации и лишняя информация о стеке, то есть повод для hardening, а не «взлом».

## 1. Заголовки, методы и версии

Команды:

```bash
curl -sS --max-time 20 --max-filesize 1048576 -D - -o /dev/null 'https://tk-riverhouse.ru/'
curl -sS --max-time 20 -X OPTIONS -D - -o /dev/null 'https://tk-riverhouse.ru/'
curl -sS --max-time 20 -I 'https://tk-riverhouse.ru/robots.txt'
curl -sS --max-time 20 -D - -o /dev/null 'https://tk-riverhouse.ru/definitely-not-existing-9f3a7c'
```

Что получил:

- `GET /` → `HTTP/2 200`.
- `OPTIONS /` → `HTTP/2 200`, обычный ответ приложения, заголовка `Allow` нет.
- `HEAD /robots.txt` → `HTTP/2 200`, `content-length: 829`.
- Несуществующий путь → `HTTP/2 404`, тело 3976 байт — кастомная страница Joomla «404 - Страница не найдена». Её использовал как baseline для фильтрации soft-404.

Заголовки корня (значение cookie скрыто):

```http
server: nginx/1.30.9
x-powered-by: PHP/8.2.34
x-content-type-options: nosniff
strict-transport-security: max-age=31536000;
set-cookie: e35f...=...; path=/; HttpOnly
content-type: text/html; charset=utf-8
```

Что тут интересного:

1. **Раскрытие точных версий (CWE-200, low).** `Server: nginx/1.30.9` видно на всех ответах, включая страницу `400`, где версия ещё и в теле. `X-Powered-By: PHP/8.2.34` — на динамических страницах, а на `/api/` светится `X-Powered-By: JoomlaAPI/1.0`. Само по себе это не уязвимость, CVE под эти версии я не проверял и не эксплуатировал, но fingerprinting упрощает.
2. **Неполный набор security-заголовков.** Есть `Strict-Transport-Security` и `X-Content-Type-Options: nosniff`, а вот `Content-Security-Policy`, `X-Frame-Options`, `Referrer-Policy` и `Permissions-Policy` отсутствуют.
3. **HSTS неполный:** `max-age=31536000;` без `includeSubDomains` и `preload`.
4. **Cookie:** стоит `path=/; HttpOnly`, но без `Secure` и `SameSite`.
5. Методы дальше `OPTIONS`/`HEAD` я не трогал — `PUT`/`DELETE` не отправлял.

![Заголовки главной страницы](screenshots/01_headers_root.png)
![Ответ на OPTIONS](screenshots/02_options_root.png)
![Baseline 404](screenshots/02b_baseline_404.png)

## 2. Перебор скрытых путей через ffuf

Запускал так:

```bash
/tmp/opencode/bin/ffuf -noninteractive \
  -w scripts/wordlist_paths.txt \
  -u 'https://tk-riverhouse.ru/FUZZ' \
  -e .bak,.old,.zip,.txt \
  -t 2 -rate 3 -timeout 10 \
  -mc all -fc 404 \
  -of json -o raw/05_ffuf_paths.json
```

В словаре 39 базовых слов (`admin`, `administrator`, `login`, `backup`, `config`, `configuration.php`, `.env`, `.git/HEAD`, `.git/config`, `robots.txt`, `sitemap.xml`, `test`, `old`, `api`, `uploads`, `tmp`, `logs`, `cache`, `components`, `modules`, `plugins`, `templates`, `media`, `images`, `README.txt`, `htaccess.txt`, `LICENSE.txt`, `nginx.conf`, `server-status`, `error.log`, `composer.json`, `install`, `installation` и т.д.). С расширениями `.bak`, `.old`, `.zip`, `.txt` получилось 39 × 5 = **195 запросов**.

Из них 174 вернули `404` и отфильтровались. Остался 21 ответ:

- `200` — 5: `LICENSE.txt`, `README.txt`, `htaccess.txt`, `robots.txt`, `web.config.txt`;
- `301` — 9: каталоги `api`, `cache`, `components`, `images`, `media`, `modules`, `plugins`, `templates`, `tmp`;
- `303` — 1: `/login` (редирект сам на себя);
- `401` — 1: `/administrator`;
- `403` — 5: `configuration.php`, `info.php`, `phpinfo.php`, `server-status`, `sitemap.xml`.

Секретных файлов вроде `.env`, `.git/HEAD`, `.git/config`, `*.bak`, `*.old`, `*.zip` и `nginx.conf` не нашлось. Все 9 каталогов с `301` редиректят не на HTTPS, а на HTTP — это отдельная история из раздела 5. `/login` с `303` на тот же URL — странная аномалия, но без дополнительной проверки я не стал называть это уязвимостью.

![Результаты ffuf: публичные файлы и редиректы](screenshots/03_ffuf_paths.png)

## 3. Служебные файлы и резервные копии

Проверял точечно: `/.env`, `/.git/HEAD`, `/.git/config`, `configuration.php.bak`, `configuration.php.old`, `configuration.php~`, `backup.zip`, `backup.tar.gz`, `site.zip`, `www.zip`, `nginx.conf`, `administrator/manifests/files/joomla.xml`:

```bash
for p in /.env /.git/HEAD /.git/config configuration.php.bak configuration.php.old \
         'configuration.php~' backup.zip backup.tar.gz site.zip www.zip nginx.conf \
         administrator/manifests/files/joomla.xml; do
  curl -sS --max-time 15 --max-filesize 65536 -o /tmp/body \
       -w '%{http_code} %{size_download} %{content_type}' \
       "https://tk-riverhouse.ru/$p"
  sleep 0.35
done
```

Все перечисленные секреты и бэкапы вернули `404` с той же кастомной страницей 3976 байт. `joomla.xml` — `403`.

Зато публично доступны стандартные файлы Joomla:

```text
/README.txt      -> 200, 4930 байт, text/plain: "Joomla! CMS™ ... Joomla! 4.x installation/upgrade package"
/htaccess.txt    -> 200, 6899 байт, text/plain: стандартный шаблон Joomla ("@package Joomla")
/web.config.txt  -> 200, 2974 байт, text/plain: стандартный IIS web.config с правилами Joomla
/LICENSE.txt     -> 200, 18092 байт
/robots.txt      -> 200, 829 байт; перечислены /administrator/, /bin/, /cache/, /cli/ и другие каталоги
```

Это не секреты, а стандартные файлы дистрибутива, но `README.txt` раскрывает ветку Joomla 4.x (без точной patch-версии), а `robots.txt` — структуру каталогов. Low/info disclosure, кандидаты на удаление или ограничение доступа.

Во время первых запросов к `configuration.php.old`, `configuration.php~`, `joomla.xml` и публичным файлам были единичные сетевые таймауты; повторные запросы дали те же ответы, а исходные ошибки я оставил в логах для прозрачности.

![Служебные файлы и бэкапы](screenshots/04_service_files.png)
![Публичные файлы Joomla](screenshots/05_public_joomla_files.png)
![Публичные htaccess.txt и web.config.txt](screenshots/05b_public_htaccess_webconfig.png)

## 4. Path traversal

Проверял 13 вариантов: `../` без нормализации, `%2e%2e`, `%2f`, двойное кодирование `%252e%252e%252f`, обратные слэши, вложенные пути через `/images/...`, `/templates/riverhouse/...`, `/static/...`, `/index.php/...` и прямой `/etc/passwd`. Шаблон команды:

```bash
curl -sS --path-as-is --max-time 12 --max-filesize 65536 \
  -D /tmp/hdr -o /tmp/body -w '%{http_code}|%{size_download}|%{content_type}' \
  'https://tk-riverhouse.ru/<payload>'
```

Для каждого ответа смотрел только статус, размер, SHA-256 и искал признаки `^root:.*:0:0:` и `/bin/.*sh` — тело не печатал.

Результат:

- `../`, `%2e%2e`, `%2e%2e%2f` и вложенные варианты с `../` → `400 Bad Request`, размер 157 байт, одинаковый префикс SHA-256 (16 hex) `aa4c6eae5c8e85b0`, стандартная страница nginx с версией `nginx/1.30.9`.
- Двойное кодирование, `..%5c`, прямой `/etc/passwd` после повтора → `404`, кастомная страница 3976 байт.
- `/templates/riverhouse/css/%2e%2e%2f...` → `404`, стандартный nginx-ответ 242 байта.
- `root_match=0` и `shell_match=0` во всех успешных ответах, `/etc/passwd` не прочитался.

То есть traversal заблокирован и на уровне nginx (нормализация и `400`), и на уровне приложения (`404`).

![Path traversal: статусы и хеши](screenshots/08_path_traversal.png)
![Повторы и ответ 400](screenshots/09_traversal_retry_400.png)

## 5. Редиректы, `/administrator`, `/login`, `/api`

Дополнительно посмотрел защищённые точки входа и редиректы:

- `/administrator` → **401 Unauthorized**, `WWW-Authenticate: Basic realm="Restricted Area"`, тело `Unauthorized` (12 байт). Логин/пароль не подбирал, признаков обхода нет.
- `/login` → **303 See Other**, `Location: https://tk-riverhouse.ru/login` — редирект на самого себя. Возможна петля или кривой маршрут, но глубже я не копал.
- `/api` (HTTPS) → **301**, `Location: http://tk-riverhouse.ru/api/` — редирект с HTTPS на HTTP. То же самое для `/cache`, `/components`, `/images`, `/media`, `/modules`, `/plugins`, `/templates`, `/tmp`.
- `http://tk-riverhouse.ru/api/` → **301** на `https://tk-riverhouse.ru:443/api/`.
- `https://tk-riverhouse.ru/api/` → **404**, `content-type: application/vnd.api+json`, `X-Powered-By: JoomlaAPI/1.0`.
- `http://tk-riverhouse.ru/` → **301** на `https://tk-riverhouse.ru:443/` (порт 443 указан явно).

HTTPS→HTTP downgrade-редирект — это low/medium конфигурационная находка. Для браузеров с HSTS (`max-age=31536000`) обычно смягчается принудительным апгрейдом, но для клиентов без HSTS добавляет лишний незащищённый хоп. Скорее всего, за reverse proxy не учитывается `X-Forwarded-Proto` или настройки `absolute_redirect`/`port_in_redirect`. Данные при этом не раскрываются, RCE/утечки нет.

![Админка под Basic Auth](screenshots/06_administrator_401.png)
![Логин отдаёт 303 на себя](screenshots/06b_login_303.png)
![HTTPS→HTTP редирект для /api](screenshots/07_api_https_to_http.png)

## Что бы я посоветовал владельцу сайта

1. Спрятать версии: `server_tokens off` в nginx, `expose_php = Off` в PHP.
2. Добавить недостающие заголовки: CSP, `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy`.
3. Дополнить HSTS до `includeSubDomains; preload` и выставить cookie `Secure; SameSite=...`.
4. Починить формирование абсолютных редиректов, чтобы каталоги не уводили с HTTPS на HTTP.
5. Убрать или закрыть стандартные `README.txt`, `htaccess.txt`, `web.config.txt`, `LICENSE.txt`, пересмотреть `robots.txt`.
6. Проверить, почему `/login` отдаёт `303` сам на себя — может быть просто особенностью маршрута, но выглядит подозрительно.

## Итог

Я сделал 4 класса безопасных проверок плюс анализ редиректов и защищённых точек входа, уложился в 244 запроса и ни разу не вышел за `GET`/`HEAD`/`OPTIONS` и малый rate. Эксплуатируемой уязвимости, доступа к секретам или path traversal не нашлось — и это нормальный результат, а не провал: сайт в целом закрыт, а найденные вещи относятся к hardening (версии, заголовки, cookie, downgrade-редиректы, лишние файлы Joomla).

Все сырые логи — в `lab1_star/raw/`, команды и словарь — в `lab1_star/scripts/`, скриншоты — в `lab1_star/screenshots/`, полная сводка с командами — в `lab1_star/evidence.md`. В логах значения `Set-Cookie` заменены на `...`, так что секретов в отчёте нет.
