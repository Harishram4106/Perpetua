# Perpetua Quickstart

Welcome to Perpetua, the durable workflow orchestration engine.

## Prerequisites
- Python 3.11+
- Node.js 18+ (for frontend)
- PostgreSQL
- `uv` package manager

## Installation

```bash
# Clone the repository
git clone https://github.com/perpetua/perpetua.git
cd perpetua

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

- **Frontend Console**: `http://localhost:5173`
- **OpenAPI Docs**: `http://localhost:8000/docs`
- **Prometheus Metrics**: `http://localhost:8000/metrics`

You can log in to the frontend using the default admin or tenant credentials provided by your deployment script.
