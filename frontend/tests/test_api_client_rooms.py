"""Tests for the multiplayer room calls in the API client."""

from types import SimpleNamespace

import pytest
import requests

from app import api_client

ROOM = {
    "join_code": "K7Q2MX",
    "room_name": "Movie night",
    "status": "lobby",
    "host_id": "host1",
    "participants": [{"id": "host1", "name": "Alex", "is_host": True}],
}


def reply(status_code=200, body=None, not_json=False):
    """Build a stand-in for ``requests.Response`` with a JSON body."""

    def json():
        if not_json:
            raise ValueError("not json")
        return body

    content = b"" if body is None and not not_json else b"{}"
    return SimpleNamespace(status_code=status_code, content=content, json=json)


@pytest.fixture(name="backend")
def fixture_backend(monkeypatch):
    """Record each request as ``(method, path, json)`` and send ``reply``.

    The headers of the last request are kept in ``backend.headers``.
    """
    backend = SimpleNamespace(reply=reply(200, {}), sent=[], headers={})

    def fake_request(method, url, **kwargs):
        path = "/" + url.split("://", 1)[1].split("/", 1)[1]
        backend.sent.append((method, path, kwargs.get("json")))
        backend.headers = kwargs.get("headers") or {}
        return backend.reply

    monkeypatch.setattr(requests, "request", fake_request)
    return backend


def test_create_room(app, backend):
    """create_room posts the form and returns the room, host id and key."""
    backend.reply = reply(
        201, {"room": ROOM, "participant_id": "host1", "player_key": "secret"}
    )
    with app.test_request_context():
        created = api_client.create_room("Movie night", [35], "Alex")

    assert created == (ROOM, "host1", "secret")
    assert "X-Player-Key" not in backend.headers
    assert backend.sent[-1] == (
        "POST",
        "/rooms",
        {"room_name": "Movie night", "genre_ids": [35], "name": "Alex"},
    )


def test_get_room(app, backend):
    """get_room asks for one room by code."""
    backend.reply = reply(200, {"room": ROOM})
    with app.test_request_context():
        assert api_client.get_room("K7Q2MX") == ROOM
    assert backend.sent[-1] == ("GET", "/rooms/K7Q2MX", None)


def test_join_room(app, backend):
    """join_room posts the player's name and returns their id and key."""
    backend.reply = reply(
        201, {"room": ROOM, "participant_id": "p2", "player_key": "secret2"}
    )
    with app.test_request_context():
        assert api_client.join_room("K7Q2MX", "Sam") == (ROOM, "p2", "secret2")
    assert backend.sent[-1] == ("POST", "/rooms/K7Q2MX/join", {"name": "Sam"})


def test_start_room(app, backend):
    """start_room proves it's the host by sending their secret key."""
    backend.reply = reply(200, {"room": ROOM})
    with app.test_request_context():
        assert api_client.start_room("K7Q2MX", "secret") == ROOM
    assert backend.sent[-1] == ("POST", "/rooms/K7Q2MX/start", None)
    assert backend.headers["X-Player-Key"] == "secret"


def test_get_matchup(app, backend):
    """get_matchup asks for this player's round with their key."""
    matchup = {"round": 1, "total_rounds": 20, "completed": False, "movies": []}
    backend.reply = reply(200, {"matchup": matchup})
    with app.test_request_context():
        assert api_client.get_matchup("K7Q2MX", "secret") == matchup
    assert backend.sent[-1] == ("GET", "/rooms/K7Q2MX/matchup", None)
    assert backend.headers["X-Player-Key"] == "secret"


def test_vote(app, backend):
    """vote sends the pick and round with the player's key."""
    matchup = {"round": 2, "completed": False}
    backend.reply = reply(200, {"room": ROOM, "matchup": matchup})
    with app.test_request_context():
        assert api_client.vote("K7Q2MX", "secret", 808, 1) == (ROOM, matchup)
    assert backend.sent[-1] == (
        "POST",
        "/rooms/K7Q2MX/vote",
        {"movie_id": 808, "round": 1},
    )
    assert backend.headers["X-Player-Key"] == "secret"


def test_get_candidates(app, backend):
    """get_candidates returns the backend's shortlist as is."""
    shortlist = {"candidates": [], "total_participants": 2}
    backend.reply = reply(200, shortlist)
    with app.test_request_context():
        assert api_client.get_candidates("K7Q2MX") == shortlist
    assert backend.sent[-1] == ("GET", "/rooms/K7Q2MX/candidates", None)


def test_select_movie(app, backend):
    """select_movie sends the pick with the host's key."""
    result = {"winner": {"title": "Shrek"}, "vote_count": 1}
    backend.reply = reply(200, {"room": ROOM, "result": result})
    with app.test_request_context():
        assert api_client.select_movie("K7Q2MX", "secret", 808) == result
    assert backend.sent[-1] == ("POST", "/rooms/K7Q2MX/select", {"movie_id": 808})
    assert backend.headers["X-Player-Key"] == "secret"


def test_get_final_result(app, backend):
    """get_final_result returns the picked movie for anyone."""
    result = {"winner": {"title": "Shrek"}, "vote_count": 1}
    backend.reply = reply(200, {"result": result})
    with app.test_request_context():
        assert api_client.get_final_result("K7Q2MX") == result
    assert backend.sent[-1] == ("GET", "/rooms/K7Q2MX/result", None)
    assert "X-Player-Key" not in backend.headers


@pytest.mark.parametrize(
    "status_code, error_class",
    [
        (400, api_client.RoomError),
        (403, api_client.RoomError),
        (404, api_client.RoomNotFound),
        (409, api_client.RoomClosed),
    ],
)
def test_room_refusals_become_room_errors(app, backend, status_code, error_class):
    """Backend refusals keep their status code and message."""
    backend.reply = reply(status_code, {"error": "Nope"})
    with app.test_request_context(), pytest.raises(error_class) as caught:
        api_client.get_room("K7Q2MX")
    assert caught.value.status_code == status_code
    assert caught.value.message == "Nope"


def test_other_backend_errors_stay_backend_errors(app, backend):
    """Server errors aren't treated as room refusals."""
    backend.reply = reply(502, {"error": "TMDB down"})
    with app.test_request_context(), pytest.raises(api_client.BackendError) as caught:
        api_client.get_room("K7Q2MX")
    assert not isinstance(caught.value, api_client.RoomError)
    assert caught.value.status_code == 502


def test_error_message_when_body_is_not_json(app, backend):
    """An error page that isn't JSON still raises, with no message."""
    backend.reply = reply(404, not_json=True)
    with app.test_request_context(), pytest.raises(api_client.RoomNotFound) as caught:
        api_client.get_room("K7Q2MX")
    assert caught.value.message is None


def test_error_message_when_body_is_not_a_dict(app, backend):
    """A JSON error body that isn't an object gives no message."""
    backend.reply = reply(400, ["unexpected"])
    with app.test_request_context(), pytest.raises(api_client.RoomError) as caught:
        api_client.get_room("K7Q2MX")
    assert caught.value.message is None
