# Local Development Guide

## Environment Variables
Copy `.env.example` to `.env` and configure:
```
DATABASE_URL=postgresql+psycopg://perpetua:perpetua@localhost:5432/perpetua
PERPETUA_JWT_SECRET=supersecret1234567890
PERPETUA_CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173
```

## Running Tests
To run the full test suite:
```bash
uv run pytest tests/ -v
```

## Running the Acceptance Script
To verify the end-to-end integration:
```bash
node scripts/run_acceptance.js
```

## SDK Generation
If you modify the API, regenerate SDKs:
```bash
./scripts/generate_sdks.sh
```
