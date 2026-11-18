# Лабораторная работа №1. Настройка Nginx

## Что нужно было сделать
Поставить Nginx перед сервисом заметок из нулевой лабы, чтобы он работал как единая точка входа, разруливал запросы, балансировал нагрузку между двумя бэкендами и не давал сайту упасть, если один из серверов «приляжет».

## Как всё устроено и с чем пришлось повозиться

* **Нестандартные порты (`8080` и `8443`).** Стандартные `80` и `443` у меня в Windows оказались намертво заняты системными процессами (хотя у пары одногруппников, которых я спрашивала, всё завелось на стандартных, обидно т-т). Поэтому пришлось перенести работу Nginx на `8080` для HTTP и `8443` для HTTPS.
* **Принудительный HTTPS.** Настроила редирект `301` с `http://localhost:8080` на `https://localhost:8443` с самоподписанным SSL-сертификатом. Браузер на него конечно ругается, но исключение решает проблему.
* **Разделение фронта и бэка + балансировка.** Статику (`index.html`) отдаёт сам Nginx, а все запросы на `/api` проксирует в `upstream` на две запущенные копии Flask-сервера (порты `5000` и `5001`).
* **Псевдоним (`alias`).** Путь `/docs` настроила через `alias` на стандартную папку `html` внутри Nginx.
* **Админка с паролем (`/admin`).** Закрыла её через базовую авторизацию (`auth_basic` + файл `htpasswd`). Долго с ней возилась: сначала после ввода пароля вылетала 404, потом браузер кэшировал старую сессию и вообще перестал спрашивать пароль, но в итоге вынесла страницу в отдельный `admin.html`, и всё заработало как надо мяу .;)
* **Ограничение частоты запросов (`limit_req`).** Поставила лимит на `/api` не больше 1 запроса в секунду (`burst=2`), чтобы отсекать спам. Тоже завелось не с первой попытки, но в итоге скрипт честно поймал коды `503`.
* **Второй сайт и своя 404.** Добавила виртуальный хост `site2.local` (прописала его в `hosts`) и кастомную страницу ошибки `404`.

## Итоговый конфиг `nginx.conf`

```nginx
worker_processes  auto;

events {
    worker_connections  1024;
}

http {
    include       mime.types;
    default_type  application/octet-stream;

    # 1. Зона для ограничения частоты запросов на /api
    limit_req_zone \$binary_remote_addr zone=api_limit:10m rate=1r/s;

    # 2. Балансировка бэкендов
    upstream backend {
        server 127.0.0.1:5000;
        server 127.0.0.1:5001;
    }

    # Сервер для HTTP (порт 8080) — перенаправляет на HTTPS
    server {
        listen       8080;
        server_name  localhost;
        return 301 https://host:8443request_uri;
    }

    # Основной сервер с HTTPS (порт 8443)
    server {
        listen       8443 ssl;
        server_name  localhost;

        ssl_certificate      C:/nginx/ssl/cert.pem;
        ssl_certificate_key  C:/nginx/ssl/key.pem;

        # Статика фронтенда
        location / {
            root   C:/PythonProject;
            index  index.html;
        }

        # 3. Проксирование API с балансировкой и ограничением частоты
        location /api {
            limit_req zone=api_limit burst=2 nodelay;
            proxy_pass http://backend;
            proxy_set_header Host \$host;
            proxy_set_header X-Real-IP \$remote_addr;
        }

        # 4. Псевдоним (alias) для /docs
        location /docs {
            alias C:/nginx/html;
            index index.html;
        }

        # 5. Своя страница 404
        error_page 404 /404.html;
        location = /404.html {
            root C:/nginx/html;
        }

        # 6. Базовая авторизация для /admin
        location /admin {
            auth_basic "Admin Area";
            auth_basic_user_file C:/nginx/conf/htpasswd;
            root C:/nginx/html;
            try_files /admin.html =404;
        }
    }

    # 7. Виртуальный хост (Второй проект — site2.local)
    server {
        listen       8443 ssl;
        server_name  site2.local;

        ssl_certificate      C:/nginx/ssl/cert.pem;
        ssl_certificate_key  C:/nginx/ssl/key.pem;

        location / {
            default_type text/html;
            return 200 '<!DOCTYPE html><html><head><meta charset="utf-8"><title>Site 2</title></head><body style="text-align:center; margin-top:50px; background-color:#ffe4e1; font-family:sans-serif;"><h1>This is SITE 2!</h1><p>Второй виртуальный хост успешно работает.</p></body></html>';
        }
    }
}
```

## Проверка работы

### 1. Балансировка между двумя бэкендами
Запустила две копии сервера на портах `5000` и `5001` и несколько раз обновила страницу. В логах обоих терминалов видно, что запросы `/api/notes` прилетают по очереди на каждый из них:

![Инстанс 5000](screenshots/term_5000.png)
![Инстанс 5001](screenshots/term_5001.png)

### 2. Отказоустойчивость (главная цель лабы)
Принудительно погасила первый бэкенд (`5000`) через `Ctrl+C` и снова обновила страницу в браузере. Сайт даже не заметил потери половины бэкенда -- Nginx автоматически перекинул весь трафик на живой сервер `5001`:

![Остановка первого бэкенда](screenshots/failover_stop.png)
![Работающий сайт после падения сервера](screenshots/failover_browser.png)

### 3. Псевдоним `/docs` и своя страница 404
Переход по `/docs` открывает страницу из папки Nginx через `alias`, а любой несуществующий адрес ведёт на настроенную страницу ошибки:

![Страница docs](screenshots/docs_alias.png)
![Страница 404](screenshots/error_404.png)

### 4. Авторизация в `/admin` и второй сайт `site2.local`
При заходе на `/admin` браузер просит логин и пароль (`admin` / `admin`), и только после ввода пускает на страницу администратора. А по адресу `https://site2.local:8443` открывается второй виртуальный хост:

![Окно авторизации](screenshots/admin_prompt.png)
![Панель администратора](screenshots/admin_success.png)
![Виртуальный хост site2.local](screenshots/site2_browser.png)

### 5. Итоговый прогон скрипта `check.sh`
Запустила `bash check.sh`, чтобы проверить все пункты разом: редирект `301`, чередование ответов, срабатывание защиты от флуда (`503`), отказ в доступе без пароля (`401`), ошибку `404` и ответ второго хоста:

![Результат check.sh часть 1](screenshots/check_sh_part1.png)
![Результат check.sh часть 2](screenshots/check_sh_part2.png)

----------

*Бонус для хорошего настроения при проверке лабы:*
![Улыбнитесь](screenshots/ulibnites'.png)
