import os
import time

import psycopg2
from flask import Flask, jsonify, request

app = Flask(__name__)


def get_db_connection():
    return psycopg2.connect(
        host=os.getenv("DB_HOST", "localhost"),
        database=os.getenv("DB_NAME", "postgres"),
        user=os.getenv("DB_USER", "postgres"),
        password=os.getenv("DB_PASSWORD", "postgres"),
        port=os.getenv("DB_PORT", "5432"),
        connect_timeout=3,
    )


def init_db():
    conn = get_db_connection()
    try:
        with conn, conn.cursor() as cur:
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS notes (
                    id SERIAL PRIMARY KEY,
                    text TEXT NOT NULL
                );
                """
            )
    finally:
        conn.close()


def init_db_with_retry(attempts=10, delay=2):
    for attempt in range(1, attempts + 1):
        try:
            init_db()
            return
        except psycopg2.Error:
            if attempt == attempts:
                raise
            time.sleep(delay)


def db_error_response():
    app.logger.exception("Database error")
    return jsonify(
        {
            "status": "error",
            "database": "unavailable",
            "detail": "database unavailable",
        }
    ), 503


@app.route("/api/health", methods=["GET"])
def health():
    try:
        conn = get_db_connection()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT 1 FROM missing_health_table;")
                cur.fetchone()
        finally:
            conn.close()
    except psycopg2.Error:
        return db_error_response()
    return jsonify({"status": "ok", "database": "ok"}), 200


@app.route("/api/notes", methods=["GET", "POST"])
def notes():
    if request.method == "POST":
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify(
                {"status": "error", "detail": "JSON body is required"}
            ), 400
        text = data.get("text")
        if not isinstance(text, str) or not text.strip():
            return jsonify(
                {
                    "status": "error",
                    "detail": "Field 'text' must be a non-empty string",
                }
            ), 400
        text = text.strip()
        try:
            conn = get_db_connection()
            try:
                with conn, conn.cursor() as cur:
                    cur.execute(
                        "INSERT INTO notes (text) VALUES (%s) RETURNING id;",
                        (text,),
                    )
                    note_id = cur.fetchone()[0]
            finally:
                conn.close()
        except psycopg2.Error:
            return db_error_response()
        return jsonify({"status": "ok", "id": note_id, "text": text}), 201

    try:
        conn = get_db_connection()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT id, text FROM notes ORDER BY id DESC;")
                rows = cur.fetchall()
        finally:
            conn.close()
    except psycopg2.Error:
        return db_error_response()
    return jsonify([{"id": row[0], "text": row[1]} for row in rows]), 200


if __name__ == "__main__":
    init_db_with_retry()
    app.run(host="0.0.0.0", port=5000)
