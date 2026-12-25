# Lab 1* — безопасное исследование `https://tk-riverhouse.ru/`

- **Цель:** `https://tk-riverhouse.ru/`
- **Дата и время работ:** 2026-12-24, 22:33–22:42 (UTC+03:00)
- **Редакция (2026-12-24):** значения `Set-Cookie` во всех `raw/*.txt` заменены на `...` (имя cookie оставлено, значение скрыто); PNG-скриншоты перегенерированы из отредактированных логов в виде фрагментов терминальной сессии. Реальные значения cookie в deliverable отсутствуют.
- **Периметр:** только публичные HTTP/HTTPS-запросы к целевому хосту.
- **Политика безопасности:** только `GET`, `HEAD`, `OPTIONS`; `POST`, `PUT`, `DELETE`, подбор паролей/логинов, эксплуатация и нагрузочные проверки не выполнялись. Тела ответов `403` не сохранялись; тела `400` и `401` сохранены для иллюстрации, а для `404` сохранён только фрагмент (1200 байт) baseline-страницы для сравнения soft-404; секретов в них нет. Для traversal фиксировались только статус, размер, хеш и признаки `root:`/`/bin/*sh`.
- **Объём:** 244 HTTP-запроса суммарно (195 из них — ffuf со скоростью `-rate 3`, `-t 2`; остальные — последовательные curl с паузами 0.35–0.5 с).
- **Скрипты и словарь:** `scripts/commands.sh` (сводная реконструкция команд, см. оговорку в шапке), `scripts/wordlist_paths.txt` (39 базовых слов), `scripts/summarize_ffuf.py`, `scripts/render_text_png.py`.

## Сводка результатов

| # | Проверка | Итог |
|---|---|---|
| 1 | HTTP-заголовки, методы, security-заголовки, версии | **Интересная находка (конфигурационные недочёты):** раскрыты точные версии nginx/PHP, отсутствуют CSP/X-Frame-Options/Referrer-Policy/Permissions-Policy, HSTS без `includeSubDomains`, cookie без `Secure`/`SameSite`. Эксплуатируемой уязвимости нет. |
| 2 | Скрытые пути и файлы через ffuf | **Не сработало (утечек нет):** из 195 запросов 174 — `404`; секретных файлов/бэкапов/архивов не найдено. Получена карта публичной поверхности: 5×`200`, 9×`301`, 1×`303`, 1×`401`, 5×`403`. |
| 3 | Служебные файлы и резервные копии | **Не сработало (доступа к секретам нет):** `/.env`, `/.git/*`, `configuration.php.bak/.old/~`, архивы, `nginx.conf` — `404`; `joomla.xml` — `403`. **Интересная находка:** публично доступны стандартные файлы Joomla `README.txt`, `htaccess.txt`, `web.config.txt`, `LICENSE.txt`, `robots.txt`. |
| 4 | Path traversal | **Не сработало:** nginx отвечает `400 Bad Request` на `../` и URL-encoded варианты, либо `404`; признаков `root:` и чтения `/etc/passwd` нет. |
| 5 | Дополнительно: редиректы, `/administrator`, `/login` | **Интересная находка:** HTTPS-запросы к каталогам (`/api`, `/cache`, `/components`, `/images`, `/media`, `/modules`, `/plugins`, `/templates`, `/tmp`) редиректят на `http://...` (downgrade-редирект); `/administrator` закрыт `401 Basic Auth`; `/login` отдаёт `303` на тот же URL. |

**Общий вывод:** реальной эксплуатируемой уязвимости, несанкционированного доступа, чтения секретов или path traversal не обнаружено. Найдены слабости конфигурации/hardening: раскрытие версий, неполный набор security-заголовков и cookie-флагов, а также HTTPS→HTTP редиректы для каталогов. Цель лабораторной работы — провести несколько классов безопасных проверок и зафиксировать доказательства — достигнута.

---

## 1. HTTP-заголовки, методы и конфигурация

### Команды

```bash
curl -sS --max-time 20 --max-filesize 1048576 -D - -o /dev/null 'https://tk-riverhouse.ru/'
curl -sS --max-time 20 -X OPTIONS -D - -o /dev/null 'https://tk-riverhouse.ru/'
curl -sS --max-time 20 -I 'https://tk-riverhouse.ru/robots.txt'
curl -sS --max-time 20 -D - -o /dev/null 'https://tk-riverhouse.ru/definitely-not-existing-9f3a7c'
```

### Ключевые результаты

- `GET /` → **HTTP/2 200**.
- `OPTIONS /` → **HTTP/2 200**, обычный ответ приложения; заголовок `Allow` не возвращается.
- `HEAD /robots.txt` → **HTTP/2 200**, `content-length: 829`.
- Несуществующий путь → **HTTP/2 404**, размер тела `3976` байт (кастомная страница Joomla «404 - Страница не найдена»); это используется как baseline для фильтрации soft-404.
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

1. **Раскрытие точных версий (CWE-200, low):**
   - `Server: nginx/1.30.9` присутствует на всех ответах, включая страницу ошибки `400 Bad Request`, где в теле также выводится `nginx/1.30.9`.
   - `X-Powered-By: PHP/8.2.34` на динамических страницах.
   - На `/api/` раскрывается `X-Powered-By: JoomlaAPI/1.0`.
   - Это облегчает fingerprinting и подбор известных эксплойтов под версию, но само по себе не является доказанной уязвимостью; проверка CVE и эксплуатация не проводились.
2. **Неполный набор security-заголовков:**
   - присутствуют: `Strict-Transport-Security`, `X-Content-Type-Options: nosniff`;
   - отсутствуют: `Content-Security-Policy`, `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy`.
3. **HSTS:** `max-age=31536000;` без `includeSubDomains` и `preload`.
4. **Cookie:** установлен Joomla-подобный cookie с `path=/; HttpOnly`, но без `Secure` и `SameSite`. В логах значение cookie скрыто как `...`, имя сохранено.
5. **Методы:** проверены только `OPTIONS` и `HEAD`; `PUT`/`DELETE` не отправлялись.

### Артефакты

- Логи: `raw/01_headers_root.txt`, `raw/01_headers_robots.txt`, `raw/02_options_root.txt`, `raw/02_head_robots.txt`, `raw/03_robots_body.txt`, `raw/04_baseline_404_headers.txt`, `raw/04_baseline_404_body_head.txt`
- Скриншоты: `screenshots/01_headers_root.png`, `screenshots/02_options_root.png`, `screenshots/02b_baseline_404.png`

**Итог проверки:** интересная находка (конфигурационные недочёты), критической/эксплуатируемой уязвимости не выявлено.

---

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

Словарь `scripts/wordlist_paths.txt`: 39 базовых слов (`admin`, `administrator`, `login`, `backup`, `config`, `configuration.php`, `.env`, `.git`, `.git/HEAD`, `.git/config`, `robots.txt`, `sitemap.xml`, `test`, `old`, `api`, `uploads`, `tmp`, `logs`, `cache`, `components`, `modules`, `plugins`, `templates`, `media`, `images`, `README.txt`, `htaccess.txt`, `LICENSE.txt`, `nginx.conf`, `server-status`, `error.log`, `composer.json`, `install`, `installation`, ...). С расширениями `.bak`, `.old`, `.zip`, `.txt` — **195 запросов**.

### Результаты

- Всего ответов, не отфильтрованных как `404`: **21**.
- Остальные **174** запроса вернули `404` (кастомная страница 3976 байт) и были отфильтрованы.
- Распределение статусов: `200` — 5, `301` — 9, `303` — 1, `401` — 1, `403` — 5.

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

### Интерпретация

- Секретных файлов вроде `.env`, `.git/HEAD`, `.git/config`, `*.bak`, `*.old`, `*.zip`, архивов и `nginx.conf` не найдено.
- `configuration.php`, `info.php`, `phpinfo.php`, `server-status`, `sitemap.xml` закрыты `403`; `administrator` — `401 Basic Auth` (подробнее в разделе 5).
- Публичные `README.txt`, `htaccess.txt`, `web.config.txt`, `LICENSE.txt` — стандартные файлы дистрибутива Joomla, не секреты, но лишняя информация о CMS/окружении (раздел 3).
- Все 9 каталогов с `301` редиректят на **HTTP**, а не на HTTPS — см. раздел 5.
- `/login` отдаёт `303` с `Location` на самого себя — аномалия, не подтверждённая как уязвимость.

### Артефакты

- Логи: `raw/05_ffuf_paths_console.txt`, `raw/05_ffuf_paths.json`, `raw/05_ffuf_summary.txt`
- Скриншот: `screenshots/03_ffuf_paths.png`

**Итог проверки:** не сработало — скрытых секретов/бэкапов не обнаружено; получена карта публичной поверхности.

---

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

Команды и логика — в `scripts/commands.sh` (реконструкция; формат вывода мог отличаться из-за обёрток, полей `rc=` и retry); фактический вывод — в `raw/09_service_files.txt`.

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

- Прямого доступа к `.env`, `.git`, резервным копиям конфигурации, архивам и `nginx.conf` нет — все `404`.
- `configuration.php` и `joomla.xml` закрыты (`403`), `administrator` дополнительно прикрыт Basic Auth (`401`).
- Публичные `README.txt`, `htaccess.txt`, `web.config.txt`, `LICENSE.txt` — стандартные файлы Joomla; `README.txt` раскрывает ветку **Joomla 4.x** (без точной patch-версии), `robots.txt` — структуру каталогов Joomla. Это low/info disclosure и кандидаты на удаление/ограничение доступа, но не утечка секретов.
- Во время первых запросов к `configuration.php.old`, `configuration.php~`, `joomla.xml` и публичным файлам наблюдались единичные сетевые таймауты; повторные запросы дали указанные выше ответы.

### Артефакты

- Логи: `raw/09_service_files.txt`, `raw/10_public_joomla_files.txt`, `raw/14_public_files_retry.txt`, `raw/03_robots_body.txt`
- Скриншоты: `screenshots/04_service_files.png`, `screenshots/05_public_joomla_files.png`, `screenshots/05b_public_htaccess_webconfig.png`

**Итог проверки:** не сработало (доступа к служебным секретам нет); интересная находка — публичные стандартные файлы Joomla.

---

## 4. Path traversal

### Команда (шаблон)

```bash
curl -sS --path-as-is --max-time 12 --max-filesize 65536 \
  -D /tmp/hdr -o /tmp/body -w '%{http_code}|%{size_download}|%{content_type}' \
  'https://tk-riverhouse.ru/<payload>'
```

Проверено 13 вариантов: `../` без нормализации, URL-encoded `%2e%2e`, `%2f`, двойное кодирование `%252e%252e%252f`, обратные слэши, вложенные пути `/images/...`, `/templates/riverhouse/...`, `/templates/riverhouse/css/...`, `/static/...`, `/index.php/...`, прямой `/etc/passwd`. Для каждого ответа проверялись только метаданные, SHA-256 и совпадения `^root:.*:0:0:` / `/bin/.*sh`; тело не выводилось.

### Результаты

- `../`, `%2e%2e`, `%2e%2e%2f` и вложенные варианты с `../` → **400 Bad Request**, размер `157`, одинаковый префикс SHA-256 (16 hex) `aa4c6eae5c8e85b0`.
- Тело `400` — стандартная страница nginx:

```html
<html>
<head><title>400 Bad Request</title></head>
<body>
<center><h1>400 Bad Request</h1></center>
<hr><center>nginx/1.30.9</center>
</body>
</html>
```

- Двойное кодирование, `..%5c`, прямой `/etc/passwd` (после повтора) → **404**, кастомная страница `3976` байт, префикс SHA-256 (16 hex) `b30ee624ceb11077`.
- `/templates/riverhouse/css/%2e%2e%2f...` → **404**, `242` байта, стандартный nginx `404` (`5afd9abfe1cf0ef1`).
- **`root_match=0` и `shell_match=0` во всех успешных ответах; ни один вариант не вернул содержимое `/etc/passwd`.**

### Артефакты

- Логи: `raw/12_path_traversal.txt`, `raw/13_retries_and_400.txt`
- Скриншоты: `screenshots/08_path_traversal.png`, `screenshots/09_traversal_retry_400.png`

**Итог проверки:** не сработало — traversal заблокирован nginx (нормализация/400) и приложением (404).

---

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

- `/administrator` → **401 Unauthorized**, `WWW-Authenticate: Basic realm="Restricted Area"`, тело `Unauthorized` (12 байт). Учётные данные не подбирались.
- `/login` → **303 See Other**, `Location: https://tk-riverhouse.ru/login` (редирект на тот же URL). Возможна петля/некорректная настройка маршрута, но это не проверялось глубже.
- `/api` (HTTPS) → **301**, `Location: http://tk-riverhouse.ru/api/` — **редирект с HTTPS на HTTP**.
- `http://tk-riverhouse.ru/api/` → **301**, `Location: https://tk-riverhouse.ru:443/api/`.
- `https://tk-riverhouse.ru/api/` → **404**, `content-type: application/vnd.api+json; charset=utf-8`, `X-Powered-By: JoomlaAPI/1.0`.
- `http://tk-riverhouse.ru/` → **301**, `Location: https://tk-riverhouse.ru:443/` (порт 443 указан явно).
- Аналогичные `301 → http://...` обнаружены ffuf для `/cache`, `/components`, `/images`, `/media`, `/modules`, `/plugins`, `/templates`, `/tmp`.

### Оценка

- **HTTPS→HTTP downgrade-редирект (low/medium, конфигурация):** для каталогов без завершающего слэша nginx формирует абсолютный `Location` со схемой `http`. Для браузеров с HSTS (`max-age=31536000`) это обычно смягчается принудительным апгрейдом, но для клиентов без HSTS создаёт лишний незащищённый хоп; вероятная причина — неучёт `X-Forwarded-Proto`/`absolute_redirect`/`port_in_redirect` за reverse proxy. Данных не раскрывает, RCE/утечки не даёт.
- **Basic Auth на `/administrator`** — дополнительный барьер; признаков обхода без учётных данных нет.
- **`/login` 303 на себя** — подозрительная аномалия; не классифицируется как уязвимость без дополнительной проверки, которая выходила бы за рамки безопасного пассивного сканирования.

### Артефакты

- Логи: `raw/06_administrator_401.txt`, `raw/07_login_303.txt`, `raw/08_api_https_to_http_redirect.txt`, `raw/08_api_slash_headers.txt`, `raw/11_http_plain_check.txt`, `raw/13_retries_and_400.txt`
- Скриншоты: `screenshots/06_administrator_401.png`, `screenshots/06b_login_303.png`, `screenshots/07_api_https_to_http.png`

**Итог:** интересная находка (downgrade-редирект и аномалия `/login`); доступа к закрытой зоне нет.

---

## 6. Бюджет запросов и воспроизводимость

| Этап | Запросов |
|---|---:|
| Заголовки, OPTIONS/HEAD, robots, baseline 404 | 7 |
| `ffuf` (39 слов × 5 вариантов) | 195 |
| Подтверждение `/administrator`, `/login`, `/api` | 5 |
| Служебные файлы + повтор 3 таймаутов | 15 |
| Публичные файлы Joomla + повтор 2 таймаутов | 6 |
| Path traversal | 13 |
| Повтор `/etc/passwd`, фиксация 400 и HTTP `/api/` | 3 |
| **Итого** | **244** |

- Основные команды и словарь сведены в `scripts/commands.sh` и `scripts/wordlist_paths.txt`. Скрипт — реконструкция, а не дословный генератор `raw/*.txt`: обёртки, метки времени, поля `rc=`, `shell_match=`, `curl_err=` и часть retry добавлялись при сборе, поэтому формат вывода может отличаться.
- Все PNG-скриншоты собраны из отредактированных реальных логов скриптом `scripts/render_text_png.py`: тёмный фон, моноширинный шрифт (Liberation Mono), приглашение shell `gnuser@apc:~/itmo_3_Clouds/lab1_star$ <команда>` и реальный вывод. Служебные строки `# date`/`# target`/`# command`/`# policy`/`# body_bytes`/`# curl_rc`/`# retry` в кадре не показываются — команда вынесена в приглашение; для `04`/`07`/`08`/`09` команда-обёртка реконструирована по `scripts/commands.sh`. Значения `Set-Cookie` на скринах заменены на `=...`.
- Единичные таймауты curl (на фоне остальных успешных ответов) повторялись один раз и разрешились; исходные ошибки сохранены в логах.

## 7. Итоговый вывод

Лабораторная цель выполнена: проведены 4 класса безопасных проверок (конфигурация/заголовки, ffuf-перебор, служебные файлы/бэкапы, path traversal) плюс анализ редиректов и защищённых точек входа. В пределах выбранного периметра и лимита запросов **реальной эксплуатируемой уязвимости, чтения секретов, обхода аутентификации или path traversal не найдено**.

Зафиксированные слабости носят характер hardening/configuration:

1. Раскрытие точных версий `nginx/1.30.9` и `PHP/8.2.34` (и `JoomlaAPI/1.0`).
2. Отсутствие CSP, `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy`; неполные HSTS и cookie-флаги.
3. HTTPS→HTTP редиректы для каталогов (`/api`, `/cache`, `/components`, `/images`, `/media`, `/modules`, `/plugins`, `/templates`, `/tmp`).
4. Публично доступные стандартные файлы Joomla (`README.txt`, `htaccess.txt`, `web.config.txt`, `LICENSE.txt`, `robots.txt`), раскрывающие CMS и структуру каталогов.
