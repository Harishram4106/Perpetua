# Perpetua Quickstart

Welcome to Perpetua, the durable workflow orchestration engine.

## Prerequisites
- Python 3.11+
- Node.js 20.9+ (for frontend; required by Next.js 16)
- PostgreSQL
- `uv` package manager

## Installation

```bash
# Clone the repository
git clone https://github.com/Harishram4106/Perpetua.git
cd Perpetua

# Create a virtual environment and install dependencies
uv venv
source .venv/bin/activate
uv pip install -e .

# Install frontend dependencies
cd frontend
npm install
cd ..
```

## Setup Database

Ensure PostgreSQL is running, then run migrations:
```bash
uv run alembic upgrade head
```

## Running the Services

You need to run four separate processes for a full deployment:

1. **API Server**: `uv run uvicorn api.main:app --reload --port 8000`
2. **Orchestrator**: `uv run python -m orchestrator.main`
3. **Worker**: `uv run python -m worker.main`
4. **Frontend**: `cd frontend && npm run dev`

## Accessing the Platform

- **Frontend Console**: `http://localhost:3000`
- **OpenAPI Docs**: `http://localhost:8000/docs`
- **Prometheus Metrics**: `http://localhost:8000/metrics`

## Logging In

The console authenticates with a JWT signed with your `PERPETUA_JWT_SECRET`. Generate one and paste it into the login form:

```bash
# Admin token
python3 -c "import jwt; print(jwt.encode({'sub':'admin','role':'admin'}, '<your PERPETUA_JWT_SECRET>', algorithm='HS256'))"

# Tenant token (the tenant_id must exist in the organizations table)
python3 -c "import jwt; print(jwt.encode({'sub':'user','role':'user','tenant_id':'<org-id>'}, '<your PERPETUA_JWT_SECRET>', algorithm='HS256'))"
```

Alternatively, register a user via `POST /auth/register` and use the returned token.
