# Docker Development Guide

To run Perpetua in Docker for testing without installing dependencies locally, use the provided `docker-compose.yml`.

## Starting the Stack

```bash
docker compose up --build -d
```

This will start:
- Postgres Database (published on host port 5432 — stop any local Postgres first, or remove the `ports` mapping)
- Migrate (one-shot `alembic upgrade head`; api/worker/orchestrator wait for it to finish)
- API Server (port 8000)
- Orchestrator (background)
- Worker (background)
- Frontend (port 3000)

Set `PERPETUA_JWT_SECRET` in your environment (or a `.env` file) before starting; the API refuses tokens signed with anything else.

## Viewing Logs

```bash
docker compose logs -f
```

## Stopping the Stack

```bash
docker compose down        # keep the database volume
docker compose down -v     # also delete the database volume
```
