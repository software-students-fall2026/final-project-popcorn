"""Singleplayer pages

Flow:
    /single/start               pick genres; this starts a game
    /single/play/<session_id>   this-or-that: pick between two movies
"""

from flask import Blueprint, abort, redirect, render_template, request, url_for

from . import api_client

# group related routes so they can be registered on app together
# every single player page will have /single in URL
bp = Blueprint("single", __name__, url_prefix="/single")
TRY_AGAIN = "Something went wrong on our end. Please try again."


# get list of genres
def _load_genres():
    """get genres from backend; return ``(genres, error_message)``."""
    try:
        return api_client.get_genres(), None
    except api_client.BackendError:
        return [], "Unable to load genres, please refresh the page."


@bp.route("/start", methods=["GET", "POST"])
def start():
    """player picks genres to start a singleplayer session"""
    genres, error = _load_genres()
    picked = []

    if request.method == "POST":
        picked = request.form.getlist("genres", type=int)

        if not picked:
            error = "Choose at least one genre."
        else:
            try:
                game = api_client.create_single_session(picked)
            except api_client.SessionError as session_error:
                error = session_error.message or TRY_AGAIN
            except api_client.BackendError:
                error = TRY_AGAIN
            else:
                return redirect(url_for("single.play", session_id=game["session_id"]))

    return render_template(
        "start_single.html",
        genres=genres,
        error=error,
        picked=picked,
    )


@bp.get("/play/<session_id>")
def play(session_id):
    """show the current two movies for a game"""
    try:
        game = api_client.get_single_session(session_id)
    except api_client.SessionNotFound:
        abort(404, description="No game has that id. Start a new one.")
    except api_client.BackendError:
        abort(502, description="Couldn't reach the movie server. Try again.")

    return render_template(
        "this_or_that.html",
        heading="Singleplayer",
        matchup=game["matchup"],
        vote_url=url_for("single.play", session_id=session_id),
        error=None,
    )
