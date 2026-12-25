# Лабораторная работа №1*. Безопасные проверки сайта

## Что нужно было сделать

Посмотреть, что обычный посетитель может узнать о сайте из ответов сервера. Заодно проверили, доступны ли служебные файлы и можно ли выйти за пределы каталога сайта. Пароли не подбирали, нагрузочных тестов не проводили.

Взяли `https://tk-riverhouse.ru/`. Проверяли 24 декабря 2026 года с 22:33 до 22:42 по Москве. Использовали только `GET`, `HEAD` и `OPTIONS`. Всего вышло 244 запроса. Из них 195 сделал `ffuf` с лимитом 3 запроса в секунду, остальные отправили по одному через `curl` с паузами.

## Что получилось

### Заголовки и методы

На `GET /` и `HEAD /robots.txt` получили `200`. На `OPTIONS /` тоже пришёл `200`, заголовка `Allow` не было. Несуществующий путь вернул страницу Joomla с кодом `404` и размером 3976 байт.

В ответах видны версии nginx и PHP (`1.30.9` и `8.2.34`). Есть HSTS и `nosniff`, но нет CSP, `X-Frame-Options`, `Referrer-Policy` и `Permissions-Policy`. HSTS задан без `includeSubDomains` и `preload`, а у cookie есть `HttpOnly`, но нет `Secure` и `SameSite`.

![Заголовки главной](screenshots/01_headers_root.png)
![Ответ на OPTIONS](screenshots/02_options_root.png)
![Страница 404 для сравнения](screenshots/02b_baseline_404.png)

### Скрытые пути и служебные файлы

Из 195 запросов `ffuf` 174 вернули `404`. На `.env`, проверенные файлы в `.git`, копии конфигурации и архивы тоже пришли `404`. Манифест `joomla.xml` вернул `403`.

Открыты стандартные файлы Joomla: `README.txt`, `htaccess.txt`, `web.config.txt`, `LICENSE.txt` и `robots.txt`. По `README.txt` видна ветка Joomla 4.x, а в `robots.txt` перечислены каталоги.

![Результаты ffuf](screenshots/03_ffuf_paths.png)
![Ответы на запросы к служебным файлам](screenshots/04_service_files.png)
![Публичные файлы Joomla](screenshots/05_public_joomla_files.png)
![Ответы для htaccess.txt и web.config.txt](screenshots/05b_public_htaccess_webconfig.png)

### Path traversal

Проверили 13 вариантов путей. Получили `400` и `404`. Один запрос вернул ответ после повтора. Признаков чтения `/etc/passwd` не нашли.

![Статусы и хеши ответов](screenshots/08_path_traversal.png)
![Повторные запросы и ответ 400](screenshots/09_traversal_retry_400.png)

### Редиректы и вход

Девять каталогов без слэша в конце, в том числе `/api`, отдавали `301` с HTTPS на HTTP. Для `/api/` сервер перенаправлял обратно на HTTPS, где API отвечал `404`. На `/administrator` получили `401` с Basic Auth, а `/login` вернул `303` на тот же адрес.

![Ответ Basic Auth](screenshots/06_administrator_401.png)
![Редирект /login на тот же адрес](screenshots/06b_login_303.png)
![Редирект /api с HTTPS на HTTP](screenshots/07_api_https_to_http.png)

## Итог

Прочитать закрытые файлы не получилось. Самое странное нашли в редиректах. Стоит убрать слэш в конце `/api/`, и сервер отправляет нас с HTTPS на HTTP, а потом обратно. С этого и начали бы правки. Ещё стоит проверить настройки cookie и убрать ненужные файлы Joomla.

Подробности в [evidence.md](evidence.md), исходные ответы в [raw/](raw/), материалы прогона в [scripts/](scripts/). Значения cookie в логах и на скриншотах скрыты.
