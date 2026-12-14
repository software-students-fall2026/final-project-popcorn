"""Test account endpoints using a fresh in-memory database per test."""

from datetime import UTC, datetime, timedelta
from hashlib import sha256
from unittest.mock import patch

import mongomock
import pytest
from werkzeug.security import check_password_hash

from app.db import get_db

PLAYER = {"username": "Popcorn_1", "password": "example-password"}


@pytest.fixture(autouse=True)
def mock_database(app):
    """Keep all requests away from the real MongoDB server."""
    app.extensions["mongo_client"] = mongomock.MongoClient()
    app.extensions.pop("mongo_ready", None)


@pytest.fixture(name="signup")
def register_player(client):
    """Register a player and return the response body."""
    response = client.post("/auth/register", json=PLAYER)
    assert response.status_code == 201
    return response.get_json()


def auth(body):
    """Build a bearer header from a successful registration or login."""
    return {"Authorization": f"Bearer {body['token']}"}


def test_register(app, client, signup):
    """Verify public fields, password hashing, token storage and auto-login."""
    with app.app_context():
        db = get_db()
        account = db.accounts.find_one({"username_key": "popcorn_1"})
        assert "password" not in account
        assert check_password_hash(account["password_hash"], PLAYER["password"])
        token = db.tokens.find_one({"account_id": account["_id"]})
        assert token["_id"] == sha256(signup["token"].encode()).hexdigest()
        assert signup["token"] not in str(token)

    expected = {"id": str(account["_id"]), "username": PLAYER["username"]}
    assert signup["account"] == expected
    response = client.get("/auth/me", headers=auth(signup))
    assert response.status_code == 200
    assert response.get_json() == expected


@pytest.mark.parametrize(
    "data",
    [
        [],
        {},
        dict(PLAYER, username=123),
        dict(PLAYER, username="ab"),
        dict(PLAYER, username="bad name"),
        dict(PLAYER, username="a" * 33),
        dict(PLAYER, password=None),
        dict(PLAYER, password="short"),
        dict(PLAYER, password="a" * 129),
    ],
)
def test_invalid_credentials(client, data):
    """Malformed input must never create a user or sign anyone in."""
    assert client.post("/auth/register", json=data).status_code == 400
    assert client.post("/auth/login", json=data).status_code == 401


@pytest.mark.usefixtures("signup")
def test_duplicate_username(client):
    """Changing capitalization cannot bypass username uniqueness."""
    data = dict(PLAYER, username="popcorn_1")
    assert client.post("/auth/register", json=data).status_code == 409


@pytest.mark.usefixtures("signup")
def test_failed_login(client):
    """Reject unknown users and incorrect passwords."""
    unknown = dict(PLAYER, username="Nobody")
    wrong = dict(PLAYER, password="incorrect")
    assert client.post("/auth/login", json=unknown).status_code == 401
    assert client.post("/auth/login", json=wrong).status_code == 401


def test_login_and_logout(client, signup):
    """Logging out on one device leaves the other signed in."""
    data = dict(PLAYER, username="popcorn_1")
    response = client.post("/auth/login", json=data)
    assert response.status_code == 200
    second = response.get_json()
    assert second["account"] == signup["account"]
    assert second["token"] != signup["token"]
    assert client.post("/auth/logout", headers=auth(second)).status_code == 204
    assert client.get("/auth/me", headers=auth(second)).status_code == 401
    assert client.get("/auth/me", headers=auth(signup)).status_code == 200


def test_anonymous(client):
    """Reject missing, malformed and unknown tokens."""
    for value in ["", "Basic abc", "Bearer", "Bearer unknown"]:
        headers = {"Authorization": value}
        assert client.get("/auth/me", headers=headers).status_code == 401
    assert client.post("/auth/logout").status_code == 204


def test_expired_token(client, signup):
    """Advance only the app clock so the expired token is still stored."""
    with patch("app.accounts.accounts.datetime") as clock:
        clock.now.return_value = datetime.now(UTC) + timedelta(days=8)
        assert client.get("/auth/me", headers=auth(signup)).status_code == 401


def test_deleted_account(app, client, signup):
    """A token cannot authenticate a deleted account."""
    with app.app_context():
        get_db().accounts.delete_one({"username_key": "popcorn_1"})
    assert client.get("/auth/me", headers=auth(signup)).status_code == 401
