"""Tests for the signed-in user state."""

from flask import Flask

from app import auth_state


def test_sign_in_and_out(app):
    """sign_in stores the token and username; sign_out clears them."""
    with app.test_request_context():
        assert auth_state.get_token() is None
        assert auth_state.get_username() is None

        auth_state.sign_in("tok", "movie_fan")
        assert auth_state.get_token() == "tok"
        assert auth_state.get_username() == "movie_fan"

        auth_state.sign_out()
        assert auth_state.get_token() is None
        assert auth_state.get_username() is None


def make_protected_app():
    """A tiny app with one login-protected view."""
    protected = Flask(__name__)
    protected.secret_key = "test"

    @protected.get("/secret")
    @auth_state.login_required
    def secret():
        return "ok"

    @protected.get("/sign-in")
    def sign_in():
        auth_state.sign_in("tok", "movie_fan")
        return "signed in"

    return protected


def test_login_required_redirects_guests():
    """Guests are sent to the login page with a link back."""
    response = make_protected_app().test_client().get("/secret")

    assert response.status_code == 302
    assert response.headers["Location"] == "/login?next=/secret"


def test_login_required_allows_signed_in_users():
    """Signed-in users reach the view."""
    client = make_protected_app().test_client()
    client.get("/sign-in")

    response = client.get("/secret")

    assert response.status_code == 200
    assert response.get_data(as_text=True) == "ok"


def test_safe_next():
    """Only paths on this site are allowed as redirect targets."""
    assert auth_state.safe_next("/profile") == "/profile"
    assert auth_state.safe_next("//evil.example.com") == "/"
    assert auth_state.safe_next("https://evil.example.com", "/home") == "/home"
    assert auth_state.safe_next(None) == "/"


def test_csrf_token_is_stable_and_checked(app):
    """The form token stays the same per browser and must match exactly."""
    with app.test_request_context():
        assert not auth_state.csrf_valid("anything")
        token = auth_state.csrf_token()
        assert auth_state.csrf_token() == token
        assert auth_state.csrf_valid(token)
        assert not auth_state.csrf_valid("wrong")
        assert not auth_state.csrf_valid(None)
