"""Multiplayer pages.

Flow:
    /multi/start          host names the room, enters their name, picks genres
    /multi/<code>         lobby: share link, who's joined, host's Start button
    /multi/<code>/join    friends open the shared link and enter their name
    /multi/<code>/start   host presses Start (form post, no page of its own)
    /multi/<code>/play    this-or-that: 20 rounds of picking between two movies
    /multi/<code>/waiting after 20 rounds: who's done and who's still playing
    /multi/<code>/pick    everyone's winners; the host picks one, guests wait
    /multi/<code>/result  the movie the host picked
    /multi/<code>/status  small JSON the waiting pages poll for changes

Each browser remembers which player it is in the Flask session cookie:
its participant id under ``players[<join code>]`` and its secret player key
under ``player_keys[<join code>]``.
"""

import hashlib

from flask import (
    Blueprint,
    abort,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

from . import api_client

bp = Blueprint("multi", __name__, url_prefix="/multi")

TRY_AGAIN = "Something went wrong on our end. Please try again."

# Jade's algorithm plays 20 rounds. Used if the backend doesn't say.
DEFAULT_TOTAL_ROUNDS = 20


def _load_genres():
    """Fetch genres from the backend; return ``(genres, error_message)``."""
    try:
        return api_client.get_genres(), None
    except api_client.BackendError:
        return [], "Couldn't load genres right now. Try refreshing the page."


def _remember_player(join_code, participant_id, player_key):
    """Save which player this browser is in a room, and their secret key."""
    players = session.get("players", {})
    players[join_code] = participant_id
    session["players"] = players
    keys = session.get("player_keys", {})
    keys[join_code] = player_key
    session["player_keys"] = keys


def _current_player(join_code):
    """Return this browser's player id in a room, or None."""
    return session.get("players", {}).get(join_code)


def _player_key(join_code):
    """Return this browser's secret player key for a room, or None."""
    return session.get("player_keys", {}).get(join_code)


def _redirect_for_status(room):
    """Send someone to the page that matches where the room is now."""
    page = {
        "lobby": "multi.lobby",
        "playing": "multi.play",
        "selecting": "multi.pick",
        "done": "multi.result",
    }[room["status"]]
    return redirect(url_for(page, join_code=room["join_code"]))


def _host_name(room):
    """The host's name, for messages like "Alex is choosing"."""
    for player in room["participants"]:
        if player["is_host"]:
            return player["name"]
    return "The host"


@bp.app_template_global()
def room_version(room):
    """A short fingerprint that changes when a waiting page needs a reload.

    It covers the room's status and who is in it and finished, but not
    round-by-round progress, which the waiting page updates in place.
    """
    players = sorted(
        (player["id"], player["name"], bool(player.get("finished")))
        for player in room["participants"]
    )
    return hashlib.sha256(repr((room["status"], players)).encode()).hexdigest()[:16]


def _get_room_or_404(join_code):
    """Load a room, or show the not-found page."""
    try:
        return api_client.get_room(join_code)
    except api_client.RoomNotFound:
        abort(404, description="No room has that code. Check the link and try again.")


@bp.route("/start", methods=["GET", "POST"])
def start():
    """Host names the party room, enters their name and picks genres."""
    genres, error = _load_genres()
    room_name = ""
    host_name = ""
    picked = []

    if request.method == "POST":
        room_name = request.form.get("room_name", "").strip()
        host_name = request.form.get("host_name", "").strip()
        picked = request.form.getlist("genres", type=int)

        if not room_name:
            error = "Give your party room a name."
        elif not host_name:
            error = "Enter your name so your friends know who's hosting."
        elif not picked:
            error = "Pick at least one genre."
        else:
            try:
                room, host_id, host_key = api_client.create_room(
                    room_name, picked, host_name
                )
            except api_client.RoomError as room_error:
                error = room_error.message or TRY_AGAIN
            except api_client.BackendError:
                error = TRY_AGAIN
            else:
                _remember_player(room["join_code"], host_id, host_key)
                return redirect(url_for("multi.lobby", join_code=room["join_code"]))

    return render_template(
        "start_multi.html",
        genres=genres,
        error=error,
        room_name=room_name,
        host_name=host_name,
        picked=picked,
    )


@bp.get("/<join_code>")
def lobby(join_code):
    """Waiting room: share link, players, and the host's Start button."""
    room = _get_room_or_404(join_code)
    participant_id = _current_player(room["join_code"])
    if participant_id is None:
        return redirect(url_for("multi.join", join_code=room["join_code"]))
    if room["status"] != "lobby":
        return _redirect_for_status(room)

    return render_template(
        "lobby_multi.html",
        room=room,
        is_host=participant_id == room["host_id"],
        share_link=url_for("multi.join", join_code=room["join_code"], _external=True),
    )


@bp.route("/<join_code>/join", methods=["GET", "POST"])
def join(join_code):
    """Friends from the group chat enter their name to join."""
    room = _get_room_or_404(join_code)
    if _current_player(room["join_code"]) is not None:
        return redirect(url_for("multi.lobby", join_code=room["join_code"]))

    error = None
    name = ""
    if room["status"] != "lobby":
        error = "This game already started, so you can't join it."
    elif request.method == "POST":
        name = request.form.get("name", "").strip()
        if not name:
            error = "Enter your name so your friends know who you are."
        else:
            try:
                room, participant_id, player_key = api_client.join_room(
                    room["join_code"], name
                )
            except api_client.RoomClosed:
                error = "This game already started, so you can't join it."
            except api_client.RoomError as room_error:
                error = room_error.message or TRY_AGAIN
            except api_client.BackendError:
                error = TRY_AGAIN
            else:
                _remember_player(room["join_code"], participant_id, player_key)
                return redirect(url_for("multi.lobby", join_code=room["join_code"]))

    return render_template("join_multi.html", room=room, error=error, name=name)


@bp.post("/<join_code>/start")
def start_game(join_code):
    """Host starts the game for everyone."""
    room = _get_room_or_404(join_code)
    participant_id = _current_player(room["join_code"])
    if participant_id != room["host_id"]:
        abort(403)
    try:
        api_client.start_room(room["join_code"], _player_key(room["join_code"]))
    except api_client.RoomClosed:
        pass  # Already started (e.g. a double-click); the lobby shows that.
    except api_client.RoomError:
        abort(403)  # This browser's key is missing or wasn't accepted
    return redirect(url_for("multi.play", join_code=room["join_code"]))


def _record_pick(join_code, player_key):
    """Send the pick from the form. Returns ``(next_url, error_message)``."""
    try:
        _, next_matchup = api_client.vote(
            join_code,
            player_key,
            request.form.get("movie_id", type=int),
            request.form.get("round", type=int),
        )
    except api_client.RoomClosed:
        # That round was already counted (e.g. a double-click): just show
        # whatever round they're really on now.
        return url_for("multi.play", join_code=join_code), None
    except api_client.RoomError as room_error:
        return None, room_error.message or TRY_AGAIN
    if next_matchup["completed"]:
        return url_for("multi.waiting", join_code=join_code), None
    return url_for("multi.play", join_code=join_code), None


@bp.route("/<join_code>/play", methods=["GET", "POST"])
def play(join_code):
    """This-or-that: show this player's two movies and record their pick.

    After their last round, players go to the waiting page.
    """
    room = _get_room_or_404(join_code)
    if _current_player(room["join_code"]) is None:
        return redirect(url_for("multi.join", join_code=room["join_code"]))
    if room["status"] != "playing":
        return _redirect_for_status(room)

    player_key = _player_key(room["join_code"])
    error = None
    if request.method == "POST":
        next_url, error = _record_pick(room["join_code"], player_key)
        if error is None:
            return redirect(next_url)

    try:
        matchup = api_client.get_matchup(room["join_code"], player_key)
    except api_client.RoomError:
        abort(403)  # This browser's key is missing or wasn't accepted
    if matchup["completed"]:
        return redirect(url_for("multi.waiting", join_code=room["join_code"]))

    return render_template(
        "this_or_that.html",
        heading=room["room_name"],
        matchup=matchup,
        vote_url=url_for("multi.play", join_code=room["join_code"]),
        error=error,
    )


@bp.get("/<join_code>/waiting")
def waiting(join_code):
    """After a player's 20 rounds: everyone's progress until all are done.

    Progress comes from each player's ``rounds_completed`` and ``finished``
    fields. Until the backend sends ``rounds_completed``, it shows as 0.
    """
    room = _get_room_or_404(join_code)
    participant_id = _current_player(room["join_code"])
    if participant_id is None:
        return redirect(url_for("multi.join", join_code=room["join_code"]))
    if room["status"] != "playing":
        return _redirect_for_status(room)

    total_rounds = room.get("total_rounds", DEFAULT_TOTAL_ROUNDS)
    players = [
        {
            "id": player["id"],
            "name": player["name"],
            "is_host": player["is_host"],
            "is_you": player["id"] == participant_id,
            "finished": player.get("finished", False),
            "rounds_completed": min(player.get("rounds_completed", 0), total_rounds),
        }
        for player in room["participants"]
    ]
    you = next((player for player in players if player["is_you"]), None)

    return render_template(
        "waiting_multi.html",
        room=room,
        players=players,
        total_rounds=total_rounds,
        you_finished=bool(you and you["finished"]),
        still_playing=sum(1 for player in players if not player["finished"]),
    )


@bp.route("/<join_code>/pick", methods=["GET", "POST"])
def pick(join_code):
    """Everyone's winners. The host picks one; guests wait and watch."""
    room = _get_room_or_404(join_code)
    participant_id = _current_player(room["join_code"])
    if participant_id is None:
        return redirect(url_for("multi.join", join_code=room["join_code"]))
    if room["status"] != "selecting":
        return _redirect_for_status(room)

    is_host = participant_id == room["host_id"]
    error = None
    if request.method == "POST":
        if not is_host:
            abort(403)
        try:
            api_client.select_movie(
                room["join_code"],
                _player_key(room["join_code"]),
                request.form.get("movie_id", type=int),
            )
        except api_client.RoomClosed:
            pass  # Already picked (e.g. a double-click); show the result.
        except api_client.RoomError as room_error:
            error = room_error.message or TRY_AGAIN
        if error is None:
            return redirect(url_for("multi.result", join_code=room["join_code"]))

    return render_template(
        "pick_multi.html",
        room=room,
        is_host=is_host,
        host_name=_host_name(room),
        shortlist=api_client.get_candidates(room["join_code"]),
        error=error,
    )


@bp.get("/<join_code>/result")
def result(join_code):
    """The movie the host picked. Anyone with the link can see it."""
    room = _get_room_or_404(join_code)
    if room["status"] != "done":
        return _redirect_for_status(room)
    return render_template(
        "result_multi.html",
        room=room,
        host_name=_host_name(room),
        result=api_client.get_final_result(room["join_code"]),
    )


@bp.get("/<join_code>/status")
def status(join_code):
    """What the lobby, waiting and pick pages poll instead of reloading."""
    room = _get_room_or_404(join_code)
    return jsonify(
        status=room["status"],
        version=room_version(room),
        players=[
            {
                "id": player["id"],
                "rounds_completed": player.get("rounds_completed", 0),
                "finished": player.get("finished", False),
            }
            for player in room["participants"]
        ],
    )
