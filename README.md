# 🍿 Popcorn

## Run

```bash
cp env.example .env
docker compose up --build
```

- Frontend: http://localhost:8000
- Backend: http://localhost:5001

Stop with `docker compose down`.

## Test

```bash
cd backend   # or frontend
pipenv install --dev
pipenv run pytest
```
