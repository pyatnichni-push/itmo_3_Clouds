# Этап 1: Сборка зависимостей (Builder)
FROM python:3.13-slim AS builder

WORKDIR /app
COPY requirements.txt .
RUN pip install --user --no-cache-dir -r requirements.txt

# Этап 2: Финальный легкий образ
FROM python:3.13-slim

WORKDIR /app

# Создаем непривилегированного пользователя (не root)
RUN useradd -m appuser

# Копируем только установленные библиотеки из первого этапа
COPY --from=builder /root/.local /home/appuser/.local
ENV PATH=/home/appuser/.local/bin:$PATH

# Копируем код приложения (кэш библиотек при этом не слетает)
COPY app.py .

# Переключаемся на обычного пользователя
USER appuser

EXPOSE 5000

HEALTHCHECK --interval=30s --timeout=3s \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:5000/api/notes')" || exit 1

CMD ["python", "app.py"]
