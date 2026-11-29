from app import app


def test_app_exists():
    assert app is not None


def test_notes_route_registered():
    rules = [rule.rule for rule in app.url_map.iter_rules()]
    assert "/api/notes" in rules
