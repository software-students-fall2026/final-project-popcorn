"""Tests for the login, sign-up and logout pages (the backend is faked)."""

import re

import pytest

from app import api_client, auth_state

ACCOUNT = {"account": {"id": "abc", "username": "Movie_Fan"}, "token": "tok"}


def csrf_from(client, path="/login"):
    """Load a form page and return its CSRF token."""
    html = client.get(path).get_data(as_text=True)
    return re.search(r'name="csrf" value="([^"]+)"', html).group(1)


def raise_(error):
    """Return a function that raises ``error``."""

    def raiser(*_args, **_kwargs):
        raise error

    return raiser


@pytest.fixture(name="calls")
def fixture_calls(monkeypatch):
    """Fake a successful backend login/register and record the calls."""
    calls = []

    def fake(action, username, password):
        calls.append((action, username, password))
        return ACCOUNT

    monkeypatch.setattr(api_client, "authenticate", fake)
    return calls


@pytest.mark.parametrize(
    "path, title", [("/login", "Log in"), ("/register", "Sign up")]
)
def test_form_pages_render_in_site_layout(client, path, title):
    """Both forms use the shared layout (nav and TMDB footer)."""
    response = client.get(path)
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert f"<h1>{title}</h1>" in html
    assert "<nav>" in html and "tmdb-credit" in html


def test_register_page_shows_rules(client):
    """The sign-up form explains username and password rules."""
    assert "3–32 letters" in client.get("/register").get_data(as_text=True)


def test_login_signs_in_and_follows_next(client, calls):
    """A successful login stores the user and returns to ``next``."""
    csrf = csrf_from(client)

    response = client.post(
        "/login",
        data={
            "csrf": csrf,
            "username": " Movie_Fan ",
            "password": "pw",
            "next": "/profile",
        },
    )

    assert response.status_code == 302
    assert response.headers["Location"] == "/profile"
    assert calls == [("login", "Movie_Fan", "pw")]
    with client.session_transaction() as session:
        assert session[auth_state.TOKEN_KEY] == "tok"
        assert session[auth_state.USERNAME_KEY] == "Movie_Fan"


def test_register_signs_in_and_goes_home(client, calls):
    """Signing up without ``next`` lands on the home page."""
    csrf = csrf_from(client, "/register")

    response = client.post(
        "/register", data={"csrf": csrf, "username": "new_fan", "password": "pw"}
    )

    assert response.headers["Location"] == "/"
    assert calls[0][0] == "register"


def test_next_cannot_leave_the_site(client, calls):
    """``next`` pointing at another site is ignored."""
    csrf = csrf_from(client)

    response = client.post(
        "/login",
        data={
            "csrf": csrf,
            "username": "a",
            "password": "b",
            "next": "//evil.example.com",
        },
    )

    assert response.headers["Location"] == "/"
    assert calls


def test_bad_csrf_is_rejected(client, calls):
    """A form without the right token isn't sent to the backend."""
    client.get("/login")

    response = client.post(
        "/login", data={"csrf": "wrong", "username": "a", "password": "b"}
    )

    assert response.status_code == 400
    assert "form expired" in response.get_data(as_text=True)
    assert not calls


def test_backend_error_message_is_shown(client, monkeypatch):
    """The backend's reason (e.g. a taken username) is shown on the form."""
    monkeypatch.setattr(
        api_client,
        "authenticate",
        raise_(
            api_client.BackendError(
                "HTTP 409", status_code=409, message="Username already taken"
            )
        ),
    )
    csrf = csrf_from(client, "/register")

    response = client.post(
        "/register", data={"csrf": csrf, "username": "taken", "password": "pw"}
    )
    html = response.get_data(as_text=True)

    assert response.status_code == 409
    assert "Username already taken" in html
    assert 'value="taken"' in html


def test_backend_error_without_message(client, monkeypatch):
    """An error with no message falls back to a generic one."""
    monkeypatch.setattr(
        api_client,
        "authenticate",
        raise_(api_client.BackendError("HTTP 500", status_code=500)),
    )
    csrf = csrf_from(client)

    response = client.post(
        "/login", data={"csrf": csrf, "username": "a", "password": "b"}
    )

    assert response.status_code == 500
    assert "Please try again." in response.get_data(as_text=True)


def test_backend_unreachable(client, monkeypatch):
    """A connection failure shows a friendly message."""
    monkeypatch.setattr(
        api_client, "authenticate", raise_(api_client.BackendError("down"))
    )
    csrf = csrf_from(client)

    response = client.post(
        "/login", data={"csrf": csrf, "username": "a", "password": "b"}
    )

    assert response.status_code == 503
    assert "Could not reach Popcorn" in response.get_data(as_text=True)


def sign_in(client):
    """Mark the test client as signed in; return its CSRF token."""
    with client.session_transaction() as session:
        session[auth_state.TOKEN_KEY] = "tok"
        session[auth_state.USERNAME_KEY] = "Movie_Fan"
        session[auth_state.CSRF_KEY] = "test-csrf"
    return "test-csrf"


def test_signed_in_users_skip_the_form(client):
    """Visiting /login while signed in goes straight to ``next``."""
    sign_in(client)

    response = client.get("/login?next=/profile")

    assert response.headers["Location"] == "/profile"


def test_nav_for_guests_and_signed_in_users(client):
    """Guests see Log in / Sign up; signed-in users see their name and Log out."""
    guest = client.get("/login").get_data(as_text=True)
    assert 'href="/login?next=/login"' in guest
    assert "Log out" not in guest

    sign_in(client)
    html = client.get("/single/start").get_data(as_text=True)
    assert "Movie_Fan" in html
    assert "Log out" in html
    assert 'href="/register' not in html


def test_logout(client, monkeypatch):
    """Logging out ends the backend session and clears the browser session."""
    logged_out = []
    monkeypatch.setattr(api_client, "logout", lambda: logged_out.append(True))
    csrf = sign_in(client)

    response = client.post("/logout", data={"csrf": csrf})

    assert response.headers["Location"] == "/"
    assert logged_out == [True]
    with client.session_transaction() as session:
        assert auth_state.TOKEN_KEY not in session


def test_logout_still_works_if_backend_fails(client, monkeypatch):
    """A backend error doesn't keep the user signed in."""
    monkeypatch.setattr(api_client, "logout", raise_(api_client.BackendError("down")))
    csrf = sign_in(client)

    client.post("/logout", data={"csrf": csrf})

    with client.session_transaction() as session:
        assert auth_state.TOKEN_KEY not in session


def test_logout_needs_csrf(client, monkeypatch):
    """A forged logout request is ignored."""
    monkeypatch.setattr(api_client, "logout", raise_(AssertionError("called")))
    sign_in(client)

    response = client.post("/logout", data={"csrf": "wrong"})

    assert response.headers["Location"] == "/"
    with client.session_transaction() as session:
        assert session[auth_state.TOKEN_KEY] == "tok"


def test_account_redirects_to_profile(client):
    """The old /account page now points at the profile."""
    response = client.get("/account")

    assert response.status_code == 302
    assert response.headers["Location"] == "/profile"
