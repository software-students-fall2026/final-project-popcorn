"""Singleplayer pages

Flow:
    /single/start               pick genres; this starts a game
    /single/play/<session_id>   this-or-that: pick between two movies
    /single/result/<session_id> the winning movie once the game is finished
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


def _load_game(session_id):
    """fetch a game, or stop with a 404 / 502 page"""
    try:
        return api_client.get_single_session(session_id)
    except api_client.SessionNotFound:
        abort(404, description="No game has that id. Start a new one.")
    except api_client.BackendError:
        abort(502, description="Couldn't reach the movie server. Try again.")


def _record_pick(session_id):
    """send the pick from the form; return an error message, or None if it's fine"""
    try:
        api_client.vote_single(
            session_id,
            request.form.get("movie_id", type=int),
            request.form.get("round", type=int),
        )
    except api_client.SessionConflict:
        return None  # that round was already counted (a double-click)
    except api_client.SessionNotFound:
        abort(404, description="No game has that id. Start a new one.")
    except api_client.SessionError as session_error:
        return session_error.message or TRY_AGAIN
    except api_client.BackendError:
        return TRY_AGAIN
    return None


@bp.route("/play/<session_id>", methods=["GET", "POST"])
def play(session_id):
    """show the current two movies and record the player's pick"""
    error = None
    if request.method == "POST":
        error = _record_pick(session_id)
        if error is None:
            return redirect(url_for("single.play", session_id=session_id))

    game = _load_game(session_id)
    if game["completed"]:
        return redirect(url_for("single.result", session_id=session_id))

    return render_template(
        "this_or_that.html",
        heading="Singleplayer",
        matchup=game["matchup"],
        vote_url=url_for("single.play", session_id=session_id),
        error=error,
    )


@bp.get("/result/<session_id>")
def result(session_id):
    """show the winning movie once the game is finished"""
    game = _load_game(session_id)
    if not game["completed"]:
        return redirect(url_for("single.play", session_id=session_id))
    return render_template("result_single.html", result=game["result"])
