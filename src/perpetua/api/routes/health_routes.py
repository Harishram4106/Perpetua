from fastapi import APIRouter, Response, Depends
from fastapi.responses import JSONResponse
from prometheus_client import generate_latest, CONTENT_TYPE_LATEST
from sqlalchemy import text
from perpetua.common.db import get_session, get_db_dependency
from sqlalchemy.orm import Session

router = APIRouter(tags=["Health & Observability"])

@router.get(
    "/metrics",
    summary="Prometheus Metrics",
    description="Exposes Prometheus metrics for the Perpetua API."
)
def get_metrics():
    """Prometheus metrics endpoint."""
    # Update active workflows metric
    from perpetua.common.models import WorkflowExecution
    from sqlalchemy import select, func
    from perpetua.api.observability import ACTIVE_WORKFLOWS
    with get_session() as session:
        active = session.execute(
            select(func.count(WorkflowExecution.id))
            .where(WorkflowExecution.status == "RUNNING")
        ).scalar()
        ACTIVE_WORKFLOWS.set(active or 0)
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)

@router.get(
    "/live",
    summary="Liveness Probe",
    description="Check if the application is running."
)
def liveness():
    """Liveness probe. Used to check if the application is running."""
    return {"status": "alive"}

@router.get(
    "/health",
    summary="Health Check",
    description="Verifies database connectivity."
)
def health(db: Session = Depends(get_db_dependency)):
    """Health check. Verifies database connectivity."""
    try:
        db.execute(text("SELECT 1"))
        return {"status": "healthy", "database": "connected"}
    except Exception as e:
        from perpetua.api.observability import DB_CONNECTION_ERRORS
        DB_CONNECTION_ERRORS.inc()
        return JSONResponse(status_code=503, content={"status": "unhealthy", "database": "disconnected", "error": str(e)})

@router.get(
    "/ready",
    summary="Readiness Probe",
    description="Checks if migrations are applied and DB is fully operational."
)
def readiness(db: Session = Depends(get_db_dependency)):
    """Readiness probe. Checks if migrations are applied and DB is fully operational."""
    try:
        res = db.execute(text("SELECT version_num FROM alembic_version LIMIT 1")).fetchone()
        migration_version = res[0] if res else "unknown"
        return {"status": "ready", "migration_version": migration_version}
    except Exception:
        from perpetua.api.observability import DB_CONNECTION_ERRORS
        DB_CONNECTION_ERRORS.inc()
        return JSONResponse(status_code=503, content={"status": "not_ready", "error": "Database not ready or unmigrated"})
