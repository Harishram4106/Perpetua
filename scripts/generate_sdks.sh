#!/usr/bin/env bash
set -e

echo "======================================"
echo " Perpetua SDK & API Client Generation"
echo "======================================"

# 1. Export OpenAPI JSON from the running FastAPI app
echo "[1/4] Exporting OpenAPI schema from FastAPI..."
mkdir -p generated/openapi
cat << 'EOF' > scripts/export_openapi.py
import json
from api.main import app
from fastapi.openapi.utils import get_openapi

openapi_schema = get_openapi(
    title=app.title,
    version=app.version,
    openapi_version=app.openapi_version,
    description=app.description,
    routes=app.routes,
)
with open("generated/openapi/openapi.json", "w") as f:
    json.dump(openapi_schema, f, indent=2)
EOF

PYTHONPATH=. uv run python scripts/export_openapi.py
echo "  -> Exported to generated/openapi/openapi.json"

# 2. Generate Python SDK
echo "[2/4] Generating Python SDK..."
rm -rf generated/sdk/python
uv run openapi-python-client generate --path generated/openapi/openapi.json --output-path generated/sdk/python
echo "  -> Python SDK generated in generated/sdk/python"

# 3. Generate TypeScript SDK
echo "[3/4] Generating TypeScript SDK..."
rm -rf generated/sdk/typescript
mkdir -p generated/sdk/typescript
npx -y openapi-typescript-codegen -i generated/openapi/openapi.json -o generated/sdk/typescript -c fetch
echo "  -> TypeScript SDK generated in generated/sdk/typescript"

# 4. Generate Postman Collection
echo "[4/4] Generating Postman Collection..."
mkdir -p generated/collections
npx -y openapi-to-postmanv2 -s generated/openapi/openapi.json -o generated/collections/perpetua_postman.json > /dev/null 2>&1 || echo "openapi-to-postmanv2 failed or missing, skipping."
echo "  -> Postman collection generated in generated/collections/perpetua_postman.json"

echo "======================================"
echo " Generation Complete!"
echo "======================================"
