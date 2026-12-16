"""Tests for authenticated backend requests."""

from unittest.mock import Mock

import pytest
import requests

from app import api_client, auth_state


def fake_response(status_code=200, body=None):
    """Build a fake requests.Response."""
    response = Mock()
    response.status_code = status_code
    response.content = b"" if body is None else b"{}"
    response.json.return_value = body
    return response


@pytest.fixture(name="backend")
def fixture_backend(monkeypatch):
    """Replace requests.request with a mock; set its return_value per test."""
    fake = Mock(return_value=fake_response(200, {}))
    monkeypatch.setattr(requests, "request", fake)
    return fake


def test_request_sends_token_when_signed_in(app, backend):
    """The bearer token is attached for signed-in users."""
    backend.return_value = fake_response(200, {"ok": True})
    with app.test_request_context():
        auth_state.sign_in("tok", "movie_fan")
        assert api_client.get_profile() == {"ok": True}

    args, kwargs = backend.call_args
    assert args == ("GET", f"{app.config['BACKEND_URL']}/profile")
    assert kwargs["headers"] == {"Authorization": "Bearer tok"}


def test_request_without_token_sends_no_header(app, backend):
    """Guests send no Authorization header."""
    with app.test_request_context():
        api_client.get_profile()

    assert backend.call_args.kwargs["headers"] == {}


def test_401_signs_out_and_raises(app, backend):
    """A rejected token signs the user out."""
    backend.return_value = fake_response(401, {"error": "Sign in required"})
    with app.test_request_context():
        auth_state.sign_in("expired", "movie_fan")
        with pytest.raises(api_client.NotSignedIn):
            api_client.get_profile()
        assert auth_state.get_token() is None


def test_http_error_raises_backend_error(app, backend):
    """Other error statuses become BackendError."""
    backend.return_value = fake_response(500, {"error": "boom"})
    with app.test_request_context(), pytest.raises(api_client.BackendError):
        api_client.get_profile()


def test_network_error_raises_backend_error(app, backend):
    """Connection failures become BackendError."""
    backend.side_effect = requests.ConnectionError("down")
    with app.test_request_context(), pytest.raises(api_client.BackendError):
        api_client.get_profile()


def test_add_watched_posts(app, backend):
    """add_watched POSTs to the backend and returns its body."""
    backend.return_value = fake_response(201, {"watched": {"tmdb_id": 348}})
    with app.test_request_context():
        assert api_client.add_watched(348) == {"watched": {"tmdb_id": 348}}

    assert backend.call_args.args == (
        "POST",
        f"{app.config['BACKEND_URL']}/profile/watched/348",
    )


def test_remove_watched_deletes(app, backend):
    """remove_watched DELETEs and handles the empty 204 response."""
    backend.return_value = fake_response(204)
    with app.test_request_context():
        assert api_client.remove_watched(348) is None

    assert backend.call_args.args == (
        "DELETE",
        f"{app.config['BACKEND_URL']}/profile/watched/348",
    )


def test_authenticate_posts_credentials(app, monkeypatch):
    """authenticate sends the username and password to the backend."""
    response = fake_response(201, {"token": "tok"})
    fake_post = Mock(return_value=response)
    monkeypatch.setattr(requests, "post", fake_post)

    with app.app_context():
        assert api_client.authenticate("register", "fan", "pw") == {"token": "tok"}

    assert fake_post.call_args.args[0] == f"{app.config['BACKEND_URL']}/auth/register"
    assert fake_post.call_args.kwargs["json"] == {"username": "fan", "password": "pw"}


def test_authenticate_rejection_keeps_backend_message(app, monkeypatch):
    """Rejected credentials raise BackendError with the backend's message."""
    response = fake_response(401, {"error": "Invalid username or password"})
    monkeypatch.setattr(requests, "post", Mock(return_value=response))

    with app.app_context(), pytest.raises(api_client.BackendError) as caught:
        api_client.authenticate("login", "fan", "wrong")

    assert caught.value.status_code == 401
    assert caught.value.message == "Invalid username or password"


def test_authenticate_network_error(app, monkeypatch):
    """Connection failures become BackendError without a status."""
    monkeypatch.setattr(
        requests, "post", Mock(side_effect=requests.ConnectionError("down"))
    )

    with app.app_context(), pytest.raises(api_client.BackendError) as caught:
        api_client.authenticate("login", "fan", "pw")

    assert caught.value.status_code is None


def test_authenticate_rejects_unknown_action(app):
    """Only login and register are allowed."""
    with app.app_context(), pytest.raises(ValueError):
        api_client.authenticate("delete", "fan", "pw")


def test_logout_posts_with_token(app, backend):
    """logout POSTs to the backend with the user's token."""
    backend.return_value = fake_response(204)
    with app.test_request_context():
        auth_state.sign_in("tok", "fan")
        api_client.logout()

    assert backend.call_args.args == (
        "POST",
        f"{app.config['BACKEND_URL']}/auth/logout",
    )
    assert backend.call_args.kwargs["headers"]["Authorization"] == "Bearer tok"
