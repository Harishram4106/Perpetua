# Docker Development Guide

To run Perpetua in Docker for production or testing without installing dependencies locally, use the provided `docker-compose.yml`.

## Starting the Stack

```bash
docker-compose up --build -d
```

This will start:
- Postgres Database (port 5432)
- API Server (port 8000)
- Orchestrator (background)
- Worker (background)
- Frontend (port 3000)
- Prometheus (port 9090)
- Grafana (port 3001)

## Viewing Logs

```bash
docker-compose logs -f
```

## Stopping the Stack

```bash
docker-compose down
```
