"""Login, sign up and logout for Popcorn."""

from flask import Blueprint, redirect, render_template, request

from . import api_client, auth_state

auth = Blueprint("auth", __name__)

TITLES = {"login": "Log in", "register": "Sign up"}


@auth.app_context_processor
def inject_auth():
    """Make the signed-in user and form token available to every template."""
    return {
        "current_username": auth_state.get_username(),
        "csrf_token": auth_state.csrf_token,
    }


def _account_form(action):
    """Show and handle the login or sign-up form."""
    next_url = auth_state.safe_next(request.values.get("next"))
    if auth_state.get_token():
        return redirect(next_url)

    error = None
    username = ""
    status = 200
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        if not auth_state.csrf_valid(request.form.get("csrf")):
            error, status = "Your form expired. Please try again.", 400
        else:
            try:
                body = api_client.authenticate(
                    action, username, request.form.get("password", "")
                )
            except api_client.BackendError as exc:
                if exc.status_code is None:
                    error, status = "Could not reach Popcorn. Please try again.", 503
                else:
                    error = exc.message or "Please try again."
                    status = exc.status_code
            else:
                auth_state.sign_in(body["token"], body["account"]["username"])
                return redirect(next_url)

    return (
        render_template(
            "auth.html",
            page=action,
            title=TITLES[action],
            error=error,
            username=username,
            next_url=next_url,
        ),
        status,
    )


@auth.route("/login", methods=["GET", "POST"])
def login():
    """Log in to an existing account."""
    return _account_form("login")


@auth.route("/register", methods=["GET", "POST"])
def register():
    """Create an account and log in."""
    return _account_form("register")


@auth.post("/logout")
def logout():
    """Log out here and on the backend."""
    if not auth_state.csrf_valid(request.form.get("csrf")):
        return redirect("/")
    try:
        api_client.logout()
    except api_client.BackendError:
        pass  # signing out locally is what matters; the token expires anyway
    auth_state.sign_out()
    return redirect("/")


@auth.get("/account")
def account():
    """Old account page; the profile page replaced it."""
    return redirect("/profile")
