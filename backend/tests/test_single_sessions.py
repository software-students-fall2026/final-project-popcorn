"""Tests for the singleplayer /sessions routes."""

import pytest

from app.matchup import results
from app.matchup.algorithm import TOTAL_ROUNDS
from app.sessions import gameplay, single


def fake_movie(tmdb_id):
    """made-up movie to stand in for TMDB's answer"""
    return {"tmdb_id": tmdb_id, "title": f"Movie {tmdb_id}", "poster_url": None}


@pytest.fixture(autouse=True)
def no_tmdb(monkeypatch):
    """replace every TMDB-backed lookup with an in-memory fake"""
    monkeypatch.setattr(
        single,
        "get_movie_pool",
        lambda genre_ids, count, exclude_ids=(): [
            {"tmdb_id": n} for n in range(1, count + 1)
        ],
    )
    monkeypatch.setattr(
        gameplay, "get_movies", lambda ids: [fake_movie(i) for i in ids]
    )
    monkeypatch.setattr(results, "get_movie", fake_movie)


def start_game(client):
    """Start a game and return the response body."""
    return client.post("/sessions", json={"genre_ids": [35]}).get_json()


def play_to_end(client, game):
    """pick the first movie every round; return the last response body"""
    body = game
    for _ in range(TOTAL_ROUNDS):
        matchup = body["matchup"]
        body = client.post(
            f"/sessions/{game['session_id']}/vote",
            json={
                "movie_id": matchup["movies"][0]["tmdb_id"],
                "round": matchup["round"],
            },
        ).get_json()
    return body


def test_create_session(client):
    """starting a game returns the first matchup"""
    response = client.post("/sessions", json={"genre_ids": [35]})
    assert response.status_code == 201
    body = response.get_json()
    assert body["mode"] == "single"
    assert body["completed"] is False
    assert len(body["matchup"]["movies"]) == 2


def test_get_session_returns_same_matchup(client):
    """fetching a session again (a page refresh) shows the same game"""
    created = client.post("/sessions", json={"genre_ids": [35]}).get_json()
    response = client.get(f"/sessions/{created['session_id']}")
    assert response.status_code == 200
    assert response.get_json() == created


def test_get_unknown_session(client):
    """an id that doesn't exist gives a 404 with an error message"""
    response = client.get("/sessions/does-not-exist")
    assert response.status_code == 404
    assert "error" in response.get_json()


def test_vote_moves_to_next_round(client):
    """picking a movie records the vote and shows the next matchup"""
    game = start_game(client)
    matchup = game["matchup"]

    response = client.post(
        f"/sessions/{game['session_id']}/vote",
        json={"movie_id": 1, "round": matchup["round"]},
    )

    assert response.status_code == 200
    body = response.get_json()
    assert body["matchup"]["rounds_completed"] == 1
    assert body["matchup"]["round"] == 2
    # Winner stays: movie 1 is kept, and movie 3 is the new challenger
    ids = [movie["tmdb_id"] for movie in body["matchup"]["movies"]]
    assert ids == [1, 3]


def test_finishing_game_returns_result(client):
    """the last vote ends the game and returns the winner, not a matchup"""
    body = play_to_end(client, start_game(client))

    assert body["completed"] is True
    assert "matchup" not in body
    assert body["result"]["winner"]["tmdb_id"] == 1
    assert body["result"]["rounds_completed"] == TOTAL_ROUNDS
    assert body["result"]["movies_considered"] == TOTAL_ROUNDS + 1


def test_finished_game_survives_refresh(client):
    """fetching a finished session again still shows the result"""
    game = start_game(client)
    final = play_to_end(client, game)

    response = client.get(f"/sessions/{game['session_id']}")
    assert response.status_code == 200
    assert response.get_json() == final


def test_create_requires_genres(client):
    """starting a game with no genres is a 400"""
    response = client.post("/sessions", json={})
    assert response.status_code == 400
    assert response.get_json()["error"] == "Pick at least one genre"


def test_create_rejects_non_numeric_genres(client):
    """genre ids must be numbers"""
    response = client.post("/sessions", json={"genre_ids": ["abc"]})
    assert response.status_code == 400
    assert response.get_json()["error"] == "Genre ids must be numbers"


def test_create_with_too_few_movies(client, monkeypatch):
    """a pool with only one movie can't make a game"""
    monkeypatch.setattr(
        single,
        "get_movie_pool",
        lambda genre_ids, count, exclude_ids=(): [{"tmdb_id": 1}],
    )
    response = client.post("/sessions", json={"genre_ids": [35]})
    assert response.status_code == 400
    assert "Not enough movies" in response.get_json()["error"]


def test_signed_in_player_marks_movies_seen(app, monkeypatch):
    """a game started by a signed-in player is saved to their history"""
    account_id = "64b7f0c2e4b0a1b2c3d4e5f6"
    seen = []
    monkeypatch.setattr(single, "mark_seen", lambda acct, ids: seen.append((acct, ids)))
    with app.app_context():
        single.create_session([35], account_id=account_id)
    assert seen[0][0] == account_id
    assert len(seen[0][1]) == TOTAL_ROUNDS + 1


def test_vote_rejects_movie_not_in_matchup(client):
    """picking a movie that isn't on screen is a 400"""
    game = start_game(client)
    response = client.post(
        f"/sessions/{game['session_id']}/vote", json={"movie_id": 99, "round": 1}
    )
    assert response.status_code == 400


def test_vote_rejects_stale_round(client):
    """a round number that isn't the current one is a 409"""
    game = start_game(client)
    response = client.post(
        f"/sessions/{game['session_id']}/vote", json={"movie_id": 1, "round": 5}
    )
    assert response.status_code == 409


def test_vote_on_unknown_session(client):
    """voting on a session that doesn't exist is a 404"""
    response = client.post("/sessions/nope/vote", json={"movie_id": 1, "round": 1})
    assert response.status_code == 404


def test_vote_after_game_is_over(client):
    """a finished game doesn't take more votes"""
    game = start_game(client)
    play_to_end(client, game)
    response = client.post(
        f"/sessions/{game['session_id']}/vote", json={"movie_id": 1, "round": 1}
    )
    assert response.status_code == 409


def test_vote_conflict_when_round_already_saved(app, client, monkeypatch):
    """two requests racing on the same round: the second one loses"""
    game = start_game(client)
    with app.app_context():
        stale = single.get_session(game["session_id"])
    url = f"/sessions/{game['session_id']}/vote"

    client.post(url, json={"movie_id": 1, "round": 1})

    # the second request loaded the session before the first one saved
    monkeypatch.setattr(single, "get_session", lambda session_id: stale)
    response = client.post(url, json={"movie_id": 1, "round": 1})
    assert response.status_code == 409
