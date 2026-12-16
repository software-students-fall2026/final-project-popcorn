"""Tests for the multiplayer results."""

import pytest

from app.matchup import results
from tests.test_movies_repository import make_movie


@pytest.fixture(name="participants")
def fixture_participants():
    """Create fake participants who have finished their games."""

    # 3 people played but 2 of them ended up choosing the same movie
    return [
        {
            "name": "Player 1",
            "finished": True,
            "game_state": {"winner_id": 1, "completed": True},
        },
        {
            "name": "Player 2",
            "finished": True,
            "game_state": {"winner_id": 2, "completed": True},
        },
        {
            "name": "Player 3",
            "finished": True,
            "game_state": {"winner_id": 1, "completed": True},
        },
    ]


def test_multiplayer_results(participants, monkeypatch):
    """Make sure we get everyone's winning movies."""

    monkeypatch.setattr(results, "get_movie", make_movie)

    result = results.get_multiplayer_results(participants)

    assert result["total_participants"] == 3

    # there should only be 2 movies bc 2 people chose the same one
    assert len(result["candidates"]) == 2

    first = result["candidates"][0]
    second = result["candidates"][1]

    assert first["movie"] == make_movie(1)
    assert first["vote_count"] == 2
    assert first["selected_by"] == ["Player 1", "Player 3"]

    assert second["movie"] == make_movie(2)
    assert second["vote_count"] == 1
    assert second["selected_by"] == ["Player 2"]


def test_no_participants():
    """Make sure we cant get results from an empty room."""

    with pytest.raises(ValueError, match="No participants in the room"):
        results.get_multiplayer_results([])


def test_unfinished_participants(participants):
    """Make sure everyone finishes before getting the results."""

    # pretend one person is still playing
    participants[0]["finished"] = False

    with pytest.raises(ValueError, match="Not all participants have finished"):
        results.get_multiplayer_results(participants)


def test_missing_movie(participants, monkeypatch):
    """Handle a movie that cant be found."""

    monkeypatch.setattr(results, "get_movie", lambda movie_id: None)

    with pytest.raises(ValueError, match="Winning movie not found"):
        results.get_multiplayer_results(participants)


def test_host_selection(participants, monkeypatch):
    """Make sure the host can choose the final movie."""

    monkeypatch.setattr(results, "get_movie", make_movie)

    # host chooses movie 2 even though movie 1 had more votes
    # the logic wouldn't work without this
    # no way to guarantee that a move will get >1 vote
    result = results.select_multiplayer_winner(participants, 2)

    assert result["winner"] == make_movie(2)
    assert result["vote_count"] == 1
    assert result["selected_by"] == ["Player 2"]
    assert result["total_participants"] == 3


def test_invalid_host_selection(participants, monkeypatch):
    """Make sure the host cant choose a movie outside the candidates."""

    monkeypatch.setattr(results, "get_movie", make_movie)

    with pytest.raises(
        ValueError, match="Selected movie is not in the final candidates"
    ):
        results.select_multiplayer_winner(participants, 99)


def test_everyone_selects_same_movie(participants, monkeypatch):
    """Make sure only one movie appears if everyone chooses it."""

    monkeypatch.setattr(results, "get_movie", make_movie)

    for player in participants:
        player["game_state"]["winner_id"] = 1

    result = results.get_multiplayer_results(participants)

    assert len(result["candidates"]) == 1
    assert result["candidates"][0]["vote_count"] == 3
