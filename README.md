# 🍿 Popcorn

[![Frontend CI/CD](https://github.com/software-students-fall2026/final-project-popcorn/actions/workflows/frontend.yml/badge.svg?branch=main)](https://github.com/software-students-fall2026/final-project-popcorn/actions/workflows/frontend.yml)
[![Backend CI/CD](https://github.com/software-students-fall2026/final-project-popcorn/actions/workflows/backend.yml/badge.svg?branch=main)](https://github.com/software-students-fall2026/final-project-popcorn/actions/workflows/backend.yml)

**Pick a movie, one matchup at a time.** Popcorn helps you decide what to watch on your own or with friends. Choose a few genres, then pick between two movies at a time.

- **Singleplayer** uses a winner-stays format. Your pick faces a new challenger each round. After 20 rounds, the last movie standing is your recommendation.
- **Multiplayer** lets a host create a room and share a link. The goal is to recommend one movie based on everyone's choices.

**Try it live:** [http://164.90.128.56](http://164.90.128.56)

[Quick start](#quick-start) · [Configuration](#configuration) · [Tests](#tests) · [Deployment](#deployment) · [Team](#team) · [Gameplay](#gameplay)

## Quick start

Install [Git](https://git-scm.com/downloads) and [Docker with the Compose plugin](https://docs.docker.com/compose/install/). Start Docker before continuing. You'll also need a [TMDB API key](https://www.themoviedb.org/settings/api) to load genres and movies.

### 1. Get the code

```sh
git clone https://github.com/software-students-fall2026/final-project-popcorn.git
cd final-project-popcorn
```

### 2. Configure the app

Copy [`env.example`](./env.example) to `.env` beside [`docker-compose.yml`](./docker-compose.yml). Skip the copy if you already have a local `.env`.

**macOS or Linux**

```sh
cp env.example .env
```

**Windows PowerShell**

```powershell
Copy-Item env.example .env
```

Open `.env` in a text editor and replace these two values.

| Variable | What to enter |
| --- | --- |
| `TMDB_API_KEY` | Your TMDB v3 API key. The backend passes it as the `api_key` parameter. |
| `SECRET_KEY` | A private, random string for Flask to sign session cookies. Keep the same value across restarts. |

You can generate a secret on any platform with Docker. Copy the output into `.env` after `SECRET_KEY=`.

```sh
docker run --rm python:3.14-slim python -c "import secrets; print(secrets.token_hex(32))"
```

Leave the other example values in place for a local build. Keep `.env` out of Git.

### 3. Start all three services

Run these commands from the repository root.

```sh
docker compose up --build -d
docker compose ps
```

Open **[Popcorn at localhost:8000](http://localhost:8000)**. No starter data import is required. The backend fetches genres and movies from TMDB on demand and caches movie details in MongoDB.

### 4. Try it out

- Open [Singleplayer](http://localhost:8000/single/start), select at least one genre and pick between two movies for 20 rounds. The last movie standing is your recommendation.
- Open [Multiplayer](http://localhost:8000/multi/start), enter your name and a room name, choose genres and create a room. Open the invitation link in a private window to try joining as a second player. A link containing `localhost` works only on the same computer. Each player's winning movie is added to a final shortlist, and the host chooses the movie for the group.
- [Sign up](http://localhost:8000/register) to keep a watched list on your [profile](http://localhost:8000/profile). Movies you mark as watched won't be suggested to you again.

Stop the app with `docker compose down`. MongoDB keeps its data in the `mongo-data` volume between runs.


## Configuration

| Service | Responsibility | Container image |
| --- | --- | --- |
| [Frontend](./frontend/) | Flask renders the pages and calls the backend. | [sethderusha05/popcorn-frontend](https://hub.docker.com/r/sethderusha05/popcorn-frontend) |
| [Backend](./backend/) | Flask handles accounts, movie data, rooms, matchups and viewing history. | [sethderusha05/popcorn-backend](https://hub.docker.com/r/sethderusha05/popcorn-backend) |
| MongoDB | Stores accounts, login tokens, movies, sessions and history. | [mongo:8](https://hub.docker.com/_/mongo) |

The remaining settings in `env.example` control ports, service addresses and image names.

| Variable | Local value | How it's used |
| --- | --- | --- |
| `FRONTEND_PORT` | `8000` | Browser port. Change this if port 8000 is busy. |
| `MONGO_DBNAME` | `popcorn` | Database name. |
| `MONGO_URI` | `mongodb://localhost:27017` | Compose overrides this with `mongodb://mongodb:27017` for the backend. |
| `BACKEND_URL` | `http://localhost:5001` | Compose overrides this with `http://backend:5001` for the frontend. |
| `DOCKERHUB_USERNAME` | `sethderusha05` for published images | Sets the image namespace. The example placeholder works for local builds. |

After editing `.env`, run `docker compose up -d --build` again to apply changes.

### Troubleshooting

| Symptom | What to check |
| --- | --- |
| A page won't load | Open [frontend health](http://localhost:8000/health) and [backend health](http://localhost:5001/health). Each should return `{"status":"ok"}`. |
| The app opens but genres are missing | Check [the genres endpoint](http://localhost:5001/movies/genres), your TMDB key and internet connection. |
| A service keeps restarting | Run `docker compose logs --tail=60 frontend backend mongodb` from the repository root. |

## Tests

Each Python service has its own Pipenv environment and an **80% minimum coverage** requirement. Install Python 3.14 and [Pipenv](https://pipenv.pypa.io/) for local testing. Run each block from the repository root in a separate terminal.

**Backend**

```sh
cd backend
pipenv sync --dev
pipenv run pytest
```

**Frontend**

```sh
cd frontend
pipenv sync --dev
pipenv run pytest
```

To run the same lint and formatting checks as CI, run these commands inside each service directory.

```sh
pipenv run pylint app tests
pipenv run black --check --diff .
```

To run only the matchup and results tests, run the following from the backend directory.

```sh
pipenv run pytest tests/test_single_algorithm.py tests/test_single_results.py tests/test_multi_results.py --no-cov
```

To run the full backend test suite to verify the overall coverage requirement:

```sh
pipenv run pytest
```

## Deployment

The [frontend workflow](./.github/workflows/frontend.yml) and [backend workflow](./.github/workflows/backend.yml) run on relevant pull requests and pushes to `main`. Both check lint, formatting and test coverage. After a successful push to `main`, the affected workflow [publishes its image](./.github/workflows/docker-publish.yml) to Docker Hub with `latest` and short commit tags, then [updates the service](./.github/workflows/deploy.yml) on DigitalOcean.

For maintainers setting up deployment, install Docker and Compose on the droplet and place the configured `.env` in `~/popcorn/` for the deployment user. The workflow copies the Compose file and uses these GitHub Actions settings.

| Setting type | Names |
| --- | --- |
| Repository variable | `DOCKERHUB_USERNAME` |
| Repository secrets | `DOCKERHUB_TOKEN`, `DO_HOST`, `DO_USER`, `DO_SSH_KEY` |

For course review, share the required private configuration with course admins through a private channel. Keep only dummy values in `env.example`.

## Team

- [Jade](https://github.com/Jade-Leong)
- [Risha](https://github.com/rishachada)
- [Sanjana](https://github.com/schauhans)
- [Seth](https://github.com/sethderusha)
- [Yufei](https://github.com/yufeiihuang)

## Movie data

Movie details and posters come from [The Movie Database](https://www.themoviedb.org/). This product uses the TMDB API but is not endorsed or certified by TMDB.


## Gameplay

### Singleplayer

1. The player selects one or more genres.
2. A pool of 21 movies is retrieved from TMDB through the movie repository.
3. Two movies are presented to the player.
4. The selected movie advances to the next round, while the other movie is eliminated.
5. A new challenger is introduced each round.
6. After 20 rounds, the last remaining movie is recommended to the player.

The results include the winning movie's information, the number of rounds completed, the number of movies considered, and the IDs of the eliminated movies.

### Multiplayer

1. The host creates a room, selects genres, and shares an invitation link.
2. Participants join the room using the shared join code.
3. The host starts the game.
4. Each participant independently completes 20 rounds using the same initial pool of 21 movies.
5. Once everyone finishes, their individual winning movies are collected into a shortlist.
6. Duplicate movies are combined, displaying how many participants selected each movie and who selected it.
7. The host chooses the final movie from the shortlist.

Participants can complete their rounds at their own pace without having to wait for other players between rounds. The host does not have to select the most popular movie.

### Matchup and results logic

Both game modes reuse the same winner-stays algorithm.

| Function | Responsibility |
| --- | --- |
| `initialize_game()` | Initializes the game state and movie pool. |
| `get_current_matchup()` | Returns the current two movie IDs. |
| `record_choice()` | Records the selection, eliminates the losing movie, and advances the game. |
| `get_singleplayer_result()` | Retrieves the winning movie and game statistics. |
| `get_multiplayer_results()` | Collects individual winners, removes duplicates, and counts selections. |
| `select_multiplayer_winner()` | Validates the host's final movie selection and returns the group result. |

The algorithm is implemented in [`algorithm.py`](./backend/app/matchup/algorithm.py), and the results logic is implemented in [`results.py`](./backend/app/matchup/results.py).
