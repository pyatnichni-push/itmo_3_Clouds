import os
import psycopg2
from flask import Flask, request, jsonify, send_from_directory

app = Flask(__name__, static_folder='.')

# --- Настройки подключения к PostgreSQL ---
DB_CONFIG = {
    'host': 'localhost',
    'port': 5432,
    'user': 'postgres',
    'password': 'postgres',  # Тот самый пароль, который мы проверили
    'dbname': 'postgres'
}

def get_conn():
    return psycopg2.connect(**DB_CONFIG)

def init_db():
    """Создаёт таблицу notes, если её нет."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                CREATE TABLE IF NOT EXISTS notes (
                    id SERIAL PRIMARY KEY,
                    text VARCHAR(255) NOT NULL
                );
            """)
        conn.commit()

# --- API ---

@app.route('/api/notes', methods=['GET'])
def get_notes():
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id, text FROM notes ORDER BY id;")
            rows = cur.fetchall()
    notes = [{'id': r[0], 'text': r[1]} for r in rows]
    return jsonify(notes)

@app.route('/api/notes', methods=['POST'])
def add_note():
    data = request.get_json()
    text = data.get('text', '').strip()
    if not text:
        return jsonify({'error': 'empty text'}), 400
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("INSERT INTO notes (text) VALUES (%s) RETURNING id;", (text,))
            new_id = cur.fetchone()[0]
        conn.commit()
    return jsonify({'id': new_id, 'text': text}), 201

# --- Фронтенд ---

@app.route('/')
def index():
    return send_from_directory('.', 'index.html')

if __name__ == '__main__':
    init_db()
    app.run(host='127.0.0.1', port=5000, debug=True)