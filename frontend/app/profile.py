"""Profile page: the signed-in user's watched movies."""

from flask import Blueprint, flash, redirect, render_template, request, url_for

from . import api_client
from .auth_state import login_redirect, login_required, safe_next

bp = Blueprint("profile", __name__, url_prefix="/profile")


@bp.errorhandler(api_client.NotSignedIn)
def not_signed_in(_error):
    """An expired or missing token sends the user to log in again."""
    return login_redirect()


def _back(default):
    """Return to the page that sent the form, if it's one of ours."""
    return redirect(safe_next(request.form.get("next"), default))


@bp.get("")
@login_required
def page():
    """Show the user's watched movies."""
    try:
        data = api_client.get_profile()
    except api_client.NotSignedIn:
        raise
    except api_client.BackendError:
        return (
            render_template(
                "profile.html",
                error="Couldn't load your profile right now. Try again in a bit.",
            ),
            503,
        )
    return render_template(
        "profile.html",
        account=data["account"],
        watched=data["watched"],
        watched_count=data["watched_count"],
    )


@bp.post("/watched/<int:tmdb_id>")
@login_required
def add_watched(tmdb_id):
    """Mark a movie watched (e.g. from a results page), then go back."""
    try:
        movie = api_client.add_watched(tmdb_id)["watched"]
        flash(f"Added {movie['title']} to your watched list.")
    except api_client.NotSignedIn:
        raise
    except api_client.BackendError:
        flash("Couldn't mark that movie as watched. Try again.", "error")
    return _back(url_for("profile.page"))


@bp.post("/watched/<int:tmdb_id>/remove")
@login_required
def remove_watched(tmdb_id):
    """Remove a movie from the watched list."""
    try:
        api_client.remove_watched(tmdb_id)
        flash("Removed from your watched list.")
    except api_client.NotSignedIn:
        raise
    except api_client.BackendError:
        flash("Couldn't remove that movie. Try again.", "error")
    return _back(url_for("profile.page"))
