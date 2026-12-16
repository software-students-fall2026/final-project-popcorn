"""Calls from the frontend to the backend API.

Pages should only talk to the backend through the functions in this file,
so the backend can change without touching the pages.
"""

import requests
from flask import current_app

from . import auth_state

TIMEOUT_SECONDS = 5


class BackendError(Exception):
    """The backend could not be reached or returned an error.

    ``status_code`` is the backend's HTTP status (None if it couldn't be
    reached) and ``message`` is the backend's own ``"error"`` text, if any.
    """

    def __init__(self, text, status_code=None, message=None):
        super().__init__(text)
        self.status_code = status_code
        self.message = message


def _get(path):
    """GET a backend path like ``/movies/genres`` and return its JSON body."""
    url = f"{current_app.config['BACKEND_URL']}{path}"
    try:
        response = requests.get(url, timeout=TIMEOUT_SECONDS)
        response.raise_for_status()
    except requests.RequestException as error:
        raise BackendError(str(error)) from error
    return response.json()


def get_genres():
    """Return genres from Seth's backend route, e.g. ``[{"id": 28, "name": "Action"}]``."""
    return _get("/movies/genres")["genres"]


class NotSignedIn(BackendError):
    """The user has no valid login token (missing or expired)."""


def _error_message(response):
    """Return the backend's ``{"error": ...}`` text, or None."""
    try:
        body = response.json()
    except ValueError:
        return None
    return body.get("error") if isinstance(body, dict) else None


def _request(method, path, json=None, extra_headers=None):
    """Send an authenticated request to the backend.

    Adds the signed-in user's bearer token (plus any ``extra_headers``),
    returns the JSON body (or None for empty responses), and signs the user
    out if the token is rejected.
    """
    token = auth_state.get_token()
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    headers.update(extra_headers or {})
    url = f"{current_app.config['BACKEND_URL']}{path}"
    try:
        response = requests.request(
            method, url, json=json, headers=headers, timeout=TIMEOUT_SECONDS
        )
    except requests.RequestException as error:
        raise BackendError(str(error)) from error

    if response.status_code == 401:
        auth_state.sign_out()
        raise NotSignedIn("Sign in required")
    if response.status_code >= 400:
        raise BackendError(
            f"Backend returned HTTP {response.status_code}",
            status_code=response.status_code,
            message=_error_message(response),
        )
    if response.status_code == 204 or not response.content:
        return None
    return response.json()


def authenticate(action, username, password):
    """Log in or register; return the backend's ``{"account", "token"}`` body.

    ``action`` is ``"login"`` or ``"register"``. Rejected credentials raise
    BackendError with the backend's message (e.g. "Username already taken").
    """
    if action not in ("login", "register"):
        raise ValueError(f"Unknown auth action: {action!r}")
    url = f"{current_app.config['BACKEND_URL']}/auth/{action}"
    try:
        response = requests.post(
            url,
            json={"username": username, "password": password},
            timeout=TIMEOUT_SECONDS,
        )
    except requests.RequestException as error:
        raise BackendError(str(error)) from error
    if response.status_code >= 400:
        raise BackendError(
            f"Backend returned HTTP {response.status_code}",
            status_code=response.status_code,
            message=_error_message(response),
        )
    return response.json()


def logout():
    """End the signed-in user's backend session."""
    _request("POST", "/auth/logout")


def get_profile():
    """Return ``{"account", "watched", "watched_count"}`` for the signed-in user."""
    return _request("GET", "/profile")


def add_watched(tmdb_id):
    """Mark a movie as watched for the signed-in user."""
    return _request("POST", f"/profile/watched/{int(tmdb_id)}")


def remove_watched(tmdb_id):
    """Remove a movie from the signed-in user's watched list."""
    _request("DELETE", f"/profile/watched/{int(tmdb_id)}")


# ---------------------------------------------------------------------------
# Multiplayer rooms (backend: app/sessions/routes.py)
#
# A room looks like:
#   {
#       "join_code": "K7Q2MX",
#       "room_name": "Friday movie night",
#       "genre_ids": [35],
#       "movie_ids": [...],
#       "status": "lobby" | "playing" | "selecting" | "done",
#       "host_id": "<participant id>",
#       "participants": [
#           {"id": "...", "name": "Alex", "is_host": True, "finished": False},
#       ],
#   }
#
# Creating or joining a room also returns a secret ``player_key``. Requests
# a player makes as themselves (like starting the game) must send it.
# ---------------------------------------------------------------------------

PLAYER_KEY_HEADER = "X-Player-Key"


class RoomError(BackendError):
    """The backend refused a room request; ``message`` says why."""


class RoomNotFound(RoomError):
    """No room has that join code."""


class RoomClosed(RoomError):
    """The game already started, so no one else can join."""


_ROOM_ERRORS = {400: RoomError, 403: RoomError, 404: RoomNotFound, 409: RoomClosed}


def _room_request(method, path, json=None, player_key=None):
    """Call a ``/rooms`` route, turning refusals into room errors."""
    extra_headers = {PLAYER_KEY_HEADER: player_key} if player_key else None
    try:
        return _request(method, path, json=json, extra_headers=extra_headers)
    except BackendError as error:
        room_error = _ROOM_ERRORS.get(error.status_code)
        if room_error is None:
            raise
        raise room_error(
            str(error), status_code=error.status_code, message=error.message
        ) from error


def create_room(room_name, genre_ids, host_name):
    """Create a room with the host in it.

    Returns ``(room, host_participant_id, host_player_key)``.
    """
    body = _room_request(
        "POST",
        "/rooms",
        json={"room_name": room_name, "genre_ids": genre_ids, "name": host_name},
    )
    return body["room"], body["participant_id"], body["player_key"]


def get_room(join_code):
    """Return the room for a join code. Raises ``RoomNotFound``."""
    return _room_request("GET", f"/rooms/{join_code}")["room"]


def join_room(join_code, name):
    """Add a player to a room. Returns ``(room, participant_id, player_key)``.

    Raises ``RoomNotFound`` or ``RoomClosed``.
    """
    body = _room_request("POST", f"/rooms/{join_code}/join", json={"name": name})
    return body["room"], body["participant_id"], body["player_key"]


def start_room(join_code, player_key):
    """Host starts the game for everyone. Returns the updated room."""
    body = _room_request("POST", f"/rooms/{join_code}/start", player_key=player_key)
    return body["room"]


def get_matchup(join_code, player_key):
    """This player's current two movies.

    Returns ``{"round", "rounds_completed", "total_rounds", "completed",
    "movies": [movie, movie]}`` (``movies`` is empty once they've finished).
    """
    return _room_request("GET", f"/rooms/{join_code}/matchup", player_key=player_key)[
        "matchup"
    ]


def vote(join_code, player_key, movie_id, round_number):
    """Pick one of this player's two movies.

    Returns ``(room, next_matchup)``. Raises ``RoomClosed`` if that round was
    already played (e.g. a double-click) or the player has finished.
    """
    body = _room_request(
        "POST",
        f"/rooms/{join_code}/vote",
        json={"movie_id": movie_id, "round": round_number},
        player_key=player_key,
    )
    return body["room"], body["matchup"]


def get_candidates(join_code):
    """Everyone's winning movies once all players are done.

    Returns ``{"candidates": [{"movie", "vote_count", "selected_by"}, ...],
    "total_participants"}``.
    """
    return _room_request("GET", f"/rooms/{join_code}/candidates")


def select_movie(join_code, player_key, movie_id):
    """Host picks the final movie. Returns the result (see ``get_final_result``)."""
    body = _room_request(
        "POST",
        f"/rooms/{join_code}/select",
        json={"movie_id": movie_id},
        player_key=player_key,
    )
    return body["result"]


def get_final_result(join_code):
    """The movie the host picked.

    Returns ``{"winner": movie, "vote_count", "selected_by",
    "total_participants"}``.
    """
    return _room_request("GET", f"/rooms/{join_code}/result")["result"]


# ---------------------------------------------------------------------------
# Singleplayer sessions (backend: app/sessions/single_routes.py)
#
# A session looks like:
#   {
#       "session_id": "a1b2c3d4e5f6a7b8",
#       "mode": "single",
#       "genre_ids": [35],
#       "completed": False,
#       "matchup": {"round", "rounds_completed", "total_rounds", "completed",
#                   "movies": [movie, movie]},      # while playing
#       "result": {"winner", "rounds_completed", "movies_considered",
#                  "eliminated_ids"},               # once completed
#   }
# ---------------------------------------------------------------------------


class SessionError(BackendError):
    """The backend refused a singleplayer request; ``message`` says why."""


class SessionNotFound(SessionError):
    """No singleplayer session has that id."""


class SessionConflict(SessionError):
    """That round was already played, or the game is already over."""


_SESSION_ERRORS = {400: SessionError, 404: SessionNotFound, 409: SessionConflict}


def _session_request(method, path, json=None):
    """Call a ``/sessions`` route, turning refusals into session errors."""
    try:
        return _request(method, path, json=json)
    except BackendError as error:
        session_error = _SESSION_ERRORS.get(error.status_code)
        if session_error is None:
            raise
        raise session_error(
            str(error), status_code=error.status_code, message=error.message
        ) from error


def create_single_session(genre_ids):
    """Start a singleplayer game. Returns the session with its first matchup."""
    return _session_request("POST", "/sessions", json={"genre_ids": genre_ids})


def get_single_session(session_id):
    """Return a session: its current matchup, or its result once finished.

    Raises ``SessionNotFound``.
    """
    return _session_request("GET", f"/sessions/{session_id}")


def vote_single(session_id, movie_id, round_number):
    """Pick one of the two movies. Returns the session with the next matchup
    or, after the last round, the result.

    Raises ``SessionConflict`` if the round was already played.
    """
    return _session_request(
        "POST",
        f"/sessions/{session_id}/vote",
        json={"movie_id": movie_id, "round": round_number},
    )
