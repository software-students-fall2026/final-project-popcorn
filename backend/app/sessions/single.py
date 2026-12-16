"""Singleplayer sessions: start a game, get the current matchup, and vote.

Sessions are stored in the ``sessions`` collection with ``mode: "single"``::

    {
        "session_id": "a1b2c3d4e5f6a7b8",
        "mode": "single",
        "genre_ids": [35, 27],
        "account_id": "..." | None,
        "state": {...},               # the matchup algorithm's game state
        "created_at": datetime,
        "completed_at": datetime | None,
    }
"""

import secrets
from datetime import UTC, datetime

from app.db import get_db
from app.matchup.algorithm import TOTAL_ROUNDS, initialize_game
from app.matchup.results import get_singleplayer_result
from app.movies import get_movie_pool
from app.profile import get_excluded_ids, mark_seen
from app.sessions import gameplay

# need to est mode for every singleplayer session
MODE = "single"

# algorithm needs one more movie than it has rounds
POOL_SIZE = TOTAL_ROUNDS + 1


# bad request handling
class SessionError(Exception):
    """A session request that can't be done; ``status`` is the HTTP code."""

    status = 400


class SessionNotFound(SessionError):
    """No session has that id."""

    status = 404


class SessionConflict(SessionError):
    """The request doesn't fit the session's current state."""

    status = 409


def _clean_genre_ids(genre_ids):
    """Check that at least one genre id was given, and that they are numbers."""
    if not isinstance(genre_ids, list) or not genre_ids:
        raise SessionError("Pick at least one genre")
    try:
        return [int(genre_id) for genre_id in genre_ids]
    except (TypeError, ValueError) as error:
        raise SessionError("Genre ids must be numbers") from error


def create_session(genre_ids, account_id=None):
    """Start a singleplayer game and save its first state."""
    # ensure valid genre ids
    genre_ids = _clean_genre_ids(genre_ids)

    movies = get_movie_pool(
        genre_ids, count=POOL_SIZE, exclude_ids=get_excluded_ids(account_id)
    )

    # remove duplicate movie ids while keeping order the same
    movie_ids = list(dict.fromkeys(movie["tmdb_id"] for movie in movies))
    if len(movie_ids) < 2:
        raise SessionError("Not enough movies in those genres. Try adding another.")

    # with a small pool the game is just shorter: one round per extra movie
    total_rounds = min(TOTAL_ROUNDS, len(movie_ids) - 1)
    state = initialize_game(movies, total_rounds=total_rounds)

    session = {
        "session_id": secrets.token_hex(8),
        "mode": MODE,
        "genre_ids": genre_ids,
        "account_id": account_id,
        "state": state,
        "created_at": datetime.now(UTC),
        "completed_at": None,
    }
    get_db().sessions.insert_one(session)

    if account_id is not None:
        mark_seen(account_id, movie_ids)

    # public session builds clean response for the front-end to utilize
    return public_session(session)


def public_session(session):
    """builds the API response for either mid-game matchup or the end result"""
    state = session["state"]
    response = {
        "session_id": session["session_id"],
        "mode": session["mode"],
        "genre_ids": session["genre_ids"],
        "completed": state["completed"],
    }
    if state["completed"]:
        # only possible once the game is over or it raises exception
        response["result"] = get_singleplayer_result(state)
    else:
        response["matchup"] = gameplay.matchup_view(state)
    return response


# load a session based on the id
def get_session(session_id):
    """Return the stored session, or raise ``SessionNotFound``."""
    session = get_db().sessions.find_one({"session_id": str(session_id), "mode": MODE})
    if session is None:
        raise SessionNotFound("No session has that id")
    return session


def vote(session_id, movie_id, round_number):
    """Record the player's pick and return the next matchup or the result."""
    session = get_session(session_id)
    state = session["state"]
    previous_rounds = state["rounds_completed"]

    # raises a GameplayError (400/409) if the pick isn't allowed
    new_state = gameplay.play(state, movie_id, round_number)

    changes = {"state": new_state}
    if new_state["completed"]:
        changes["completed_at"] = datetime.now(UTC)

    # save before building the response, so a refresh always finds the final state
    # the rounds check stops two requests from both counting
    saved = get_db().sessions.update_one(
        {"_id": session["_id"], "state.rounds_completed": previous_rounds},
        {"$set": changes},
    )
    if saved.modified_count == 0:
        raise SessionConflict("That round was already answered")

    session["state"] = new_state
    return public_session(session)
