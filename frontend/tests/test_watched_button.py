"""Results pages let signed-in users mark the winner as watched."""

import pytest

from app import api_client, auth_state

FINISHED = {
    "session_id": "abc123",
    "completed": True,
    "result": {
        "winner": {"tmdb_id": 348, "title": "Alien"},
        "rounds_completed": 20,
        "movies_considered": 21,
        "eliminated_ids": [],
    },
}


@pytest.fixture(autouse=True)
def fixture_finished_game(monkeypatch):
    """Serve a finished singleplayer game."""
    monkeypatch.setattr(api_client, "get_single_session", lambda session_id: FINISHED)


def sign_in(client):
    """Mark the test client as signed in."""
    with client.session_transaction() as session:
        session[auth_state.TOKEN_KEY] = "tok"
        session[auth_state.USERNAME_KEY] = "movie_fan"


def test_signed_in_result_has_watched_button(client):
    """The button posts the winner to the profile and comes back here."""
    sign_in(client)

    html = client.get("/single/result/abc123").get_data(as_text=True)

    assert 'action="/profile/watched/348"' in html
    assert 'name="next" value="/single/result/abc123"' in html
    assert "Mark as watched" in html


def test_guest_result_links_to_login(client):
    """Guests are offered a login link that returns to the result."""
    html = client.get("/single/result/abc123").get_data(as_text=True)

    assert "Mark as watched" not in html
    assert 'href="/login?next=/single/result/abc123"' in html


def test_marking_watched_returns_with_confirmation(client, monkeypatch):
    """After marking, the result page shows a confirmation message."""
    monkeypatch.setattr(
        api_client,
        "add_watched",
        lambda tmdb_id: {"watched": {"tmdb_id": tmdb_id, "title": "Alien"}},
    )
    sign_in(client)

    response = client.post(
        "/profile/watched/348",
        data={"next": "/single/result/abc123"},
        follow_redirects=True,
    )

    assert response.request.path == "/single/result/abc123"
    assert "Added Alien to your watched list." in response.get_data(as_text=True)
