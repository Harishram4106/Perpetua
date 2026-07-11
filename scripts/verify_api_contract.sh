#!/bin/bash
set -e

echo "Verifying API Contract drift..."

TEMP_SPEC="/tmp/openapi_temp.json"
CHECKED_IN_SPEC="generated/openapi/openapi.json"

# Python script to generate temp spec
cat << 'EOF' > /tmp/temp_export.py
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
with open("/tmp/openapi_temp.json", "w") as f:
    json.dump(openapi_schema, f, indent=2)
EOF

PYTHONPATH=. uv run python /tmp/temp_export.py

if ! cmp -s "$TEMP_SPEC" "$CHECKED_IN_SPEC"; then
    echo "ERROR: API Contract Drift Detected!"
    echo "The OpenAPI spec generated from code does not match $CHECKED_IN_SPEC."
    echo "Please run 'scripts/export_openapi.py' and commit the changes."
    diff -u "$CHECKED_IN_SPEC" "$TEMP_SPEC" || true
    exit 1
else
    echo "SUCCESS: API Contract matches implementation."
fi
