"""Pydantic v2 schemas for API request/response serialization."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict

# Re-export so importers only need common.schemas


# ── Request ──────────────────────────────────────────────────────────────────

class ErrorModel(BaseModel):
    detail: str

STANDARD_RESPONSES = {
    400: {"description": "Bad Request", "model": ErrorModel},
    401: {"description": "Unauthorized", "model": ErrorModel},
    403: {"description": "Forbidden", "model": ErrorModel},
    404: {"description": "Not Found", "model": ErrorModel},
    409: {"description": "Conflict", "model": ErrorModel},
    429: {"description": "Too Many Requests", "model": ErrorModel},
}

class StartWorkflowRequest(BaseModel):
    workflow_type: str = "order_demo"
    workflow_version: str | None = None
    input: dict[str, Any] = {}
    timeout_seconds: int | None = None
    execution_id: uuid.UUID | None | None = None

class SignalRequest(BaseModel):
    signal_name: str
    payload: dict[str, Any] = {}
    idempotency_key: str | None = None

# ── Response ─────────────────────────────────────────────────────────────────

class StartWorkflowResponse(BaseModel):
    id: uuid.UUID
    workflow_version: str


class EventSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id:           uuid.UUID
    seq:          int
    event_type:   str
    payload:      dict[str, Any]
    created_at:   datetime


class TaskSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id:               uuid.UUID
    task_type:        str
    status:           str
    attempt:          int
    related_seq:      int | None
    claimed_by:       str | None
    claimed_at:       datetime | None
    lease_expires_at: datetime | None
    last_heartbeat_at: datetime | None
    available_at:     datetime | None
    created_at:       datetime


class SideEffectSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id:               uuid.UUID
    idempotency_key:  str
    status:           str
    target:           str
    payload:          dict[str, Any]
    result:           dict[str, Any] | None
    attempt:          int
    last_error:       str | None
    lease_expires_at: datetime | None
    created_at:       datetime


class TimerSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id:      uuid.UUID
    fire_at: datetime
    status:  str       # PENDING | FIRED


class DiagnosisSchema(BaseModel):
    """Derived operational diagnosis for an execution."""
    health: str                       # TERMINAL | WAITING_ON_LEASE | ACTION_REQUIRED | …
    derived_state: str                # human-readable explanation sentence
    derived_reason: str               # short machine-readable code
    admin_actions: list[str]          # names of currently eligible admin actions
    affected_task_id: uuid.UUID | None = None
    severity: str = "INFO"            # INFO | WARNING | CRITICAL
    repairability: str = "IRREPARABLE" # AUTO_REPAIRABLE | SAFE_REQUEUEABLE | OPERATOR_REQUIRED | IRREPARABLE


class AdminAuditEventSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id:           uuid.UUID
    execution_id: uuid.UUID | None
    task_id:      uuid.UUID | None
    action_type:  str
    operator:     str | None
    details:      dict[str, Any]
    created_at:   datetime



class LightweightExecutionSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id:            uuid.UUID
    workflow_type: str
    workflow_version: str
    status:        str
    created_at:    datetime
    deadline_at:   datetime | None = None
    cancel_requested_at: datetime | None = None
    terminal_reason: str | None = None
    current_seq:   int
    tenant_id:     str | None = None


class ExecutionSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id:            uuid.UUID
    workflow_type: str
    workflow_version: str
    status:        str
    created_at:    datetime
    deadline_at:   datetime | None = None
    cancel_requested_at: datetime | None = None
    terminal_reason: str | None = None
    # Phase 5 additions
    health: str | None = None
    derived_state: str | None = None
    # Phase 12 additions
    latest_checkpoint_seq: int = 0
    is_replaying_from_checkpoint: bool = False


class ExecutionDetail(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id:            uuid.UUID
    workflow_type: str
    workflow_version: str
    status:        str
    input:         dict[str, Any]
    current_seq:   int
    created_at:    datetime
    updated_at:    datetime
    deadline_at:   datetime | None = None
    cancel_requested_at: datetime | None = None
    terminal_reason: str | None = None
    result:        Any | None = None
    events:        list[EventSchema]
    tasks:         list[TaskSchema]
    side_effects:  list[SideEffectSchema]
    timers:        list[TimerSchema] = []
    # Phase 5 additions
    derived_state: str | None = None
    diagnosis:     DiagnosisSchema | None = None
    # Phase 12 additions
    patch_decisions: dict[str, bool] = {}
    latest_checkpoint_seq: int = 0
    is_replaying_from_checkpoint: bool = False
