"""Tests for the health check route."""


def test_health_returns_ok(client):
    """GET /health responds 200 with status ok."""
    response = client.get("/health")
    assert response.status_code == 200
    assert response.get_json() == {"status": "ok"}


def test_create_app_applies_test_config(app):
    """Config passed to create_app overrides the defaults."""
    assert app.config["TESTING"] is True
