#!/bin/bash
# Скрипт проверки Лабы 1 (Nginx)

echo "=== 1. Редирект HTTP -> HTTPS ==="
curl -I http://localhost:8080

echo -e "\n=== 2. Фронтенд (HTTPS) ==="
curl -k -I https://localhost:8443

echo -e "\n=== 3. Балансировка (должны чередоваться ответы от разных бэкендов) ==="
for i in {1..4}; do curl -k -s https://localhost:8443/api/notes -o /dev/null -w "Request $i: %{http_code}\n"; done

echo -e "\n=== 4. Ограничение частоты (ожидаем 200, затем 503) ==="
for i in {1..10}; do curl -k -s https://localhost:8443/api/notes -o /dev/null -w "%{http_code} "; done; echo ""

echo -e "\n=== 5. Базовая авторизация /admin (без пароля) ==="
curl -k -I https://localhost:8443/admin

echo -e "\n=== 6. Ошибка 404 (своя страница) ==="
curl -k -I https://localhost:8443/nonexistent

echo -e "\n=== 7. Виртуальный хост site2.local ==="
curl -k -s https://site2.local:8443
