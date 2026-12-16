"""Tests for the singleplayer pages."""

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

FINISHED = {
    "session_id": "abc123",
    "completed": True,
    "result": {
        "winner": {"tmdb_id": 1, "title": "Movie 1"},
        "rounds_completed": 20,
        "movies_considered": 21,
        "eliminated_ids": [],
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


@pytest.fixture(name="votes")
def fixture_votes(monkeypatch):
    """Pretend the backend accepts votes. Records what was sent."""
    sent = []
    monkeypatch.setattr(
        api_client,
        "vote_single",
        lambda session_id, movie_id, round_number: sent.append(
            (session_id, movie_id, round_number)
        ),
    )
    return sent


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


def test_vote_is_sent_and_page_reloads(client, votes):
    """a pick is sent to the backend, then the player goes back to play"""
    response = client.post("/single/play/abc123", data={"movie_id": "1", "round": "3"})
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/single/play/abc123")
    assert votes == [("abc123", 1, 3)]


def test_double_click_is_ignored(client, monkeypatch):
    """a round that was already counted just reloads the page"""
    refuse_with(monkeypatch, "vote_single", api_client.SessionConflict("done"))
    response = client.post("/single/play/abc123", data={"movie_id": "1", "round": "1"})
    assert response.status_code == 302


def test_vote_on_unknown_game(client, monkeypatch):
    """voting on a game that doesn't exist is a 404"""
    refuse_with(monkeypatch, "vote_single", api_client.SessionNotFound("no"))
    response = client.post("/single/play/nope", data={"movie_id": "1", "round": "1"})
    assert response.status_code == 404


@pytest.mark.usefixtures("game_ok")
def test_vote_refusal_shows_message(client, monkeypatch):
    """if the backend refuses a pick, its message shows on the page"""
    refuse_with(
        monkeypatch,
        "vote_single",
        api_client.SessionError("bad", status_code=400, message="Pick a listed movie"),
    )
    response = client.post("/single/play/abc123", data={"movie_id": "9", "round": "1"})
    assert response.status_code == 200
    assert b"Pick a listed movie" in response.data


@pytest.mark.usefixtures("game_ok")
def test_vote_when_backend_is_down(client, monkeypatch):
    """a backend outage while voting shows a generic error"""
    refuse_with(monkeypatch, "vote_single", api_client.BackendError("down"))
    response = client.post("/single/play/abc123", data={"movie_id": "1", "round": "1"})
    assert response.status_code == 200
    assert b"Something went wrong" in response.data


def test_finished_game_goes_to_result(client, monkeypatch):
    """opening the play page of a finished game shows its result instead"""
    monkeypatch.setattr(api_client, "get_single_session", lambda session_id: FINISHED)
    response = client.get("/single/play/abc123")
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/single/result/abc123")


@pytest.mark.usefixtures("game_ok")
def test_unfinished_game_result_goes_to_play(client):
    """the result page of a game still in progress sends you back to play"""
    response = client.get("/single/result/abc123")
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/single/play/abc123")


def test_result_page_shows_winner(client, monkeypatch):
    """a finished game shows the winning movie and how it got there"""
    monkeypatch.setattr(api_client, "get_single_session", lambda session_id: FINISHED)
    response = client.get("/single/result/abc123")
    assert response.status_code == 200
    assert b"Movie 1" in response.data
    assert b"20 rounds" in response.data
    assert b"21 movies" in response.data
    assert b'href="/single/start"' in response.data


@pytest.mark.usefixtures("game_ok")
def test_play_form_posts_pick_and_round(client):
    """the vote form sends the field names the route reads"""
    response = client.get("/single/play/abc123")
    assert b'name="movie_id"' in response.data
    assert b'name="round"' in response.data
