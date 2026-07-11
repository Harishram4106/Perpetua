# Local Development Guide

## Environment Variables
Copy `.env.example` to `.env` and configure:
```
DATABASE_URL=postgresql+psycopg://perpetua:perpetua@localhost:5432/perpetua
PERPETUA_JWT_SECRET=supersecret1234567890
PERPETUA_CORS_ORIGINS=http://localhost:3000,http://127.0.0.1:3000
```

## Running Tests
To run the full test suite:
```bash
uv run pytest tests/ -v
```

## Running the E2E Acceptance Script
With the full stack running (API, orchestrator, worker, frontend):
```bash
cd e2e && npm install
export E2E_ADMIN_TOKEN=$(python3 -c "import jwt; print(jwt.encode({'sub':'admin_user','role':'admin'}, '<your PERPETUA_JWT_SECRET>', algorithm='HS256'))")
export E2E_TENANT_TOKEN=$(python3 -c "import jwt; print(jwt.encode({'sub':'tenant_user','role':'user','tenant_id':'tenant123'}, '<your PERPETUA_JWT_SECRET>', algorithm='HS256'))")
# the tenant org must exist:
#   psql -c "INSERT INTO organizations (id,name) VALUES ('tenant123','E2E Tenant') ON CONFLICT DO NOTHING"
node test.js
```

## Load Testing
With the stack running and [k6](https://k6.io) installed:
```bash
JWT_TOKEN=<admin JWT> k6 run load_test/k6_load.js
```

## SDK Generation
If you modify the API, regenerate SDKs:
```bash
./scripts/generate_sdks.sh
```
