# Лабораторная работа №1*. Подробные результаты

Проверяли `https://tk-riverhouse.ru/` 24 декабря 2026 года с 22:33 до 22:42 по Москве.

- Отправляли только публичные HTTP/HTTPS-запросы к этому хосту методами `GET`, `HEAD` и `OPTIONS`. Обошлись без подбора учётных данных, эксплуатации и нагрузочных проверок.
- Всего отправили 244 запроса. Из них 195 через `ffuf` с `-rate 3` и `-t 2`, остальные по одному через `curl` с паузами 0.35-0.5 с.
- В `raw/*.txt` и на скриншотах имена cookie сохранены, а значения `Set-Cookie` заменены на `...`.
- Для `400` и `401` сохранили примеры тел ответов, для контрольного `404` - первые 1200 байт. Тела `403` не сохраняли.
- Материалы прогона лежат в `scripts/commands.sh`, `scripts/wordlist_paths.txt` (39 слов), `scripts/summarize_ffuf.py` и `scripts/render_text_png.py`.

## 1. HTTP-заголовки, методы и конфигурация

### Команды

```bash
curl -sS --max-time 20 --max-filesize 1048576 -D - -o /dev/null 'https://tk-riverhouse.ru/'
curl -sS --max-time 20 -X OPTIONS -D - -o /dev/null 'https://tk-riverhouse.ru/'
curl -sS --max-time 20 -I 'https://tk-riverhouse.ru/robots.txt'
curl -sS --max-time 20 -D - -o /dev/null 'https://tk-riverhouse.ru/definitely-not-existing-9f3a7c'
```

### Результаты

- `GET /` -> **HTTP/2 200**.
- `OPTIONS /` -> **HTTP/2 200**, обычный ответ приложения; заголовок `Allow` не возвращается.
- `HEAD /robots.txt` -> **HTTP/2 200**, `content-length: 829`.
- Несуществующий путь -> **HTTP/2 404**, тело 3976 байт. Для сравнения сохранили начало страницы Joomla "404 - Страница не найдена".
- Заголовки корня:

```http
server: nginx/1.30.9
x-powered-by: PHP/8.2.34
x-content-type-options: nosniff
strict-transport-security: max-age=31536000;
set-cookie: e35f...=...; path=/; HttpOnly
content-type: text/html; charset=utf-8
```

### Находки

1. **Точные версии в ответах**
   - `Server: nginx/1.30.9` присутствует на всех ответах, включая страницу ошибки `400 Bad Request`, где в теле также выводится `nginx/1.30.9`.
   - `X-Powered-By: PHP/8.2.34` на динамических страницах.
   - На `/api/` раскрывается `X-Powered-By: JoomlaAPI/1.0`.
   - CVE не проверяли.
2. **Заголовки безопасности**
   - присутствуют: `Strict-Transport-Security`, `X-Content-Type-Options: nosniff`;
   - отсутствуют: `Content-Security-Policy`, `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy`.
3. **HSTS:** `max-age=31536000;` без `includeSubDomains` и `preload`.
4. **Cookie:** у cookie есть `path=/; HttpOnly`. Флагов `Secure` и `SameSite` нет.

### Логи и скриншоты

- Логи: `raw/01_headers_root.txt`, `raw/01_headers_robots.txt`, `raw/02_options_root.txt`, `raw/02_head_robots.txt`, `raw/03_robots_body.txt`, `raw/04_baseline_404_headers.txt`, `raw/04_baseline_404_body_head.txt`
- Скриншоты: `screenshots/01_headers_root.png`, `screenshots/02_options_root.png`, `screenshots/02b_baseline_404.png`

## 2. Перебор скрытых путей и файлов (ffuf)

### Команда

```bash
/tmp/opencode/bin/ffuf -noninteractive \
  -w scripts/wordlist_paths.txt \
  -u 'https://tk-riverhouse.ru/FUZZ' \
  -e .bak,.old,.zip,.txt \
  -t 2 -rate 3 -timeout 10 \
  -mc all -fc 404 \
  -of json -o raw/05_ffuf_paths.json
```

В `scripts/wordlist_paths.txt` 39 слов. Для каждого было пять вариантов пути: без расширения и с `.bak`, `.old`, `.zip` и `.txt`. Всего 195 запросов.

### Результаты

- Из 195 запросов 174 вернули `404`. После фильтра осталось 21.
- Распределение статусов: `200` - 5, `301` - 9, `303` - 1, `401` - 1, `403` - 5.

```text
200 | 18092 | https://tk-riverhouse.ru/LICENSE.txt
200 | 4930  | https://tk-riverhouse.ru/README.txt
200 | 6899  | https://tk-riverhouse.ru/htaccess.txt
200 | 829   | https://tk-riverhouse.ru/robots.txt
200 | 2974  | https://tk-riverhouse.ru/web.config.txt

301 | https://tk-riverhouse.ru/api         -> http://tk-riverhouse.ru/api/
301 | https://tk-riverhouse.ru/cache       -> http://tk-riverhouse.ru/cache/
301 | https://tk-riverhouse.ru/components  -> http://tk-riverhouse.ru/components/
301 | https://tk-riverhouse.ru/images      -> http://tk-riverhouse.ru/images/
301 | https://tk-riverhouse.ru/media       -> http://tk-riverhouse.ru/media/
301 | https://tk-riverhouse.ru/modules     -> http://tk-riverhouse.ru/modules/
301 | https://tk-riverhouse.ru/plugins     -> http://tk-riverhouse.ru/plugins/
301 | https://tk-riverhouse.ru/templates   -> http://tk-riverhouse.ru/templates/
301 | https://tk-riverhouse.ru/tmp         -> http://tk-riverhouse.ru/tmp/

303 | https://tk-riverhouse.ru/login       -> https://tk-riverhouse.ru/login
401 | 12    | https://tk-riverhouse.ru/administrator
403 | 219   | https://tk-riverhouse.ru/configuration.php
403 | 210   | https://tk-riverhouse.ru/info.php
403 | 213   | https://tk-riverhouse.ru/phpinfo.php
403 | 215   | https://tk-riverhouse.ru/server-status
403 | 213   | https://tk-riverhouse.ru/sitemap.xml
```

### Что видно по ответам

- Секретных файлов вроде `.env`, `.git/HEAD`, `.git/config`, `*.bak`, `*.old`, `*.zip`, архивов и `nginx.conf` не найдено.
- `configuration.php`, `info.php`, `phpinfo.php`, `server-status`, `sitemap.xml` закрыты `403`; `administrator` - `401 Basic Auth` (подробнее в разделе 5).
- Открылись стандартные файлы Joomla. Размеры и содержимое файлов описаны в разделе 3.
- Все девять ответов `301` на запросы к каталогам указывают на HTTP (см. раздел 5).
- У ответа `303` на `/login` в `Location` указан тот же URL.

### Логи и скриншоты

- Логи: `raw/05_ffuf_paths_console.txt`, `raw/05_ffuf_paths.json`, `raw/05_ffuf_summary.txt`
- Скриншот: `screenshots/03_ffuf_paths.png`

## 3. Служебные файлы и резервные копии

### Команда (сокращённо)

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

Фактический вывод сохранили в `raw/09_service_files.txt`.

### Результаты

```text
/.env                                             -> 404, 3976, text/html; charset=utf-8
/.git/HEAD                                        -> 404, 3976, text/html; charset=utf-8
/.git/config                                      -> 404, 3976, text/html; charset=utf-8
/configuration.php.bak                            -> 404, 3976, text/html; charset=utf-8
/configuration.php.old                            -> 404, 3976 (после повтора)
/configuration.php~                               -> 404, 3976 (после повтора)
/backup.zip                                       -> 404, 3976
/backup.tar.gz                                    -> 404, 3976
/site.zip                                         -> 404, 3976
/www.zip                                          -> 404, 3976
/nginx.conf                                       -> 404, 3976
/administrator/manifests/files/joomla.xml         -> 403, 9, text/html; charset=iso-8859-1
```

Публично доступные файлы (повторные GET после таймаутов):

```text
/README.txt        -> 200, 4930 байт, text/plain; "Joomla! CMS™ ... Joomla! 4.x installation/upgrade package"
/htaccess.txt      -> 200, 6899 байт, text/plain; стандартный шаблон Joomla ("@package Joomla")
/web.config.txt    -> 200, 2974 байт, text/plain; стандартный IIS web.config с правилами Joomla
/LICENSE.txt       -> 200, 18092 байт (из ffuf)
/robots.txt        -> 200, 829 байт; перечислены /administrator/, /bin/, /cache/, /cli/, /components/, /includes/, /installation/, /language/, /layouts/, /libraries/, /logs/, /modules/, /plugins/, /tmp/
```

### Находки

- В `README.txt` указана ветка Joomla 4.x без точной версии. В `robots.txt` перечислены каталоги.
- Первые запросы к `configuration.php.old`, `configuration.php~`, `joomla.xml` и части публичных файлов завершились по таймауту. В таблицах выше указаны ответы на повторы.

### Логи и скриншоты

- Логи: `raw/09_service_files.txt`, `raw/10_public_joomla_files.txt`, `raw/14_public_files_retry.txt`, `raw/03_robots_body.txt`
- Скриншоты: `screenshots/04_service_files.png`, `screenshots/05_public_joomla_files.png`, `screenshots/05b_public_htaccess_webconfig.png`

## 4. Path traversal

### Команда (шаблон)

```bash
curl -sS --path-as-is --max-time 12 --max-filesize 65536 \
  -D /tmp/hdr -o /tmp/body -w '%{http_code}|%{size_download}|%{content_type}' \
  'https://tk-riverhouse.ru/<payload>'
```

Проверили 13 вариантов: `../` без нормализации, URL-encoded `%2e%2e`, `%2f`, двойное кодирование `%252e%252e%252f`, обратные слэши, вложенные пути `/images/...`, `/templates/riverhouse/...`, `/templates/riverhouse/css/...`, `/static/...`, `/index.php/...`, прямой `/etc/passwd`. В сводке по каждому ответу записали статус, размер, тип, префикс SHA-256 и результаты поиска по `^root:.*:0:0:` и `/bin/.*sh`. Тела в сводку не выводили.

### Результаты

- `../`, `%2e%2e`, `%2e%2e%2f` и вложенные варианты с `../` -> **400 Bad Request**, размер `157`, одинаковый префикс SHA-256 (16 hex) `aa4c6eae5c8e85b0`.
- Тело `400` - стандартная страница nginx:

```html
<html>
<head><title>400 Bad Request</title></head>
<body>
<center><h1>400 Bad Request</h1></center>
<hr><center>nginx/1.30.9</center>
</body>
</html>
```

- Двойное кодирование и `..%5c` -> **404**, кастомная страница `3976` байт, префикс SHA-256 (16 hex) `b30ee624ceb11077`.
- `/templates/riverhouse/css/%2e%2e%2f...` -> **404**, `242` байта, стандартный nginx `404` (`5afd9abfe1cf0ef1`).
- Прямой `/etc/passwd` сначала дал таймаут, а при повторе вернул `404` с телом 3976 байт и `root_match=0`.
- Во всех ответах, где в логе есть оба поля, значения `root_match` и `shell_match` равны 0. Признаков чтения `/etc/passwd` нет.

### Логи и скриншоты

- Логи: `raw/12_path_traversal.txt`, `raw/13_retries_and_400.txt`
- Скриншоты: `screenshots/08_path_traversal.png`, `screenshots/09_traversal_retry_400.png`

## 5. Дополнительно: редиректы, `/administrator`, `/login`, `/api`

### Команды

```bash
curl -sS --max-time 15 -D - 'https://tk-riverhouse.ru/administrator'
curl -sS --max-time 15 -D - -o /dev/null 'https://tk-riverhouse.ru/login'
curl -sS --max-time 15 -D - -o /dev/null 'https://tk-riverhouse.ru/api'
curl -sS --max-time 12 -D - -o /dev/null 'http://tk-riverhouse.ru/api/'
curl -sS --max-time 15 -D - -o /dev/null 'https://tk-riverhouse.ru/api/'
curl -sS --max-time 10 -D - -o /dev/null 'http://tk-riverhouse.ru/'
```

### Результаты

- `/administrator` -> **401 Unauthorized**, `WWW-Authenticate: Basic realm="Restricted Area"`, тело `Unauthorized` (12 байт). Учётные данные не подбирались.
- `/login` -> **303 See Other**, `Location: https://tk-riverhouse.ru/login` (редирект на тот же URL). Дальше по редиректу не переходили.
- `/api` (HTTPS) -> **301**, `Location: http://tk-riverhouse.ru/api/` - **редирект с HTTPS на HTTP**.
- `http://tk-riverhouse.ru/api/` -> **301**, `Location: https://tk-riverhouse.ru:443/api/`.
- `https://tk-riverhouse.ru/api/` -> **404**, `content-type: application/vnd.api+json; charset=utf-8`, `X-Powered-By: JoomlaAPI/1.0`.
- `http://tk-riverhouse.ru/` -> **301**, `Location: https://tk-riverhouse.ru:443/` (порт 443 указан явно).
- Аналогичные `301 -> http://...` обнаружены ffuf для `/cache`, `/components`, `/images`, `/media`, `/modules`, `/plugins`, `/templates`, `/tmp`.

Если клиент следует редиректу на HTTP без HSTS, следующий запрос идёт без шифрования. По ответам видно смену схемы, причина в конфигурации неизвестна.

### Логи и скриншоты

- Логи: `raw/06_administrator_401.txt`, `raw/07_login_303.txt`, `raw/08_api_https_to_http_redirect.txt`, `raw/08_api_slash_headers.txt`, `raw/11_http_plain_check.txt`, `raw/13_retries_and_400.txt`
- Скриншоты: `screenshots/06_administrator_401.png`, `screenshots/06b_login_303.png`, `screenshots/07_api_https_to_http.png`

## 6. Сколько было запросов

| Этап | Запросов |
|---|---:|
| Заголовки, OPTIONS/HEAD, robots, контрольный 404 | 7 |
| `ffuf` (39 слов × 5 вариантов) | 195 |
| Подтверждение `/administrator`, `/login`, `/api` | 5 |
| Служебные файлы + повтор 3 таймаутов | 15 |
| Публичные файлы Joomla + повтор 2 таймаутов | 6 |
| Path traversal | 13 |
| Повтор `/etc/passwd`, фиксация 400 и HTTP `/api/` | 3 |
| **Итого** | **244** |

- `scripts/commands.sh` собран по материалам прогона. Во время сбора логов отдельно добавляли метки времени, поля `rc=`, `shell_match=`, `curl_err=` и обработку части повторов. Поэтому формат вывода скрипта может отличаться от `raw/*.txt`.
- PNG собраны из логов с замаскированными cookie с помощью `scripts/render_text_png.py`. В кадре видны команда и вывод без служебных строк. Для снимков `04`, `07`, `08` и `09` обёртки команд восстановили по `scripts/commands.sh`.
- Запросы, которые завершились по таймауту, повторили один раз. Первые ошибки остались в логах.
