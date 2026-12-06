# TaskFlow API

A REST API for team task management, in the style of a small Jira or Trello backend. It is built with **FastAPI, SQLAlchemy 2.0 and PostgreSQL**, and has JWT authentication, role-based access control, rate limiting, filtering and pagination, tests, Docker and CI.

## Features

| Area | What's implemented |
|---|---|
| **Auth** | Registration, OAuth2 password login, JWT access tokens, bcrypt password hashing, `/auth/me` |
| **Authorization** | Project roles (`owner` and `member`). Non-members get `404` rather than `403`, so project IDs are not leaked. Only owners can delete projects or invite members. |
| **Tasks** | Full CRUD, partial updates with `PATCH`, and a check that the assignee is a project member |
| **Querying** | Filters on status, priority, assignee and title search, sorting, `limit`/`offset` pagination with total count |
| **Rate limiting** | Token-bucket middleware with a stricter bucket on `/auth/login` to slow brute-force attempts, and a `Retry-After` header |
| **Observability** | Request logging with latency and an `X-Request-ID` header, plus a `/health` check that pings the database |
| **Ops** | Dockerfile running as a non-root user, docker-compose with Postgres, GitHub Actions CI |

## Architecture

```
client ─► RateLimitMiddleware ─► logging middleware ─► routers (auth, projects/tasks)
                                                          │  Depends(get_current_user)  ─► JWT verify
                                                          │  Depends(get_db)            ─► SQLAlchemy session
                                                          ▼
                                                PostgreSQL (SQLite for tests/dev)
```

Data model: `User ─< Membership >─ Project ─< Task`. A membership carries a role, and a task has an optional assignee. There is a composite index on `(project_id, status)` for the most common query, the board view.

## Run it

```bash
git clone https://github.com/Eenapatisumanth/taskflow-api.git
cd taskflow-api/taskflow-api

docker compose up --build          # API on http://localhost:8000/docs, Postgres included
```

Or locally with SQLite:

```bash
pip install -r requirements-dev.txt
uvicorn app.main:app --reload
pytest -q
```

## Example

```bash
curl -X POST localhost:8000/auth/register -H 'Content-Type: application/json' \
  -d '{"email":"ada@example.com","name":"Ada","password":"s3cure-pass"}'
TOKEN=$(curl -s -X POST localhost:8000/auth/login -d 'username=ada@example.com&password=s3cure-pass' | jq -r .access_token)
curl -X POST localhost:8000/projects -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' -d '{"name":"Launch"}'
curl -X POST localhost:8000/projects/1/tasks -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"title":"Write spec","priority":"high","due_date":"2026-12-31"}'
curl "localhost:8000/projects/1/tasks?status=todo&priority=high&sort=due_date&limit=10" -H "Authorization: Bearer $TOKEN"
```

## Tests

The tests cover the auth flow (duplicate email, wrong password, weak password, forged token), task CRUD with filters, search and pagination bounds, isolation between users and project roles, the assignee check, token-bucket refill (using a fake clock) and login rate limiting. Each test runs against a fresh in-memory database.

## Design notes and next steps

- **The in-memory rate limiter** is correct for a single instance. To scale out, it would move to Redis with the same algorithm in an atomic Lua script.
- **Migrations:** tables are created at startup for simplicity. Alembic is the next step for schema changes.
- **Refresh tokens** and token revocation are not implemented yet, so access tokens are short-lived (30 minutes).
