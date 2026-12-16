"""Tests for the singleplayer start page."""

import pytest

from app import api_client

GENRES = [{"id": 28, "name": "Action"}, {"id": 35, "name": "Comedy"}]


@pytest.fixture(name="genres_ok")
def fixture_genres_ok(monkeypatch):
    """Pretend the backend returns two genres."""
    monkeypatch.setattr(api_client, "get_genres", lambda: GENRES)


@pytest.fixture(name="genres_down")
def fixture_genres_down(monkeypatch):
    """Pretend the backend is unreachable."""

    def broken():
        raise api_client.BackendError("backend down")

    monkeypatch.setattr(api_client, "get_genres", broken)


GAME = {
    "session_id": "abc123",
    "completed": False,
    "matchup": {
        "round": 1,
        "rounds_completed": 0,
        "total_rounds": 20,
        "completed": False,
        "movies": [
            {"tmdb_id": 1, "title": "Movie 1"},
            {"tmdb_id": 2, "title": "Movie 2"},
        ],
    },
}


@pytest.fixture(name="game_ok")
def fixture_game_ok(monkeypatch):
    """Pretend the backend starts and serves a game. Records the genres sent."""
    started = []

    def create(genre_ids):
        started.append(genre_ids)
        return GAME

    monkeypatch.setattr(api_client, "create_single_session", create)
    monkeypatch.setattr(api_client, "get_single_session", lambda session_id: GAME)
    return started


def refuse_with(monkeypatch, name, error):
    """Make one API client call raise ``error``."""

    def refuse(*_args, **_kwargs):
        raise error

    monkeypatch.setattr(api_client, name, refuse)


@pytest.mark.usefixtures("genres_ok")
def test_start_page_lists_genres(client):
    """Every genre from the backend shows up as a checkbox."""
    response = client.get("/single/start")
    assert response.status_code == 200
    assert b"Pick genres" in response.data
    assert b'value="28"' in response.data
    assert b"Comedy" in response.data


@pytest.mark.usefixtures("genres_down")
def test_start_page_when_backend_is_down(client):
    """The page still loads and explains the problem."""
    response = client.get("/single/start")
    assert response.status_code == 200
    assert b"load genres" in response.data


@pytest.mark.usefixtures("genres_ok")
def test_genre_is_required(client):
    """Submitting without a genre shows an error."""
    response = client.post("/single/start")
    assert b"Choose at least one genre." in response.data


@pytest.mark.usefixtures("genres_ok")
def test_page_has_shared_nav(client):
    """The page uses base.html's nav with Home and Profile links."""
    response = client.get("/single/start")
    assert b'<a href="/">' in response.data
    assert b'href="/profile"' in response.data
    assert b"css/style.css" in response.data


@pytest.mark.usefixtures("genres_ok")
def test_valid_submission_starts_game(client, game_ok):
    """picking genres starts a game and goes to its play page"""
    response = client.post("/single/start", data={"genres": ["28", "35"]})
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/single/play/abc123")
    assert game_ok == [[28, 35]]


@pytest.mark.usefixtures("genres_ok")
def test_start_shows_backend_refusal(client, monkeypatch):
    """if the backend refuses, its message shows on the form"""
    refuse_with(
        monkeypatch,
        "create_single_session",
        api_client.SessionError("bad", status_code=400, message="Try more genres"),
    )
    response = client.post("/single/start", data={"genres": ["28"]})
    assert response.status_code == 200
    assert b"Try more genres" in response.data


@pytest.mark.usefixtures("genres_ok")
def test_start_when_backend_is_down(client, monkeypatch):
    """a backend outage shows a generic error instead of crashing"""
    refuse_with(monkeypatch, "create_single_session", api_client.BackendError("down"))
    response = client.post("/single/start", data={"genres": ["28"]})
    assert response.status_code == 200
    assert b"Something went wrong" in response.data


@pytest.mark.usefixtures("game_ok")
def test_play_page_shows_matchup(client):
    """the play page renders both movies"""
    response = client.get("/single/play/abc123")
    assert response.status_code == 200
    assert b"Movie 1" in response.data
    assert b"Movie 2" in response.data


def test_play_unknown_game(client, monkeypatch):
    """an unknown game id is a 404"""
    refuse_with(monkeypatch, "get_single_session", api_client.SessionNotFound("no"))
    assert client.get("/single/play/nope").status_code == 404


def test_play_when_backend_is_down(client, monkeypatch):
    """a backend outage on the play page is a 502"""
    refuse_with(monkeypatch, "get_single_session", api_client.BackendError("down"))
    assert client.get("/single/play/abc123").status_code == 502
