import os
import time

import psycopg2
from flask import Flask, jsonify, request

app = Flask(__name__)

# Сколько раз и с какой паузой пытаемся (пере)подключиться к PostgreSQL
# в рамках одного HTTP-запроса. Цель — пережить кратковременный рестарт БД.
DB_RETRY_ATTEMPTS = int(os.getenv("DB_RETRY_ATTEMPTS", "10"))
DB_RETRY_DELAY = float(os.getenv("DB_RETRY_DELAY", "0.5"))
DB_CONNECT_TIMEOUT = int(os.getenv("DB_CONNECT_TIMEOUT", "2"))


def db_params():
    return dict(
        host=os.getenv("DB_HOST", "localhost"),
        database=os.getenv("DB_NAME", "postgres"),
        user=os.getenv("DB_USER", "postgres"),
        password=os.getenv("DB_PASSWORD", "postgres"),
        port=os.getenv("DB_PORT", "5432"),
        connect_timeout=DB_CONNECT_TIMEOUT,
    )


def get_db_connection(attempts=None, delay=None):
    """Подключение к БД с повторами: 10 попыток по 0.5 с (~5 с суммарно)."""
    attempts = attempts or DB_RETRY_ATTEMPTS
    delay = DB_RETRY_DELAY if delay is None else delay
    last_error = None
    for i in range(attempts):
        try:
            return psycopg2.connect(**db_params())
        except psycopg2.Error as exc:
            last_error = exc
            if i < attempts - 1:
                time.sleep(delay)
    raise last_error


def init_db():
    attempts = DB_RETRY_ATTEMPTS
    delay = DB_RETRY_DELAY
    last_error = None
    for i in range(attempts):
        try:
            conn = get_db_connection(attempts=1)
            try:
                with conn:
                    with conn.cursor() as cur:
                        cur.execute(
                            """
                            CREATE TABLE IF NOT EXISTS notes (
                                id SERIAL PRIMARY KEY,
                                text TEXT NOT NULL
                            );
                            """
                        )
                return
            finally:
                conn.close()
        except psycopg2.Error as exc:
            last_error = exc
            if i < attempts - 1:
                time.sleep(delay)
    raise last_error


def db_error_response(exc):
    app.logger.warning("database unavailable: %s", exc)
    return (
        jsonify(
            {
                "status": "error",
                "error": "database unavailable",
                "detail": exc.__class__.__name__,
            }
        ),
        503,
    )


@app.route("/api/health", methods=["GET"])
def health():
    try:
        conn = get_db_connection()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT 1;")
                cur.fetchone()
        finally:
            conn.close()
    except psycopg2.Error as exc:
        return db_error_response(exc)
    return jsonify({"status": "ok", "database": "up"}), 200


@app.route("/api/notes", methods=["GET", "POST"])
def notes():
    if request.method == "POST":
        data = request.get_json(silent=True) or {}
        text = data.get("text")
        if not isinstance(text, str) or not text.strip():
            return jsonify({"status": "error", "error": "field 'text' is required"}), 400

    try:
        conn = get_db_connection()
    except psycopg2.Error as exc:
        return db_error_response(exc)

    try:
        with conn:
            with conn.cursor() as cur:
                if request.method == "POST":
                    cur.execute("INSERT INTO notes (text) VALUES (%s);", (text,))
                    return jsonify({"status": "ok"}), 201
                cur.execute("SELECT id, text FROM notes ORDER BY id DESC;")
                rows = cur.fetchall()
        return jsonify([{"id": r[0], "text": r[1]} for r in rows])
    except psycopg2.Error as exc:
        return db_error_response(exc)
    finally:
        conn.close()


@app.errorhandler(500)
def internal_error(exc):
    return jsonify({"status": "error", "error": "internal server error"}), 500


if __name__ == "__main__":
    init_db()
    app.run(host="0.0.0.0", port=5000, threaded=True)
