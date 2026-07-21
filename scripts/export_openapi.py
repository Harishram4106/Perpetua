import json
from perpetua.api.main import app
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
