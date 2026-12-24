from unittest.mock import MagicMock

import psycopg2
import pytest

import app as app_module


@pytest.fixture()
def client():
    app_module.app.config.update(TESTING=True)
    with app_module.app.test_client() as test_client:
        yield test_client


def make_fake_connection(rows=None, fetchone_value=None):
    conn = MagicMock()
    conn.__enter__.return_value = conn
    conn.__exit__.return_value = False
    cur = MagicMock()
    cur.__enter__.return_value = cur
    cur.__exit__.return_value = False
    cur.fetchall.return_value = rows if rows is not None else []
    cur.fetchone.return_value = fetchone_value
    conn.cursor.return_value = cur
    return conn, cur


def test_app_exists():
    assert app_module.app is not None


def test_routes_registered():
    rules = {rule.rule for rule in app_module.app.url_map.iter_rules()}
    assert "/api/notes" in rules
    assert "/api/health" in rules


def test_health_ok(client, monkeypatch):
    conn, cur = make_fake_connection(fetchone_value=(1,))
    monkeypatch.setattr(app_module, "get_db_connection", lambda: conn)

    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.get_json()["status"] == "ok"
    assert response.get_json()["database"] == "ok"
    assert cur.execute.called


def test_health_db_unavailable(client, monkeypatch):
    def fail():
        raise psycopg2.OperationalError("connection refused")

    monkeypatch.setattr(app_module, "get_db_connection", fail)

    response = client.get("/api/health")

    assert response.status_code == 503
    body = response.get_json()
    assert body["status"] == "error"
    assert body["database"] == "unavailable"
    assert body["detail"] == "database unavailable"
    assert "connection refused" not in response.get_data(as_text=True)


def test_get_notes(client, monkeypatch):
    conn, cur = make_fake_connection(rows=[(2, "second"), (1, "first")])
    monkeypatch.setattr(app_module, "get_db_connection", lambda: conn)

    response = client.get("/api/notes")

    assert response.status_code == 200
    assert response.get_json() == [
        {"id": 2, "text": "second"},
        {"id": 1, "text": "first"},
    ]
    assert "SELECT id, text FROM notes" in cur.execute.call_args[0][0]


def test_get_notes_db_unavailable(client, monkeypatch):
    def fail():
        raise psycopg2.OperationalError("connection refused")

    monkeypatch.setattr(app_module, "get_db_connection", fail)

    response = client.get("/api/notes")

    assert response.status_code == 503
    assert response.get_json()["status"] == "error"


def test_post_note(client, monkeypatch):
    conn, cur = make_fake_connection(fetchone_value=(7,))
    monkeypatch.setattr(app_module, "get_db_connection", lambda: conn)

    response = client.post(
        "/api/notes",
        json={"text": "  deploy check  "},
    )

    assert response.status_code == 201
    body = response.get_json()
    assert body == {"status": "ok", "id": 7, "text": "deploy check"}
    assert cur.execute.call_args[0][1] == ("deploy check",)


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"text": ""},
        {"text": "   "},
        {"text": 123},
    ],
)
def test_post_note_validation(client, payload):
    response = client.post("/api/notes", json=payload)

    assert response.status_code == 400
    assert response.get_json()["status"] == "error"


def test_post_note_non_json_body(client):
    response = client.post(
        "/api/notes",
        data="not-json",
        content_type="text/plain",
    )

    assert response.status_code == 400


def test_post_note_db_unavailable(client, monkeypatch):
    def fail():
        raise psycopg2.OperationalError("connection refused")

    monkeypatch.setattr(app_module, "get_db_connection", fail)

    response = client.post("/api/notes", json={"text": "hello"})

    assert response.status_code == 503
    assert response.get_json()["status"] == "error"
