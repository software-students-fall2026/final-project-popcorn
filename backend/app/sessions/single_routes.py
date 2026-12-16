"""HTTP routes for singleplayer sessions.

    POST /sessions                     start a game
    GET  /sessions/<session_id>        current matchup, or the result if finished
    POST /sessions/<session_id>/vote   pick one of the two movies

Signing in is optional. If the request has a valid ``Authorization: Bearer``
token, the games are linked to the player's account.
"""

from flask import Blueprint

from app.movies.source import TMDBError
from app.sessions import gameplay, single
from app.sessions.routes import _account_id, _body, tmdb_unavailable

bp = Blueprint("single_sessions", __name__, url_prefix="/sessions")
bp.register_error_handler(TMDBError, tmdb_unavailable)


@bp.errorhandler(single.SessionError)
@bp.errorhandler(gameplay.GameplayError)
def session_error(error):
    """turn session and game problems into a JSON error with the right status"""
    return {"error": str(error)}, error.status


@bp.post("")
def create():
    """start a game. Body: ``{"genre_ids": [35, 27]}``."""
    data = _body()
    session = single.create_session(data.get("genre_ids"), account_id=_account_id())
    return session, 201


@bp.get("/<session_id>")
def details(session_id):
    """the current matchup or the result once the game is finished"""
    return single.public_session(single.get_session(session_id))


@bp.post("/<session_id>/vote")
def vote(session_id):
    """pick a movie. Body: ``{"movie_id": 550, "round": 3}``"""
    data = _body()
    return single.vote(session_id, data.get("movie_id"), data.get("round"))
