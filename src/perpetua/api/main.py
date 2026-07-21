"""FastAPI application — Phase 31: production hardening with auth, pagination, batched queries."""
import os
import uuid
from datetime import datetime, timezone

from fastapi import FastAPI, HTTPException, Query, Security, Request
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select, func
from sqlalchemy.orm import Session

from perpetua.api.auth import Principal, require_admin, require_user
from perpetua.common.workflows import WORKFLOW_REGISTRY
from perpetua import workflows  # noqa: F401 — populates WORKFLOW_REGISTRY with the deployed workflow definitions
from perpetua.common.db import get_session, engine as db_engine
from perpetua.common.models import (
    Event, Task, WorkflowExecution, AdminAuditEvent, SideEffect,
    WorkerRegistry, ReconciliationRun, ReconciliationFinding, Timer
)
from perpetua.common.schemas import (
    LightweightExecutionSummary,
    AdminAuditEventSchema,
    DiagnosisSchema,
    ExecutionDetail,
    ExecutionSummary,
    EventSchema,
    TaskSchema,
    SideEffectSchema,
    TimerSchema,
    StartWorkflowRequest,
    StartWorkflowResponse,
    SignalRequest,
    STANDARD_RESPONSES,
)
from perpetua.common.diagnosis import (
    HEALTH_STUCK,
    HEALTH_ACTION_REQUIRED,
    HEALTH_RESUMABLE_RECLAIMABLE,
    HEALTH_WAITING_ON_LEASE,
    TERMINAL_STATUSES,
    build_execution_snapshot,
    build_task_snapshot,
    build_side_effect_snapshot,
    build_timer_snapshot,
    diagnose_execution,
    detect_side_effect_drift,
)
from perpetua.common.reconciliation import (
    run_reconciliation_sweep,
    get_worker_liveness,
)
from perpetua.common.scheduler import compute_scheduler_summary


# ── OBSERVABILITY ────────────────────────────────────────────────────────────

from perpetua.api.observability import setup_logging, setup_telemetry, API_REQUESTS, API_LATENCY
import time

logger = setup_logging("perpetua-api")

# Standard Error Models for OpenAPI
from pydantic import BaseModel
class ErrorModel(BaseModel):
    detail: str


# ── CORS ──────────────────────────────────────────────────────────────────────

_cors_origins_raw = os.environ.get("PERPETUA_CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000")
_cors_origins = [o.strip() for o in _cors_origins_raw.split(",") if o.strip()]

from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded

limiter = Limiter(key_func=get_remote_address, default_limits=["100/minute"])

from importlib.metadata import version as _pkg_version, PackageNotFoundError

try:
    _PERPETUA_VERSION = _pkg_version("perpetua")
except PackageNotFoundError:
    _PERPETUA_VERSION = "0.0.0-dev"

app = FastAPI(
    title="Perpetua — Workflow Engine",
    description="Durable Workflow Orchestration Engine\n\nThis API provides programmatic access to start, signal, cancel, and monitor durable workflows.",
    version=_PERPETUA_VERSION,
)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

# Set up OTEL tracing for FastAPI and SQLAlchemy
setup_telemetry("perpetua-api", app=app, engine=db_engine)

@app.middleware("http")
async def metrics_middleware(request: Request, call_next):
    start_time = time.time()
    try:
        response = await call_next(request)
        status_code = str(response.status_code)
        return response
    except Exception:
        status_code = "500"
        raise
    finally:
        latency = time.time() - start_time
        API_REQUESTS.labels(endpoint=request.url.path, method=request.method, status=status_code).inc()
        API_LATENCY.labels(endpoint=request.url.path).observe(latency)

from starlette.middleware.base import BaseHTTPMiddleware

class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-XSS-Protection"] = "1; mode=block"
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        response.headers["Content-Security-Policy"] = "default-src 'self'"
        return response

app.add_middleware(SecurityHeadersMiddleware)

app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_methods=["GET", "POST", "OPTIONS", "PUT", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)

from perpetua.api.routes import auth_routes, billing_routes, health_routes
from perpetua.api.routes.org_routes import router as org_router
from perpetua.api.routes.api_key_routes import router as api_key_router
app.include_router(auth_routes.router)
app.include_router(billing_routes.router)
app.include_router(health_routes.router)
app.include_router(org_router)
app.include_router(api_key_router)


# ── helpers ───────────────────────────────────────────────────────────────────

_MAX_PAYLOAD_BYTES = int(os.environ.get("PERPETUA_MAX_PAYLOAD_BYTES", "1048576"))


def _load_side_effects(session: Session, execution_id):
    return session.execute(
        select(SideEffect)
        .where(SideEffect.idempotency_key.startswith(f"{execution_id}:"))
        .order_by(SideEffect.created_at.asc())
    ).scalars().all()


def _load_timers(session: Session, execution_id):
    return session.execute(
        select(Timer)
        .where(Timer.execution_id == execution_id)
    ).scalars().all()


def _is_waiting_for_signal(session: Session, execution_id):
    """
    Returns True if the execution is currently suspended waiting for a signal.
    """
    events = session.execute(
        select(Event)
        .where(Event.execution_id == execution_id)
        .order_by(Event.seq.asc())
    ).scalars().all()

    execution = session.get(WorkflowExecution, execution_id)
    if not execution:
        return False

    from perpetua.common.workflows import WorkflowStateView
    state_view = WorkflowStateView.build_from_events(execution, events)
    return state_view.active_wait_type == "Signal"


def _run_diagnosis(execution, tasks, side_effects, timers, state_view, latest_checkpoint_seq=0, events=None):
    """Call the central diagnosis layer and return a DiagnosisSchema."""
    result = diagnose_execution(
        build_execution_snapshot(execution, state_view, latest_checkpoint_seq),
        [build_task_snapshot(t) for t in tasks],
        [build_side_effect_snapshot(s) for s in side_effects],
        timers=[build_timer_snapshot(t) for t in timers],
        state_view=state_view,
        events=events,
    )
    return DiagnosisSchema(
        health=result.health,
        derived_state=result.derived_state,
        derived_reason=result.derived_reason,
        admin_actions=result.admin_actions,
        affected_task_id=result.affected_task_id,
        severity=result.severity,
        repairability=result.repairability,
    )


def _build_state_view_for_execution(session: Session, ex: WorkflowExecution, events: list):
    """
    Build WorkflowStateView from checkpoint + tail events.
    Returns (state_view, latest_seq).
    """
    from perpetua.common.workflows import WorkflowStateView
    from perpetua.common.models import ExecutionCheckpoint

    latest_checkpoint = session.execute(
        select(ExecutionCheckpoint)
        .where(ExecutionCheckpoint.execution_id == ex.id)
        .order_by(ExecutionCheckpoint.checkpoint_seq.desc())
        .limit(1)
    ).scalar_one_or_none()

    if latest_checkpoint:
        try:
            state_view = WorkflowStateView.from_json(latest_checkpoint.state_snapshot)
            if state_view.workflow_version != ex.workflow_version:
                raise ValueError("Version mismatch")
            tail = [e for e in events if e.seq > latest_checkpoint.checkpoint_seq]
            state_view = WorkflowStateView.build_from_events(ex, tail, base_view=state_view)
            return state_view, latest_checkpoint.checkpoint_seq
        except Exception:
            return None, latest_checkpoint.checkpoint_seq
    else:
        try:
            state_view = WorkflowStateView.build_from_events(ex, events)
            return state_view, 0
        except Exception:
            return None, 0


# ── Batched data loading helpers (eliminates N+1) ─────────────────────────────

def _batch_load_tasks(session: Session, execution_ids: list) -> dict:
    """Load all tasks for a list of execution IDs in ONE query. Returns dict keyed by exec_id."""
    if not execution_ids:
        return {}
    rows = session.execute(
        select(Task).where(Task.execution_id.in_(execution_ids))
    ).scalars().all()
    result: dict = {}
    for t in rows:
        result.setdefault(t.execution_id, []).append(t)
    return result


def _batch_load_events(session: Session, execution_ids: list) -> dict:
    """Load all events for a list of execution IDs in ONE query ordered by seq."""
    if not execution_ids:
        return {}
    rows = session.execute(
        select(Event)
        .where(Event.execution_id.in_(execution_ids))
        .order_by(Event.execution_id, Event.seq.asc())
    ).scalars().all()
    result: dict = {}
    for e in rows:
        result.setdefault(e.execution_id, []).append(e)
    return result


def _batch_load_side_effects(session: Session, execution_ids: list) -> dict:
    """Load all side_effects for a list of execution IDs in ONE query."""
    if not execution_ids:
        return {}
    rows = session.execute(
        select(SideEffect).where(SideEffect.execution_id.in_(execution_ids))
        .order_by(SideEffect.created_at.asc())
    ).scalars().all()
    result: dict = {}
    for s in rows:
        result.setdefault(s.execution_id, []).append(s)
    return result


def _batch_load_timers(session: Session, execution_ids: list) -> dict:
    """Load all timers for a list of execution IDs in ONE query."""
    if not execution_ids:
        return {}
    rows = session.execute(
        select(Timer).where(Timer.execution_id.in_(execution_ids))
    ).scalars().all()
    result: dict = {}
    for t in rows:
        result.setdefault(t.execution_id, []).append(t)
    return result


# ── POST /workflows/start ─────────────────────────────────────────────────────

from opentelemetry import trace
tracer = trace.get_tracer(__name__)

@app.post(
    "/workflows/start", 
    response_model=StartWorkflowResponse, 
    status_code=201, 
    tags=["Workflows"],
    summary="Start Workflow Execution",
    description="Initiates a new durable workflow execution. Validates input schema against the requested workflow version.",
    responses={**STANDARD_RESPONSES, 201: {"description": "Workflow execution created"}},
)
def start_workflow(
    body: StartWorkflowRequest,
    principal: Principal = Security(require_user),
):
    """
    Create a new workflow execution.

    CRITICAL INVARIANT: execution row + WorkflowStarted event + WORKFLOW_TASK
    are written in a single transaction.
    """
    with tracer.start_as_current_span("start_workflow") as span:
        span.set_attribute("tenant_id", principal.tenant_id or "admin")
        span.set_attribute("workflow_type", body.workflow_type)
    # Input size guard
    import json
    payload_str = json.dumps(body.input)
    if len(payload_str.encode()) > _MAX_PAYLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Workflow input payload exceeds 1 MB limit.")
        
    if principal.tenant_id is None and principal.role != "admin":
        raise HTTPException(status_code=400, detail="X-Tenant-ID header is required for non-admin users")
        
    from perpetua.common.models import OrganizationQuota
    # Quotas are per-tenant; tenantless admin operations are not quota-tracked.
    if principal.tenant_id is not None:
        with get_session() as session:
            quota = session.query(OrganizationQuota).filter_by(organization_id=principal.tenant_id).first()
            if not quota:
                from datetime import datetime, timezone, timedelta
                quota = OrganizationQuota(
                    organization_id=principal.tenant_id,
                    executions_count=0,
                    executions_limit=100, # Free tier
                    reset_at=datetime.now(timezone.utc) + timedelta(days=30)
                )
                session.add(quota)
                session.commit()

    try:
        if body.workflow_version is None:
            workflow_def = WORKFLOW_REGISTRY.get_latest(body.workflow_type)
        else:
            workflow_def = WORKFLOW_REGISTRY.get(body.workflow_type, body.workflow_version)
    except KeyError:
        ver_str = body.workflow_version if body.workflow_version is not None else "latest"
        raise HTTPException(status_code=400, detail=f"Unknown workflow type '{body.workflow_type}' version '{ver_str}'")

    try:
        workflow_def.input_validator(body.input)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=f"Invalid input: {e}")

    from perpetua.api.observability import WORKFLOW_STARTS
    WORKFLOW_STARTS.labels(workflow_type=body.workflow_type).inc()

    from datetime import timedelta
    from sqlalchemy.exc import IntegrityError

    execution_id = body.execution_id or uuid.uuid4()

    with get_session() as session:
        quota = session.query(OrganizationQuota).filter_by(organization_id=principal.tenant_id).with_for_update().first()
        if quota and quota.executions_count >= quota.executions_limit:
            raise HTTPException(status_code=429, detail="Quota exceeded. Please upgrade your billing plan.")
            
        if quota:
            quota.executions_count += 1
            
        if body.execution_id:
            existing = session.get(WorkflowExecution, body.execution_id)
            if existing:
                raise HTTPException(status_code=409, detail=f"Execution with ID {body.execution_id} already exists.")

        execution = WorkflowExecution(
            id=execution_id,
            workflow_type=body.workflow_type,
            workflow_version=workflow_def.version,
            status="RUNNING",
            input=body.input,
            current_seq=1,
            tenant_id=principal.tenant_id,
            owner_subject=principal.identity,
            deadline_at=func.now() + timedelta(seconds=body.timeout_seconds) if body.timeout_seconds else None
        )
        session.add(execution)
        try:
            session.flush()
        except IntegrityError:
            raise HTTPException(status_code=409, detail=f"Execution with ID {execution_id} already exists.")

        event = Event(
            id=uuid.uuid4(),
            execution_id=execution.id,
            seq=1,
            event_type="WorkflowStarted",
            payload={"input": body.input},
        )
        session.add(event)
        execution.current_seq = 1  # type: ignore

        task = Task(
            id=uuid.uuid4(),
            execution_id=execution.id,
            task_type="WORKFLOW_TASK",
            status="PENDING",
        )
        session.add(task)

        execution_id = execution.id

        span.set_attribute("execution_id", str(execution_id))
    return StartWorkflowResponse(id=execution_id, workflow_version=workflow_def.version)  # type: ignore


# ── POST /executions/{execution_id}/cancel ────────────────────────────────────

@app.post(
    "/executions/{execution_id}/cancel", 
    status_code=200, 
    tags=["Workflows"],
    summary="Cancel Execution",
    description="Signals the engine to gracefully cancel a running workflow execution. Idempotent if already cancelled.",
    responses=STANDARD_RESPONSES,
)
def cancel_execution(
    execution_id: uuid.UUID,
    principal: Principal = Security(require_user),
):
    """Cancel an execution. If it is already terminal, does nothing."""
    with get_session() as session:
        q = select(WorkflowExecution).where(WorkflowExecution.id == execution_id)
        if principal.role != "admin":
            q = q.where(WorkflowExecution.tenant_id == principal.tenant_id)
        execution = session.execute(q.with_for_update()).scalar_one_or_none()

        if execution is None:
            raise HTTPException(status_code=404, detail="Execution not found")

        if execution.status in TERMINAL_STATUSES:
            return {"status": execution.status, "action": "no_op"}

        if execution.status == "CANCEL_REQUESTED":
            return {"status": execution.status, "action": "no_op"}

        if execution.status == "RUNNING":
            execution.status = "CANCEL_REQUESTED"
            execution.cancel_requested_at = func.now()

            last_seq = session.execute(
                select(Event.seq)
                .where(Event.execution_id == execution.id)
                .order_by(Event.seq.desc())
                .limit(1)
            ).scalar_one()

            event = Event(
                id=uuid.uuid4(),
                execution_id=execution.id,
                seq=last_seq + 1,
                event_type="WorkflowCancelRequested",
                payload={"reason": "User requested cancellation"},
            )
            session.add(event)
            execution.current_seq = last_seq + 1  # type: ignore

            children = session.execute(
                select(WorkflowExecution)
                .where(
                    WorkflowExecution.parent_execution_id == execution.id,
                    WorkflowExecution.status == "RUNNING"
                )
                .with_for_update()
            ).scalars().all()
            for child in children:
                child.status = "CANCEL_REQUESTED"
                child.cancel_requested_at = func.now()

                child_last_seq = session.execute(
                    select(Event.seq)
                    .where(Event.execution_id == child.id)
                    .order_by(Event.seq.desc())
                    .limit(1)
                ).scalar_one()

                session.add(Event(
                    id=uuid.uuid4(),
                    execution_id=child.id,
                    seq=child_last_seq + 1,
                    event_type="WorkflowCancelRequested",
                    payload={"reason": "Parent execution cancelled or timed out"},
                ))
                child.current_seq = child_last_seq + 1

        return {"status": execution.status, "action": "cancel_requested"}


# ── POST /executions/{execution_id}/signals ────────────────────────────────────

@app.post(
    "/executions/{execution_id}/signals", 
    status_code=200, 
    tags=["Workflows"],
    summary="Send Signal",
    description="Delivers an asynchronous signal to a running workflow execution.",
    responses=STANDARD_RESPONSES,
)
def send_signal(
    execution_id: uuid.UUID,
    body: SignalRequest,
    principal: Principal = Security(require_user),
):
    """Send an external signal to a workflow execution."""
    # Signal payload size guard
    import json
    payload_str = json.dumps(body.payload)
    if len(payload_str.encode()) > _MAX_PAYLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Signal payload exceeds 1 MB limit.")

    with get_session() as session:
        q = select(WorkflowExecution).where(WorkflowExecution.id == execution_id)
        if principal.role != "admin":
            q = q.where(WorkflowExecution.tenant_id == principal.tenant_id)
        execution = session.execute(q.with_for_update()).scalar_one_or_none()

        if execution is None:
            raise HTTPException(status_code=404, detail="Execution not found")

        if execution.status in TERMINAL_STATUSES:
            raise HTTPException(status_code=409, detail="Cannot send signal to terminal execution")

        if execution.status == "CANCEL_REQUESTED":
            raise HTTPException(status_code=409, detail="Cannot send signal to an execution that is being cancelled")

        # Idempotency check:
        if body.idempotency_key:
            existing_events = session.execute(
                select(Event)
                .where(Event.execution_id == execution.id)
                .where(Event.event_type == "SignalReceived")
            ).scalars().all()
            for e in existing_events:
                if e.payload.get("idempotency_key") == body.idempotency_key:
                    return {"status": "ok", "action": "idempotent_noop"}

        last_seq = session.execute(
            select(Event.seq)
            .where(Event.execution_id == execution.id)
            .order_by(Event.seq.desc())
            .limit(1)
        ).scalar_one()

        next_seq = last_seq + 1

        event = Event(
            id=uuid.uuid4(),
            execution_id=execution.id,
            seq=next_seq,
            event_type="SignalReceived",
            payload={
                "signal_name": body.signal_name,
                "payload": body.payload,
                "idempotency_key": body.idempotency_key
            },
        )
        session.add(event)
        from perpetua.api.observability import SIGNALS_RECEIVED
        SIGNALS_RECEIVED.labels(signal_name=body.signal_name).inc()
        execution.current_seq = next_seq

        from perpetua.engine import enqueue_workflow_task_if_needed
        enqueue_workflow_task_if_needed(session, execution.id)

        return {"status": "ok"}


# ── GET /executions ───────────────────────────────────────────────────────────

_MAX_LIST_LIMIT = 200

@app.get(
    "/executions", 
    response_model=list[LightweightExecutionSummary],
    tags=["Workflows"],
    summary="List Executions",
    description="Returns a lightweight list of workflow executions. Only admins can see all executions; tenants see their own.",
    responses=STANDARD_RESPONSES,
)
def list_executions(
    status: str | None = Query(default=None, description="Filter by exact execution status"),
    health: str | None = Query(default=None, description="Filter by derived health bucket"),
    active_only: bool = Query(default=False, description="Only non-terminal executions"),
    terminal_only: bool = Query(default=False, description="Only terminal executions"),
    limit: int = Query(default=50, ge=1, le=_MAX_LIST_LIMIT, description="Max rows to return"),
    offset: int = Query(default=0, ge=0, description="Pagination offset"),
    principal: Principal = Security(require_user),
):
    """Return executions with optional operator filters and pagination. Includes derived health."""
    if health:
        raise HTTPException(status_code=400, detail="health filtering is not supported in the list view for performance reasons.")

    with get_session() as session:
        q = select(WorkflowExecution).order_by(WorkflowExecution.created_at.desc())

        if status:
            q = q.where(WorkflowExecution.status == status)
        if active_only:
            q = q.where(WorkflowExecution.status.not_in(list(TERMINAL_STATUSES)))
        if terminal_only:
            q = q.where(WorkflowExecution.status.in_(list(TERMINAL_STATUSES)))

        if principal.role != "admin":
            q = q.where(WorkflowExecution.tenant_id == principal.tenant_id)

        q = q.limit(limit).offset(offset)
        rows = session.execute(q).scalars().all()

        results = []
        for ex in rows:
            summary = LightweightExecutionSummary(
                id=ex.id,
                workflow_type=ex.workflow_type,
                workflow_version=ex.workflow_version,
                status=ex.status,
                created_at=ex.created_at,
                deadline_at=ex.deadline_at,
                cancel_requested_at=ex.cancel_requested_at,
                terminal_reason=ex.terminal_reason,
                current_seq=ex.current_seq,
                tenant_id=ex.tenant_id,
            )
            results.append(summary)

        return results


# ── GET /executions/stuck ────────────────────────────────────────────────────

@app.get("/executions/stuck", response_model=list[ExecutionSummary])
def list_stuck_executions(
    limit: int = Query(default=50, ge=1, le=_MAX_LIST_LIMIT, description="Max rows to return"),
    offset: int = Query(default=0, ge=0, description="Pagination offset"),
    principal: Principal = Security(require_user),
):
    """Return executions whose health is STUCK or ACTION_REQUIRED."""
    from perpetua.common.diagnosis import (
        HEALTH_STUCK_NO_RUNNABLE_WORK, HEALTH_STUCK_ORPHANED_RETRY, HEALTH_STUCK_UNRESOLVED_WAIT,
        HEALTH_DRIFTED_TASK_EVENT_MISMATCH, HEALTH_DRIFTED_TIMER_MISMATCH, HEALTH_DRIFTED_SIDE_EFFECT_MISMATCH,
        HEALTH_DRIFTED_SIGNAL_CORRUPTION, HEALTH_DRIFTED_CHILD_LINKAGE_MISMATCH, HEALTH_TERMINAL_CONTRADICTORY_ACTIVITY,
        HEALTH_IRREPARABLE_OPERATOR_REQUIRED
    )
    _STUCK_HEALTH_SET = frozenset({
        HEALTH_STUCK, HEALTH_ACTION_REQUIRED, "CORRUPT_CHECKPOINT",
        HEALTH_STUCK_NO_RUNNABLE_WORK, HEALTH_STUCK_ORPHANED_RETRY, HEALTH_STUCK_UNRESOLVED_WAIT,
        HEALTH_DRIFTED_TASK_EVENT_MISMATCH, HEALTH_DRIFTED_TIMER_MISMATCH, HEALTH_DRIFTED_SIDE_EFFECT_MISMATCH,
        HEALTH_DRIFTED_SIGNAL_CORRUPTION, HEALTH_DRIFTED_CHILD_LINKAGE_MISMATCH, HEALTH_TERMINAL_CONTRADICTORY_ACTIVITY,
        HEALTH_IRREPARABLE_OPERATOR_REQUIRED
    })

    with get_session() as session:
        q = select(WorkflowExecution).where(WorkflowExecution.status.not_in(list(TERMINAL_STATUSES)))
        if principal.role != "admin":
            q = q.where(WorkflowExecution.tenant_id == principal.tenant_id)
        
        rows = session.execute(
            q.order_by(WorkflowExecution.created_at.desc())
            .limit(limit).offset(offset)
        ).scalars().all()

        if not rows:
            return []

        execution_ids = [ex.id for ex in rows]
        tasks_by_exec = _batch_load_tasks(session, execution_ids)
        events_by_exec = _batch_load_events(session, execution_ids)
        se_by_exec = _batch_load_side_effects(session, execution_ids)
        timers_by_exec = _batch_load_timers(session, execution_ids)

        results = []
        for ex in rows:
            tasks = tasks_by_exec.get(ex.id, [])
            events = events_by_exec.get(ex.id, [])
            side_effects = se_by_exec.get(ex.id, [])
            timers = timers_by_exec.get(ex.id, [])

            state_view, latest_seq = _build_state_view_for_execution(session, ex, events)
            diag = _run_diagnosis(ex, tasks, side_effects, timers, state_view, latest_seq, events=events)

            if diag.health in _STUCK_HEALTH_SET:
                results.append(ExecutionSummary(
                    id=ex.id,
                    workflow_type=ex.workflow_type,
                    workflow_version=ex.workflow_version,
                    status=ex.status,
                    created_at=ex.created_at,
                    deadline_at=ex.deadline_at,
                    cancel_requested_at=ex.cancel_requested_at,
                    current_seq=ex.current_seq,
                    health=diag.health,
                    derived_state=diag.derived_state,
                    latest_checkpoint_seq=latest_seq,
                    is_replaying_from_checkpoint=(latest_seq > 0),
                ))

        return results


# ── GET /executions/{id} ──────────────────────────────────────────────────────

@app.get(
    "/executions/{execution_id}", 
    response_model=ExecutionDetail,
    tags=["Workflows"],
    summary="Get Execution Detail",
    description="Retrieves full historical details and state of a single workflow execution.",
    responses=STANDARD_RESPONSES,
)
def get_execution(
    execution_id: uuid.UUID,
    principal: Principal = Security(require_user),
):
    """Return enriched execution details with derived health + diagnosis."""
    with get_session() as session:
        q = select(WorkflowExecution).where(WorkflowExecution.id == execution_id)
        if principal.role != "admin":
            if principal.tenant_id is None:
                raise HTTPException(status_code=400, detail="X-Tenant-ID header is required for non-admin users")
            q = q.where(WorkflowExecution.tenant_id == principal.tenant_id)
        execution = session.execute(q).scalar_one_or_none()
        if execution is None:
            raise HTTPException(status_code=404, detail="Execution not found")

        events = session.execute(
            select(Event)
            .where(Event.execution_id == execution_id)
            .order_by(Event.seq.asc())
        ).scalars().all()

        tasks = session.execute(
            select(Task)
            .where(Task.execution_id == execution_id)
            .order_by(Task.created_at.asc())
        ).scalars().all()

        side_effects = _load_side_effects(session, execution_id)
        timers = _load_timers(session, execution_id)

        state_view, latest_seq = _build_state_view_for_execution(session, execution, list(events))
        diag = _run_diagnosis(execution, tasks, side_effects, timers, state_view, latest_seq, events=events)

        # ── Side-effect outbox drift detection ────────────────────────────────
        scheduled_keys = [
            f"{execution_id}:{e.seq}"
            for e in events
            if e.event_type == "SideEffectScheduled"
        ]
        drift = detect_side_effect_drift(
            [build_side_effect_snapshot(s) for s in side_effects],
            scheduled_keys,
        )
        drift_notes: list[str] = []
        if drift.orphaned_keys:
            drift_notes.append(
                f"SIDE_EFFECT_DRIFT: {len(drift.orphaned_keys)} orphaned outbox row(s) "
                f"with no matching event: {drift.orphaned_keys}"
            )
        if drift.missing_rows:
            drift_notes.append(
                f"SIDE_EFFECT_DRIFT: {len(drift.missing_rows)} SideEffectScheduled event(s) "
                f"with no outbox row: {drift.missing_rows}"
            )
        derived_state = diag.derived_state
        if drift_notes:
            derived_state = diag.derived_state + " | DRIFT: " + "; ".join(drift_notes)

        return ExecutionDetail(
            id=execution.id,
            workflow_type=execution.workflow_type,
            workflow_version=execution.workflow_version,
            status=execution.status,
            input=execution.input,
            current_seq=execution.current_seq,
            created_at=execution.created_at,
            updated_at=execution.updated_at,
            deadline_at=execution.deadline_at,
            cancel_requested_at=execution.cancel_requested_at,
            terminal_reason=execution.terminal_reason,
            result=next(
                (e.payload.get("result") for e in reversed(events) if e.event_type == "WorkflowCompleted"),
                None,
            ),
            events=[EventSchema.model_validate(e) for e in events],
            tasks=[TaskSchema.model_validate(t) for t in tasks],
            side_effects=[SideEffectSchema.model_validate(s) for s in side_effects],
            timers=[TimerSchema.model_validate(t) for t in timers],
            derived_state=derived_state,
            diagnosis=diag,
            patch_decisions=state_view.patch_decisions if state_view is not None else {},
            latest_checkpoint_seq=latest_seq,
            is_replaying_from_checkpoint=(latest_seq > 0),
        )


# ── POST /tasks/{task_id}/force-expire-lease ─────────────────────────────────

@app.post("/tasks/{task_id}/force-expire-lease", status_code=200)
def force_expire_lease(
    task_id: uuid.UUID,
    override: bool = Query(
        default=False,
        description=(
            "If true, force-expire even an active (non-expired) lease. "
            "This is a dangerous operation and is separately audited."
        ),
    ),
    principal: Principal = Security(require_admin),
):
    """
    Admin action: Force-expire the lease on a task.

    PHASE 6 TIGHTENED SEMANTICS:
    ────────────────────────────
    The action is gated by the execution's current diagnosis.

    Allowed without override:
      - Execution diagnosis is ACTION_REQUIRED   (lease expired, no side effect)
      - Execution diagnosis is RESUMABLE_RECLAIMABLE (lease expired, side effect present)

    Requires ?override=true:
      - Execution diagnosis is WAITING_ON_LEASE (lease is still valid)

    Always rejected:
      - Execution is terminal
      - Task is not in RUNNING status
      - Task has no claimed_by
    """
    now = datetime.now(timezone.utc)
    with get_session() as session:
        task = session.execute(
            select(Task).where(Task.id == task_id).with_for_update()
        ).scalar_one_or_none()

        if task is None:
            raise HTTPException(status_code=404, detail="Task not found")

        execution = session.get(WorkflowExecution, task.execution_id)
        if execution is None:
            raise HTTPException(status_code=404, detail="Execution not found for task")

        if task.status != "RUNNING":
            raise HTTPException(
                status_code=409,
                detail=f"Task is in status '{task.status}'; force-expire only applies to RUNNING tasks",
            )
        if task.claimed_by is None:
            raise HTTPException(
                status_code=409,
                detail="Task has no active lease (claimed_by is null); nothing to expire",
            )
        if execution.status in TERMINAL_STATUSES:
            raise HTTPException(
                status_code=409,
                detail=f"Execution is already terminal ({execution.status}); cannot modify its tasks",
            )

        tasks = session.execute(
            select(Task).where(Task.execution_id == execution.id)
        ).scalars().all()
        side_effects = _load_side_effects(session, execution.id)
        timers = _load_timers(session, execution.id)
        events = session.execute(
            select(Event).where(Event.execution_id == execution.id).order_by(Event.seq.asc())
        ).scalars().all()
        diag = _run_diagnosis(execution, tasks, side_effects, timers, None, events=events)
        health = diag.health

        if health == HEALTH_WAITING_ON_LEASE and not override:
            worker_is_dead = False
            worker = session.get(WorkerRegistry, task.claimed_by)
            if worker:
                liveness = get_worker_liveness(worker.last_heartbeat_at, now)
                if liveness == "DEAD":
                    worker_is_dead = True

            if not worker_is_dead:
                raise HTTPException(
                    status_code=409,
                    detail=(
                        "Execution diagnosis is WAITING_ON_LEASE — the lease is still active. "
                        "Force-expiring an active lease will interrupt the running worker. "
                        "If you are certain the worker is dead, retry with ?override=true. "
                        "That action is separately audited as AdminLeaseForceExpiredOverride."
                    ),
                )

        if health not in (
            HEALTH_ACTION_REQUIRED,
            HEALTH_RESUMABLE_RECLAIMABLE,
            HEALTH_WAITING_ON_LEASE,
        ):
            raise HTTPException(
                status_code=409,
                detail=(
                    f"Execution diagnosis is {health} — force-expire is not applicable "
                    f"in this state. Check /executions/{{id}} for current diagnosis."
                ),
            )

        old_claimed_by = task.claimed_by
        old_lease_expires_at = str(task.lease_expires_at)
        lease_was_active = health == HEALTH_WAITING_ON_LEASE
        action_type = "AdminLeaseForceExpiredOverride" if lease_was_active else "AdminLeaseForceExpired"

        from datetime import timedelta
        task.lease_expires_at = now - timedelta(seconds=1)  # type: ignore

        audit = AdminAuditEvent(
            id=uuid.uuid4(),
            execution_id=task.execution_id,
            task_id=task.id,
            action_type=action_type,
            operator=principal.identity,  # A4: record actor identity
            details={
                "task_id":              str(task.id),
                "old_claimed_by":       old_claimed_by,
                "old_lease_expires_at": old_lease_expires_at,
                "lease_was_active":     lease_was_active,
                "execution_health":     health,
                "override_used":        override,
            },
        )
        session.add(audit)

        return {
            "status":        "ok",
            "task_id":       str(task_id),
            "lease_expired": True,
            "action_type":   action_type,
            "audit_event_id": str(audit.id),
        }


# ── GET /admin/audit ──────────────────────────────────────────────────────────

@app.get("/admin/audit", response_model=list[AdminAuditEventSchema])
def list_audit_events(
    execution_id: uuid.UUID | None = Query(default=None),
    limit: int = Query(default=50, le=500),
    principal: Principal = Security(require_admin),
):
    """Return admin audit events, optionally filtered by execution."""
    with get_session() as session:
        q = select(AdminAuditEvent).order_by(AdminAuditEvent.created_at.desc()).limit(limit)
        if execution_id:
            q = q.where(AdminAuditEvent.execution_id == execution_id)
        rows = session.execute(q).scalars().all()
        return [AdminAuditEventSchema.model_validate(r) for r in rows]


# ── GET /admin/scheduler/summary ─────────────────────────────────────────────

@app.get("/admin/scheduler/summary")
def scheduler_summary(
    principal: Principal = Security(require_admin),
):
    """
    Fleet-level scheduler backlog summary.
    """
    with get_session() as session:
        return compute_scheduler_summary(session)


# ── GET /admin/workers ───────────────────────────────────────────────────────

@app.get("/admin/workers")
def list_workers(
    principal: Principal = Security(require_admin),
):
    """Return all registered workers with derived liveness state."""
    now = datetime.now(timezone.utc)
    with get_session() as session:
        rows = session.execute(select(WorkerRegistry)).scalars().all()
        results = []
        for w in rows:
            results.append({
                "worker_id": w.worker_id,
                "started_at": w.started_at.isoformat(),
                "last_heartbeat_at": w.last_heartbeat_at.isoformat(),
                "max_leased_slots": w.max_leased_slots,
                "liveness": get_worker_liveness(w.last_heartbeat_at, now)
            })
        return results


# ── GET /admin/reconciliation/summary ────────────────────────────────────────

@app.get("/admin/reconciliation/summary")
def reconciliation_summary(
    principal: Principal = Security(require_admin),
):
    """Return the most recent reconciliation run."""
    with get_session() as session:
        run = session.execute(
            select(ReconciliationRun).order_by(ReconciliationRun.started_at.desc()).limit(1)
        ).scalar_one_or_none()
        if run is None:
            return None
        return {
            "run_id": str(run.id),
            "started_at": run.started_at.isoformat(),
            "finished_at": run.finished_at.isoformat() if run.finished_at else None,
            "findings_count": run.findings_count,
            "auto_repairs_count": run.auto_repairs_count,
        }


# ── GET /admin/reconciliation/findings ───────────────────────────────────────

@app.get("/admin/reconciliation/findings")
def list_reconciliation_findings(
    limit: int = Query(default=100, le=1000),
    principal: Principal = Security(require_admin),
):
    """Return recent reconciliation findings."""
    with get_session() as session:
        rows = session.execute(
            select(ReconciliationFinding).order_by(ReconciliationFinding.created_at.desc()).limit(limit)
        ).scalars().all()
        results = []
        for r in rows:
            results.append({
                "id": str(r.id),
                "run_id": str(r.run_id),
                "finding_type": r.finding_type,
                "severity": r.severity,
                "action_taken": r.action_taken,
                "worker_id": r.worker_id,
                "execution_id": str(r.execution_id) if r.execution_id else None,
                "task_id": str(r.task_id) if r.task_id else None,
                "details": r.details,
                "created_at": r.created_at.isoformat(),
            })
        return results


# ── POST /admin/reconciliation/run ───────────────────────────────────────────

from pydantic import BaseModel
from typing import Literal
class ReconciliationRunRequest(BaseModel):
    mode: Literal["diagnose", "repair"] = "diagnose"
    limit: int = Query(default=100, ge=1, le=1000)
    execution_id: uuid.UUID | None = None

@app.post("/admin/reconciliation/run")
def run_reconciliation(
    req: ReconciliationRunRequest = None,
    principal: Principal = Security(require_admin)
):
    if req is None:
        req = ReconciliationRunRequest()
    """Run a targeted or global reconciliation sweep."""
    import logging
    logger = logging.getLogger("perpetua.api")
    logger.info(
        "AdminReconciliationTriggered",
        extra={"operator": principal.identity, "triggered_manually": True, "mode": req.mode},
    )

    with get_session() as session:
        result = run_reconciliation_sweep(
            session, 
            mode=req.mode, 
            limit=req.limit, 
            execution_id=req.execution_id
        )
        
        # Add an audit event
        audit = AdminAuditEvent(
            id=uuid.uuid4(),
            execution_id=req.execution_id,
            task_id=None,
            action_type="AdminReconciliationSweep",
            operator=principal.identity,
            details={
                "mode": req.mode,
                "limit": req.limit,
                "findings_count": result.get("findings_count", 0),
                "auto_repairs_count": result.get("auto_repairs_count", 0),
            },
        )
        session.add(audit)
        
        return {"status": "ok", "result": result}

# ── Operational Health / Info ──────────────────────────────────────────────────

@app.get("/health/live")
def health_live():
    """Liveness probe: returns 200 if the server is running."""
    return {"status": "alive"}


@app.get("/health/ready")
def health_ready():
    """Readiness probe: returns 200 if the server is ready to accept traffic and DB is connected."""
    from sqlalchemy import text
    try:
        with get_session() as session:
            session.execute(text("SELECT 1"))
        return {"status": "ready"}
    except Exception:
        raise HTTPException(status_code=503, detail="Database unavailable")


@app.get("/version")
def version_info():
    """Return build / version info."""
    return {
        "version": _PERPETUA_VERSION,
        "name": "Perpetua Engine",
    }

