"""The status endpoint that replaces whole-page auto-refresh."""

import pytest

from app import api_client
from app.multiplayer import room_version

ROOM = {
    "join_code": "ABC123",
    "status": "selecting",
    "host_id": "p1",
    "participants": [
        {
            "id": "p1",
            "name": "Alex",
            "is_host": True,
            "finished": True,
            "rounds_completed": 20,
        },
        {
            "id": "p2",
            "name": "Sam",
            "is_host": False,
            "finished": False,
            "rounds_completed": 7,
        },
    ],
}


def with_changes(**changes):
    """A copy of ROOM with top-level or first-player changes."""
    room = {**ROOM, "participants": [dict(p) for p in ROOM["participants"]]}
    for key, value in changes.items():
        if key in room:
            room[key] = value
        else:
            room["participants"][1][key] = value
    return room


@pytest.fixture(autouse=True)
def fixture_room(monkeypatch):
    """Serve ROOM for its join code; anything else is not found."""

    def get_room(join_code):
        if join_code != "ABC123":
            raise api_client.RoomNotFound("no room")
        return ROOM

    monkeypatch.setattr(api_client, "get_room", get_room)


def test_status_reports_version_and_progress(client):
    """The endpoint returns the room's status, fingerprint and each player's rounds."""
    body = client.get("/multi/ABC123/status").get_json()

    assert body["status"] == "selecting"
    assert body["version"] == room_version(ROOM)
    assert body["players"] == [
        {"id": "p1", "rounds_completed": 20, "finished": True},
        {"id": "p2", "rounds_completed": 7, "finished": False},
    ]


def test_status_unknown_room_is_404(client):
    """A bad join code is a 404, so polling pages don't break."""
    assert client.get("/multi/NOPE99/status").status_code == 404


def test_version_ignores_round_progress():
    """Progress alone doesn't change the version, so pages don't reload for it."""
    assert room_version(with_changes(rounds_completed=8)) == room_version(ROOM)


@pytest.mark.parametrize(
    "changes",
    [
        {"status": "done"},
        {"finished": True},
        {"name": "Samuel"},
    ],
)
def test_version_changes_when_a_reload_is_needed(changes):
    """Host picking, someone finishing or the player list changing all change it."""
    assert room_version(with_changes(**changes)) != room_version(ROOM)


def test_version_changes_when_someone_joins():
    """A new player changes the version, so the lobby shows them."""
    room = with_changes()
    room["participants"].append(
        {"id": "p3", "name": "Priya", "is_host": False, "finished": False}
    )
    assert room_version(room) != room_version(ROOM)
