"""Tests for the singleplayer session calls in the API client."""

from types import SimpleNamespace

import pytest
import requests

from app import api_client

SESSION = {"session_id": "abc123", "mode": "single", "completed": False}


def fake_backend(monkeypatch, status=200, body=None):
    """replace requests.request and return the list that records each call"""
    calls = []

    def fake_request(method, url, **kwargs):
        calls.append({"method": method, "url": url, "json": kwargs.get("json")})
        return SimpleNamespace(status_code=status, content=b"{}", json=lambda: body)

    monkeypatch.setattr(requests, "request", fake_request)
    return calls


def test_create_single_session(app, monkeypatch):
    """starting a game posts the genres and returns the session"""
    calls = fake_backend(monkeypatch, 201, SESSION)
    with app.test_request_context():
        session = api_client.create_single_session([35, 27])

    assert session == SESSION
    assert calls[0]["method"] == "POST"
    assert calls[0]["url"].endswith("/sessions")
    assert calls[0]["json"] == {"genre_ids": [35, 27]}


def test_get_single_session(app, monkeypatch):
    """fetching a session asks for it by id"""
    calls = fake_backend(monkeypatch, 200, SESSION)
    with app.test_request_context():
        session = api_client.get_single_session("abc123")

    assert session == SESSION
    assert calls[0]["method"] == "GET"
    assert calls[0]["url"].endswith("/sessions/abc123")


def test_vote_single(app, monkeypatch):
    """voting sends the picked movie and the round it was picked in"""
    calls = fake_backend(monkeypatch, 200, SESSION)
    with app.test_request_context():
        session = api_client.vote_single("abc123", 550, 3)

    assert session == SESSION
    assert calls[0]["method"] == "POST"
    assert calls[0]["url"].endswith("/sessions/abc123/vote")
    assert calls[0]["json"] == {"movie_id": 550, "round": 3}


@pytest.mark.parametrize(
    "status, error_class",
    [
        (400, api_client.SessionError),
        (404, api_client.SessionNotFound),
        (409, api_client.SessionConflict),
    ],
)
def test_refusals_become_session_errors(app, monkeypatch, status, error_class):
    """each refusal from the backend raises its own error with the message"""
    fake_backend(monkeypatch, status, {"error": "Nope"})
    with app.test_request_context():
        with pytest.raises(error_class) as caught:
            api_client.get_single_session("abc123")

    assert caught.value.message == "Nope"
    assert caught.value.status_code == status


def test_other_failures_stay_backend_errors(app, monkeypatch):
    """a 502 isn't a session problem so it's not reported as one"""
    fake_backend(monkeypatch, 502, {"error": "Movie data is unavailable"})
    with app.test_request_context():
        with pytest.raises(api_client.BackendError) as caught:
            api_client.get_single_session("abc123")

    assert not isinstance(caught.value, api_client.SessionError)
    assert caught.value.status_code == 502


def test_unreachable_backend(app, monkeypatch):
    """if the backend can't be reached it's a BackendError"""

    def unreachable(*_args, **_kwargs):
        raise requests.ConnectionError("down")

    monkeypatch.setattr(requests, "request", unreachable)
    with app.test_request_context():
        with pytest.raises(api_client.BackendError) as caught:
            api_client.create_single_session([35])

    assert caught.value.status_code is None
