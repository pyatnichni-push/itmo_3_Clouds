# Лабораторная работа №1. Настройка Nginx

## Цель работы
Настроить веб-сервер Nginx в качестве единой точки входа, обратного прокси и балансировщика нагрузки перед сервисом заметок из Лабораторной работы №0, обеспечив его отказоустойчивость.

## Особенности конфигурации
* Из-за занятости системных портов `80` и `443` (которые почему-то у пары людей которых я спрашивала заняты не были т-т) в ОС Windows настроена работа Nginx на портах **`8080` (HTTP)** и **`8443` (HTTPS)**.
* Настроен принудительный редирект с HTTP на HTTPS (`301 Moved Permanently`) с самоподписанным SSL-сертификатом.
* Статика фронтенда отдается силами Nginx, а запросы на `/api` проксируются на `upstream` из двух запущенных инстансов бэкенда (`127.0.0.1:5000` и `127.0.0.1:5001`).
* Настроен псевдоним (`alias`) для пути `/docs`.
* Раздел `/admin` защищен базовой авторизацией (`auth_basic` + файл `htpasswd`) и отдает страницу `admin.html`.
* Включено ограничение частоты запросов (`limit_req`) для `/api` (`1r/s`, `burst=2`).
* Настроен второй виртуальный хост `site2.local` и кастомная страница ошибки `404`.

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

    # Сервер для HTTP (порт 8080) - перенаправляет на HTTPS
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

    # 7. Виртуальный хост (Второй проект - site2.local)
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

## Демонстрация работы и проверок

### 1. Балансировка нагрузки (`upstream`)
При обновлении страницы запросы `/api/notes` распределяются между двумя запущенными копиями бэкенда на портах `5000` и `5001`:

![Инстанс 5000](screenshots/term_5000.png)
![Инстанс 5001](screenshots/term_5001.png)

### 2. Отказоустойчивость (Failover)
Первый сервер (`5000`) принудительно остановлен (`Ctrl+C`). При обновлении страницы Nginx автоматически перенаправляет весь трафик на резервный сервер `5001`, сайт продолжает работать:

![Остановка первого бэкенда](screenshots/failover_stop.png)
![Работающий сайт после падения сервера](screenshots/failover_browser.png)

### 3. Псевдоним (`alias`) и кастомная страница `404`
Переход по пути `/docs` открывает каталог Nginx через директиву `alias`, а несуществующий адрес возвращает настроенную страницу ошибки:

![Страница docs](screenshots/docs_alias.png)
![Страница 404](screenshots/error_404.png)

### 4. Базовая авторизация (`/admin`) и виртуальный хост (`site2.local`)
При обращении к `/admin` запрашиваются учетные данные (`admin` / `admin`), после ввода открывается закрытая панель. Обращение по домену `site2.local` открывает изолированный второй проект:

![Окно авторизации](screenshots/admin_prompt.png)
![Панель администратора](screenshots/admin_success.png)
я долго с этим возилась, я не знаю, оно почему-то не сразу хорошо работало мяу .;)
![Виртуальный хост site2.local](screenshots/site2_browser.png)

### 5. Автоматическая проверка (`check.sh`)
Вывод скрипта `bash check.sh`, подтверждающий редирект `301`, срабатывание лимитера запросов (`503`) (тоже кстати не сразу заработало), защиту админки (`401`), ошибку `404` и разделение хостов:

![Результат check.sh часть 1](screenshots/check_sh_part1.png)
![Результат check.sh часть 2](screenshots/check_sh_part2.png)
