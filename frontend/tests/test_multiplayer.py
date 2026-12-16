"""Tests for the multiplayer pages: start, lobby, join, play, waiting, pick, result."""

import pytest

from app import api_client

GENRES = [{"id": 28, "name": "Action"}, {"id": 35, "name": "Comedy"}]
PADDINGTON = {
    "tmdb_id": 346648,
    "title": "Paddington 2",
    "poster_url": "https://image.tmdb.org/t/p/w500/paddington.jpg",
    "release_year": 2017,
    "rating": 7.6,
    "overview": "Paddington takes on odd jobs to buy a present.",
}
SHREK = {"tmdb_id": 808, "title": "Shrek", "poster_url": None, "rating": None}
NEW_ROOM = {"room_name": "Movie night", "host_name": "Alex", "genres": ["35"]}


class FakeRooms:
    """Stands in for the backend's /rooms routes during tests."""

    def __init__(self):
        self.rooms = {}
        self.count = 0
        self.shortlist = {
            "candidates": [
                {"movie": PADDINGTON, "vote_count": 2, "selected_by": ["Alex", "Sam"]},
                {"movie": SHREK, "vote_count": 1, "selected_by": ["Priya"]},
            ],
            "total_participants": 3,
        }
        self.final = None
        self.rounds = {}  # rounds played, by player key

    def _new_id(self):
        self.count += 1
        return f"p{self.count}"

    def create_room(self, room_name, genre_ids, host_name):
        """Same as api_client.create_room."""
        host_id = self._new_id()
        room = {
            "join_code": "K7Q2MX",
            "room_name": room_name,
            "genre_ids": genre_ids,
            "status": "lobby",
            "host_id": host_id,
            "participants": [{"id": host_id, "name": host_name, "is_host": True}],
        }
        self.rooms[room["join_code"]] = room
        return room, host_id, f"key-{host_id}"

    def get_room(self, join_code):
        """Same as api_client.get_room."""
        try:
            return self.rooms[join_code.upper()]
        except KeyError:
            raise api_client.RoomNotFound("missing", status_code=404) from None

    def join_room(self, join_code, name):
        """Same as api_client.join_room."""
        room = self.get_room(join_code)
        if room["status"] != "lobby":
            raise api_client.RoomClosed("started", status_code=409)
        player_id = self._new_id()
        room["participants"].append({"id": player_id, "name": name, "is_host": False})
        return room, player_id, f"key-{player_id}"

    def start_room(self, join_code, player_key):
        """Same as api_client.start_room."""
        room = self.get_room(join_code)
        if room["status"] != "lobby":
            raise api_client.RoomClosed("started", status_code=409)
        if player_key != f"key-{room['host_id']}":
            raise api_client.RoomError("bad key", status_code=403)
        room["status"] = "playing"
        return room

    def get_matchup(self, join_code, player_key):
        """Same as api_client.get_matchup; every round is Paddington vs Shrek."""
        room = self.get_room(join_code)
        if room["status"] == "lobby":
            raise api_client.RoomClosed("not started", status_code=409)
        if not player_key or not player_key.startswith("key-"):
            raise api_client.RoomError("x", status_code=403, message="No key")
        played = self.rounds.get(player_key, 0)
        return {
            "round": min(played + 1, 20),
            "rounds_completed": played,
            "total_rounds": 20,
            "completed": played >= 20,
            "movies": [] if played >= 20 else [PADDINGTON, SHREK],
        }

    def vote(self, join_code, player_key, movie_id, round_number):
        """Same as api_client.vote."""
        matchup = self.get_matchup(join_code, player_key)
        if matchup["completed"] or round_number != matchup["round"]:
            raise api_client.RoomClosed("already played", status_code=409)
        if movie_id not in (PADDINGTON["tmdb_id"], SHREK["tmdb_id"]):
            raise api_client.RoomError(
                "x", status_code=400, message="Pick one of the two movies"
            )
        self.rounds[player_key] = matchup["round"]
        room = self.get_room(join_code)
        return room, self.get_matchup(join_code, player_key)

    def get_candidates(self, join_code):
        """Same as api_client.get_candidates."""
        self.get_room(join_code)
        return self.shortlist

    def select_movie(self, join_code, player_key, movie_id):
        """Same as api_client.select_movie."""
        room = self.get_room(join_code)
        if self.final is not None:
            raise api_client.RoomClosed("picked", status_code=409)
        if player_key != f"key-{room['host_id']}":
            raise api_client.RoomError("x", status_code=403, message="Only the host")
        for candidate in self.shortlist["candidates"]:
            if candidate["movie"]["tmdb_id"] == movie_id:
                room["status"] = "done"
                self.final = {
                    "winner": candidate["movie"],
                    "vote_count": candidate["vote_count"],
                    "selected_by": candidate["selected_by"],
                    "total_participants": self.shortlist["total_participants"],
                }
                return self.final
        raise api_client.RoomError("x", status_code=400, message="Not on the shortlist")

    def get_final_result(self, join_code):
        """Same as api_client.get_final_result."""
        self.get_room(join_code)
        return self.final


ROOM_CALLS = (
    "create_room",
    "get_room",
    "join_room",
    "start_room",
    "get_matchup",
    "vote",
    "get_candidates",
    "select_movie",
    "get_final_result",
)


@pytest.fixture(name="rooms", autouse=True)
def fixture_rooms(monkeypatch):
    """Serve genres and rooms without a backend."""
    fake = FakeRooms()
    monkeypatch.setattr(api_client, "get_genres", lambda: GENRES)
    for name in ROOM_CALLS:
        monkeypatch.setattr(api_client, name, getattr(fake, name))
    return fake


@pytest.fixture(name="room_code")
def fixture_room_code(client):
    """Create a room as the host (``client``) and return its join code."""
    response = client.post("/multi/start", data=NEW_ROOM)
    assert response.status_code == 302
    return response.headers["Location"].rsplit("/", 1)[-1]


@pytest.fixture(name="guest")
def fixture_guest(app):
    """A second browser that hasn't joined any room."""
    return app.test_client()


def _raise(error):
    """Return a function that raises ``error`` whatever it's called with."""

    def raiser(*args, **kwargs):
        raise error

    return raiser


# --- Start page --------------------------------------------------------------


def test_start_page_lists_genres(client):
    """Every genre from the backend shows up as a checkbox."""
    response = client.get("/multi/start")
    assert response.status_code == 200
    assert b"Party room name" in response.data
    assert b"Your name" in response.data
    assert b'value="28"' in response.data
    assert b"Comedy" in response.data


def test_start_page_when_backend_is_down(client, monkeypatch):
    """The page still loads and explains the problem."""
    monkeypatch.setattr(
        api_client, "get_genres", _raise(api_client.BackendError("down"))
    )
    response = client.get("/multi/start")
    assert response.status_code == 200
    assert b"load genres" in response.data


def test_room_name_is_required(client):
    """Submitting without a room name shows an error."""
    response = client.post("/multi/start", data={**NEW_ROOM, "room_name": " "})
    assert b"Give your party room a name." in response.data


def test_host_name_is_required(client):
    """Submitting without the host's name shows an error."""
    response = client.post("/multi/start", data={**NEW_ROOM, "host_name": ""})
    assert b"Enter your name" in response.data


def test_genre_is_required_and_typing_is_kept(client):
    """Submitting without a genre shows an error and keeps what was typed."""
    response = client.post(
        "/multi/start", data={"room_name": "Movie night", "host_name": "Alex"}
    )
    assert b"Pick at least one genre." in response.data
    assert b'value="Movie night"' in response.data
    assert b'value="Alex"' in response.data


def test_creating_a_room_goes_to_lobby(client, room_code):
    """A valid form makes a room and this browser becomes its host."""
    assert room_code == "K7Q2MX"
    with client.session_transaction() as sess:
        assert sess["players"] == {"K7Q2MX": "p1"}
        assert sess["player_keys"] == {"K7Q2MX": "key-p1"}


def test_create_shows_backend_reason(client, monkeypatch):
    """If the backend refuses (e.g. too few movies), its reason is shown."""
    refusal = api_client.RoomError("x", status_code=400, message="Not enough movies")
    monkeypatch.setattr(api_client, "create_room", _raise(refusal))
    response = client.post("/multi/start", data=NEW_ROOM)
    assert b"Not enough movies" in response.data


def test_create_when_backend_is_down(client, monkeypatch):
    """If the backend can't be reached, a general message is shown."""
    monkeypatch.setattr(
        api_client, "create_room", _raise(api_client.BackendError("down"))
    )
    response = client.post("/multi/start", data=NEW_ROOM)
    assert b"Something went wrong" in response.data
    assert b'value="Movie night"' in response.data


def test_page_has_shared_nav(client):
    """The page uses base.html's nav with Home and Profile links."""
    response = client.get("/multi/start")
    assert b'<a href="/">' in response.data
    assert b'href="/profile"' in response.data
    assert b"css/style.css" in response.data


# --- Lobby -------------------------------------------------------------------


def test_host_lobby_shows_link_players_and_start(client, room_code):
    """The host sees the room name, share link, players and Start button."""
    response = client.get(f"/multi/{room_code}")
    assert response.status_code == 200
    assert b"<h1>Movie night</h1>" in response.data
    assert f"/multi/{room_code}/join".encode() in response.data
    assert b"Copy link" in response.data
    assert b"Alex (host)" in response.data
    assert b"Start game" in response.data
    assert b'/status"' in response.data
    assert b'http-equiv="refresh"' not in response.data


def test_lobby_unknown_code_is_404(client):
    """A made-up code shows the not-found page."""
    response = client.get("/multi/NOPE99")
    assert response.status_code == 404
    assert b"No room has that code" in response.data


def test_lobby_sends_strangers_to_join(guest, room_code):
    """People who haven't joined are sent to the join page."""
    response = guest.get(f"/multi/{room_code}")
    assert response.headers["Location"].endswith(f"/multi/{room_code}/join")


def test_guest_lobby_waits_for_host(guest, room_code):
    """After joining, guests see the players but no Start button."""
    guest.post(f"/multi/{room_code}/join", data={"name": "Sam"})
    response = guest.get(f"/multi/{room_code}")
    assert b"Sam" in response.data
    assert b"Start game" not in response.data
    assert b"Waiting for the host" in response.data


# --- Join page ---------------------------------------------------------------


def test_join_page_shows_room(guest, room_code):
    """The join page names the room and asks for a name."""
    response = guest.get(f"/multi/{room_code}/join")
    assert response.status_code == 200
    assert b"Join Movie night" in response.data
    assert b"1 already here" in response.data


def test_join_code_is_not_case_sensitive(guest, room_code):
    """A lowercase code in the link still finds the room."""
    assert guest.get(f"/multi/{room_code.lower()}/join").status_code == 200


def test_join_unknown_code_is_404(guest):
    """A made-up code shows the not-found page."""
    assert guest.get("/multi/NOPE99/join").status_code == 404


def test_join_requires_name(guest, room_code):
    """Joining without a name shows an error."""
    response = guest.post(f"/multi/{room_code}/join", data={"name": "  "})
    assert b"Enter your name" in response.data


def test_joining_goes_to_lobby(guest, room_code, rooms):
    """Joining adds the player and opens the lobby."""
    response = guest.post(f"/multi/{room_code}/join", data={"name": "Sam"})
    assert response.headers["Location"].endswith(f"/multi/{room_code}")
    names = [p["name"] for p in rooms.rooms[room_code]["participants"]]
    assert names == ["Alex", "Sam"]
    with guest.session_transaction() as sess:
        assert sess["players"] == {room_code: "p2"}
        assert sess["player_keys"] == {room_code: "key-p2"}


def test_host_opening_join_link_goes_to_lobby(client, room_code):
    """Someone already in the room skips the join form."""
    response = client.get(f"/multi/{room_code}/join")
    assert response.headers["Location"].endswith(f"/multi/{room_code}")


def test_join_after_game_started(client, guest, room_code):
    """Once the game starts, the join page says so and has no form."""
    client.post(f"/multi/{room_code}/start")
    response = guest.get(f"/multi/{room_code}/join")
    assert b"already started" in response.data
    assert b"Join room</button>" not in response.data


def test_join_loses_race_with_start(guest, room_code, monkeypatch):
    """If the game starts while someone is joining, they get a message."""
    monkeypatch.setattr(
        api_client, "join_room", _raise(api_client.RoomClosed("x", status_code=409))
    )
    response = guest.post(f"/multi/{room_code}/join", data={"name": "Sam"})
    assert b"already started" in response.data


def test_join_shows_backend_reason(guest, room_code, monkeypatch):
    """Other refusals show the backend's reason."""
    refusal = api_client.RoomError("x", status_code=400, message="Name too long")
    monkeypatch.setattr(api_client, "join_room", _raise(refusal))
    response = guest.post(f"/multi/{room_code}/join", data={"name": "Sam"})
    assert b"Name too long" in response.data


def test_join_when_backend_is_down(guest, room_code, monkeypatch):
    """If the backend can't be reached, a general message is shown."""
    monkeypatch.setattr(
        api_client, "join_room", _raise(api_client.BackendError("down"))
    )
    response = guest.post(f"/multi/{room_code}/join", data={"name": "Sam"})
    assert b"Something went wrong" in response.data
    assert b'value="Sam"' in response.data


# --- Start game --------------------------------------------------------------


def test_host_starts_game(client, room_code):
    """The host's Start button starts the game and takes them to round 1."""
    response = client.post(f"/multi/{room_code}/start")
    assert response.headers["Location"].endswith(f"/multi/{room_code}/play")


def test_lobby_sends_everyone_in_once_started(client, guest, room_code):
    """Once the host starts, the lobby (which keeps refreshing) sends guests in."""
    guest.post(f"/multi/{room_code}/join", data={"name": "Sam"})
    client.post(f"/multi/{room_code}/start")
    response = guest.get(f"/multi/{room_code}")
    assert response.headers["Location"].endswith(f"/multi/{room_code}/play")


def test_double_click_start_is_harmless(client, room_code):
    """Pressing Start twice just shows the started lobby."""
    client.post(f"/multi/{room_code}/start")
    response = client.post(f"/multi/{room_code}/start")
    assert response.status_code == 302


def test_guest_cannot_start_game(guest, room_code):
    """Only the host can start the game."""
    guest.post(f"/multi/{room_code}/join", data={"name": "Sam"})
    assert guest.post(f"/multi/{room_code}/start").status_code == 403


def test_start_without_saved_key_is_refused(client, room_code, rooms):
    """If this browser lost its player key, the backend refuses to start."""
    with client.session_transaction() as sess:
        sess["player_keys"] = {}
    assert client.post(f"/multi/{room_code}/start").status_code == 403
    assert rooms.rooms[room_code]["status"] == "lobby"


def test_start_unknown_code_is_404(client):
    """Starting a made-up room shows the not-found page."""
    assert client.post("/multi/NOPE99/start").status_code == 404


# --- Waiting page ------------------------------------------------------------


@pytest.fixture(name="playing_room")
def fixture_playing_room(client, guest, room_code, rooms):
    """A started room: host Alex finished, guest Sam on round 12 of 20."""
    guest.post(f"/multi/{room_code}/join", data={"name": "Sam"})
    client.post(f"/multi/{room_code}/start")
    room = rooms.rooms[room_code]
    room["total_rounds"] = 20
    alex, sam = room["participants"]
    alex.update(finished=True, rounds_completed=20)
    sam.update(finished=False, rounds_completed=12)
    return room


def test_waiting_shows_everyones_progress(client, playing_room):
    """A finished player sees who's done and how far others have got."""
    response = client.get(f"/multi/{playing_room['join_code']}/waiting")
    assert response.status_code == 200
    assert b"You're done!" in response.data
    assert b"Waiting on 1 more person to finish." in response.data
    assert b"Alex (you) \xc2\xb7 host" in response.data
    assert b"Done \xe2\x9c\x93" in response.data
    assert b'<progress value="12" max="20"' in response.data
    assert b'<span class="player-rounds">12</span> of 20 rounds' in response.data
    assert b'/status"' in response.data
    assert b'http-equiv="refresh"' not in response.data


def test_waiting_for_someone_still_playing(guest, playing_room):
    """A player who hasn't finished sees that they're still picking."""
    response = guest.get(f"/multi/{playing_room['join_code']}/waiting")
    assert b"Still picking" in response.data
    assert b"Sam (you)" in response.data


def test_waiting_counts_people(client, playing_room):
    """The count says "people" when more than one is still playing."""
    playing_room["participants"][0]["finished"] = False
    response = client.get(f"/multi/{playing_room['join_code']}/waiting")
    assert b"Waiting on 2 more people to finish." in response.data


@pytest.mark.parametrize("status, page", [("selecting", "/pick"), ("done", "/result")])
def test_waiting_moves_on_when_everyone_is_done(client, playing_room, status, page):
    """Once everyone finishes, the waiting page sends people onward."""
    playing_room["status"] = status
    response = client.get(f"/multi/{playing_room['join_code']}/waiting")
    assert response.headers["Location"].endswith(
        f"/multi/{playing_room['join_code']}{page}"
    )


def test_waiting_without_progress_fields(client, guest, room_code):
    """Before the backend sends progress, everyone shows 0 rounds."""
    guest.post(f"/multi/{room_code}/join", data={"name": "Sam"})
    client.post(f"/multi/{room_code}/start")
    response = client.get(f"/multi/{room_code}/waiting")
    assert b'<span class="player-rounds">0</span> of 20 rounds' in response.data
    assert b"Waiting on 2 more people" in response.data


def test_waiting_progress_never_goes_past_total(client, playing_room):
    """A bad round count from the backend can't overflow the bar."""
    playing_room["participants"][1]["rounds_completed"] = 99
    response = client.get(f"/multi/{playing_room['join_code']}/waiting")
    assert b'<span class="player-rounds">20</span> of 20 rounds' in response.data


def test_waiting_before_start_goes_to_lobby(client, room_code):
    """If the game hasn't started, the waiting page sends you to the lobby."""
    response = client.get(f"/multi/{room_code}/waiting")
    assert response.headers["Location"].endswith(f"/multi/{room_code}")


def test_waiting_sends_strangers_to_join(guest, room_code):
    """People who aren't in the room are sent to the join page."""
    response = guest.get(f"/multi/{room_code}/waiting")
    assert response.headers["Location"].endswith(f"/multi/{room_code}/join")


def test_waiting_unknown_code_is_404(client):
    """A made-up code shows the not-found page."""
    assert client.get("/multi/NOPE99/waiting").status_code == 404


# --- Host's pick page --------------------------------------------------------


@pytest.fixture(name="selecting_room")
def fixture_selecting_room(playing_room):
    """Everyone has finished; the host is choosing."""
    playing_room["status"] = "selecting"
    return playing_room


def test_host_sees_shortlist_with_pick_buttons(client, selecting_room):
    """The host sees each winner, who picked it, and a button to choose it."""
    response = client.get(f"/multi/{selecting_room['join_code']}/pick")
    assert response.status_code == 200
    page = response.data
    assert b"Pick tonight's movie" in page
    assert b"Paddington 2" in page
    assert b"(2017)" in page
    assert b"\xe2\x98\x85 7.6" in page
    assert b"paddington.jpg" in page
    assert b"2 votes: Alex, Sam" in page
    assert b"1 vote: Priya" in page
    assert b"Pick Shrek" in page
    assert b'value="346648"' in page
    assert b'/status"' not in page


def test_movie_without_poster_or_rating(client, selecting_room):
    """A movie with no poster gets a placeholder and no rating line."""
    page = client.get(f"/multi/{selecting_room['join_code']}/pick").data
    assert b"movie-poster-missing" in page
    assert page.count(b"movie-rating") == 1


def test_guest_waits_for_host_to_pick(guest, selecting_room):
    """Guests see the shortlist and who's choosing, but no buttons."""
    response = guest.get(f"/multi/{selecting_room['join_code']}/pick")
    assert b"Alex is choosing the movie" in response.data
    assert b"Paddington 2" in response.data
    assert b"Pick Shrek" not in response.data
    assert b'/status"' in response.data
    assert b'http-equiv="refresh"' not in response.data


def test_host_picks_and_goes_to_result(client, selecting_room, rooms):
    """Picking a movie finishes the room and shows the result."""
    code = selecting_room["join_code"]
    response = client.post(f"/multi/{code}/pick", data={"movie_id": "808"})
    assert response.headers["Location"].endswith(f"/multi/{code}/result")
    assert rooms.final["winner"]["title"] == "Shrek"


def test_host_double_click_still_shows_result(client, selecting_room):
    """If the movie was already picked, the host just sees the result."""
    code = selecting_room["join_code"]
    client.post(f"/multi/{code}/pick", data={"movie_id": "808"})
    selecting_room["status"] = "selecting"
    response = client.post(f"/multi/{code}/pick", data={"movie_id": "346648"})
    assert response.headers["Location"].endswith(f"/multi/{code}/result")


def test_pick_not_on_shortlist_shows_reason(client, selecting_room):
    """If the backend refuses the pick, its reason is shown."""
    response = client.post(
        f"/multi/{selecting_room['join_code']}/pick", data={"movie_id": "1"}
    )
    assert response.status_code == 200
    assert b"Not on the shortlist" in response.data


def test_pick_without_saved_key(client, selecting_room):
    """If this browser lost its key, the backend refuses and says why."""
    with client.session_transaction() as sess:
        sess["player_keys"] = {}
    response = client.post(
        f"/multi/{selecting_room['join_code']}/pick", data={"movie_id": "808"}
    )
    assert b"Only the host" in response.data


def test_pick_refusal_without_message(client, selecting_room, monkeypatch):
    """A refusal with no reason shows the general message."""
    monkeypatch.setattr(
        api_client,
        "select_movie",
        _raise(api_client.RoomError("x", status_code=400)),
    )
    response = client.post(
        f"/multi/{selecting_room['join_code']}/pick", data={"movie_id": "808"}
    )
    assert b"Something went wrong" in response.data


def test_guest_cannot_pick(guest, selecting_room):
    """Only the host can choose the movie."""
    response = guest.post(
        f"/multi/{selecting_room['join_code']}/pick", data={"movie_id": "808"}
    )
    assert response.status_code == 403


@pytest.mark.parametrize(
    "status, page", [("lobby", ""), ("playing", "/play"), ("done", "/result")]
)
def test_pick_page_follows_the_room(client, playing_room, status, page):
    """Opening the pick page at the wrong time sends you to the right page."""
    playing_room["status"] = status
    response = client.get(f"/multi/{playing_room['join_code']}/pick")
    assert response.headers["Location"].endswith(
        f"/multi/{playing_room['join_code']}{page}"
    )


def test_pick_sends_strangers_to_join(app, selecting_room):
    """People who aren't in the room are sent to the join page."""
    stranger = app.test_client()
    response = stranger.get(f"/multi/{selecting_room['join_code']}/pick")
    assert response.headers["Location"].endswith("/join")


def test_host_name_fallback(guest, selecting_room):
    """If no one is marked as host, the page still has a name to show."""
    for player in selecting_room["participants"]:
        player["is_host"] = False
    response = guest.get(f"/multi/{selecting_room['join_code']}/pick")
    assert b"The host is choosing the movie" in response.data


def test_pick_unknown_code_is_404(client):
    """A made-up code shows the not-found page."""
    assert client.get("/multi/NOPE99/pick").status_code == 404


# --- Result page -------------------------------------------------------------


def test_result_shows_the_final_movie(client, selecting_room):
    """Everyone sees the movie, who picked it and a Play again link."""
    code = selecting_room["join_code"]
    client.post(f"/multi/{code}/pick", data={"movie_id": "346648"})
    page = client.get(f"/multi/{code}/result").data
    assert b"Tonight you're watching" in page
    assert b"Paddington 2" in page
    assert b"Picked by Alex." in page
    assert b"2 of 3 people ended up with it: Alex, Sam." in page
    assert b"/multi/start" in page


def test_result_has_watched_button_for_signed_in_users(client, selecting_room):
    """Signed-in players can mark the group's movie as watched."""
    code = selecting_room["join_code"]
    client.post(f"/multi/{code}/pick", data={"movie_id": "346648"})
    with client.session_transaction() as session:
        session["token"], session["username"] = "tok", "alex"
    page = client.get(f"/multi/{code}/result").data
    assert b'action="/profile/watched/346648"' in page


def test_result_works_for_anyone_with_the_link(app, selecting_room, client):
    """Even someone who didn't play can see the final movie."""
    code = selecting_room["join_code"]
    client.post(f"/multi/{code}/pick", data={"movie_id": "808"})
    page = app.test_client().get(f"/multi/{code}/result").data
    assert b"Shrek" in page
    assert b"1 of 3 people" in page


def test_result_before_pick_goes_to_pick(client, selecting_room):
    """Until the host picks, the result page sends you to the pick page."""
    response = client.get(f"/multi/{selecting_room['join_code']}/result")
    assert response.headers["Location"].endswith("/pick")


def test_result_unknown_code_is_404(client):
    """A made-up code shows the not-found page."""
    assert client.get("/multi/NOPE99/result").status_code == 404


# --- This-or-that -------------------------------------------------------------


@pytest.fixture(name="started_code")
def fixture_started_code(client, guest, room_code):
    """A started room with host Alex (``client``) and Sam (``guest``)."""
    guest.post(f"/multi/{room_code}/join", data={"name": "Sam"})
    client.post(f"/multi/{room_code}/start")
    return room_code


def _pick(player, code, movie_id, round_number):
    """Send one pick the way the page's form does."""
    return player.post(
        f"/multi/{code}/play",
        data={"movie_id": str(movie_id), "round": str(round_number)},
    )


def test_play_shows_two_movies_and_the_round(client, started_code):
    """Round 1 shows both movies, the round counter and pick buttons."""
    response = client.get(f"/multi/{started_code}/play")
    assert response.status_code == 200
    page = response.data
    assert b"<h1>Movie night</h1>" in page
    assert b"Round 1 of 20" in page
    assert b'<progress value="0" max="20"' in page
    assert b"Paddington 2" in page and b"Shrek" in page
    assert b"Pick Paddington 2" in page and b"Pick Shrek" in page
    assert page.count(b'name="round" value="1"') == 2
    assert b'value="346648"' in page and b'value="808"' in page
    assert b'action="/multi/K7Q2MX/play"' in page


def test_picking_moves_to_next_round(client, started_code, rooms):
    """A pick is sent to the backend, then the next round shows."""
    response = _pick(client, started_code, 808, 1)
    assert response.headers["Location"].endswith(f"/multi/{started_code}/play")
    assert rooms.rounds == {"key-p1": 1}
    assert b"Round 2 of 20" in client.get(f"/multi/{started_code}/play").data


def test_each_player_has_their_own_rounds(client, guest, started_code):
    """One player's picks don't move anyone else forward."""
    _pick(client, started_code, 808, 1)
    assert b"Round 1 of 20" in guest.get(f"/multi/{started_code}/play").data


def test_double_click_counts_once(client, started_code, rooms):
    """A second pick for the same round is ignored; you see your real round."""
    _pick(client, started_code, 808, 1)
    response = _pick(client, started_code, 346648, 1)
    assert response.headers["Location"].endswith(f"/multi/{started_code}/play")
    assert rooms.rounds == {"key-p1": 1}


def test_last_pick_goes_to_waiting(client, started_code, rooms):
    """After round 20 the player goes to the waiting page."""
    rooms.rounds["key-p1"] = 19
    response = _pick(client, started_code, 808, 20)
    assert response.headers["Location"].endswith(f"/multi/{started_code}/waiting")


def test_finished_player_opening_play_goes_to_waiting(client, started_code, rooms):
    """Someone who's done can't play more rounds."""
    rooms.rounds["key-p1"] = 20
    response = client.get(f"/multi/{started_code}/play")
    assert response.headers["Location"].endswith(f"/multi/{started_code}/waiting")


def test_pick_refused_shows_reason(client, started_code):
    """A pick the backend refuses shows its reason and the same round."""
    response = _pick(client, started_code, 1, 1)
    assert response.status_code == 200
    assert b"Pick one of the two movies" in response.data
    assert b"Round 1 of 20" in response.data


def test_pick_refused_without_reason(client, started_code, monkeypatch):
    """A refusal with no reason shows the general message."""
    monkeypatch.setattr(
        api_client, "vote", _raise(api_client.RoomError("x", status_code=400))
    )
    response = _pick(client, started_code, 808, 1)
    assert b"Something went wrong" in response.data


def test_play_without_saved_key(client, started_code):
    """If this browser lost its player key, it can't play."""
    with client.session_transaction() as sess:
        sess["player_keys"] = {}
    assert client.get(f"/multi/{started_code}/play").status_code == 403


@pytest.mark.parametrize(
    "status, page",
    [("lobby", ""), ("selecting", "/pick"), ("done", "/result")],
)
def test_play_follows_the_room(client, room_code, rooms, status, page):
    """Opening the play page at the wrong time sends you to the right page."""
    rooms.rooms[room_code]["status"] = status
    response = client.get(f"/multi/{room_code}/play")
    assert response.headers["Location"].endswith(f"/multi/{room_code}{page}")


def test_play_sends_strangers_to_join(app, started_code):
    """People who aren't in the room are sent to the join page."""
    response = app.test_client().get(f"/multi/{started_code}/play")
    assert response.headers["Location"].endswith(f"/multi/{started_code}/join")


def test_play_unknown_code_is_404(client):
    """A made-up code shows the not-found page."""
    assert client.get("/multi/NOPE99/play").status_code == 404


def test_waiting_links_back_to_unfinished_rounds(client, playing_room):
    """A player who opens the waiting page early can get back to their rounds."""
    playing_room["participants"][0]["finished"] = False
    response = client.get(f"/multi/{playing_room['join_code']}/waiting")
    assert b"Back to your rounds" in response.data
    assert f"/multi/{playing_room['join_code']}/play".encode() in response.data


def test_full_game_through_the_pages(client, guest, started_code, rooms):
    """Both players click through all 20 rounds and end up waiting."""
    for player, key in ((client, "key-p1"), (guest, "key-p2")):
        for round_number in range(1, 21):
            response = _pick(player, started_code, 346648, round_number)
        assert response.headers["Location"].endswith("/waiting")
        assert rooms.rounds[key] == 20
