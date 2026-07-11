# Deployment Guide

## Prerequisites
- PostgreSQL 15+
- Docker & Docker Compose

## Steps
1. Copy `.env.example` to `.env`.
2. Configure `POSTGRES_PASSWORD` and `PERPETUA_JWT_SECRET` in `.env`.
3. Run `docker compose -f docker-compose.prod.yml up -d`.

Database migrations run automatically via the one-shot `migrate` service before the API, worker, and orchestrator start.

## Scaling
- **Workers**: You can safely scale `worker` containers horizontally.
- **Orchestrator**: Currently active/active capable via row-level locks, but 1-3 instances is recommended.
- **API**: Stateless, scale as needed.
