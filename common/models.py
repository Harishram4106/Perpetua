"""ORM models for all five tables in the perpetua schema."""
import uuid

from sqlalchemy import (
    Column, DateTime, ForeignKey, Integer, Text, UniqueConstraint, func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


# ── SaaS Identity & Organizations ──────────────────────────────────────────────

class User(Base):
    __tablename__ = "users"
    id            = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    email         = Column(Text, nullable=False, unique=True, index=True)
    password_hash = Column(Text, nullable=False)
    is_verified   = Column(Integer, nullable=False, default=0) # 0 = false, 1 = true
    created_at    = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at    = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    memberships = relationship("OrganizationMember", back_populates="user", cascade="all, delete-orphan")


class Organization(Base):
    __tablename__ = "organizations"
    id         = Column(Text, primary_key=True) # e.g. org_xyz123
    name       = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    members  = relationship("OrganizationMember", back_populates="organization", cascade="all, delete-orphan")
    api_keys = relationship("APIKey", back_populates="organization", cascade="all, delete-orphan")


class OrganizationMember(Base):
    __tablename__ = "organization_members"
    id              = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(Text, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id         = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    role            = Column(Text, nullable=False, default="developer") # owner, admin, developer, readonly
    created_at      = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    organization = relationship("Organization", back_populates="members")
    user         = relationship("User", back_populates="memberships")

    __table_args__ = (UniqueConstraint("organization_id", "user_id", name="uq_org_member"),)


class APIKey(Base):
    __tablename__ = "api_keys"
    id              = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(Text, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    key_hash        = Column(Text, nullable=False, unique=True)
    name            = Column(Text, nullable=False)
    scopes          = Column(JSONB, nullable=False, default=list)
    created_at      = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    last_used_at    = Column(DateTime(timezone=True), nullable=True)
    expires_at      = Column(DateTime(timezone=True), nullable=True)

    organization = relationship("Organization", back_populates="api_keys")

class BillingSubscription(Base):
    __tablename__ = "billing_subscriptions"
    organization_id = Column(Text, ForeignKey("organizations.id", ondelete="CASCADE"), primary_key=True)
    stripe_customer_id = Column(Text, unique=True, nullable=True)
    stripe_subscription_id = Column(Text, unique=True, nullable=True)
    plan_tier = Column(Text, default="free", nullable=False) # free, pro, enterprise
    status = Column(Text, default="active", nullable=False)
    current_period_end = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    organization = relationship("Organization")

class OrganizationQuota(Base):
    __tablename__ = "organization_quotas"
    organization_id = Column(Text, ForeignKey("organizations.id", ondelete="CASCADE"), primary_key=True)
    executions_count = Column(Integer, default=0, nullable=False)
    executions_limit = Column(Integer, default=100, nullable=False)
    reset_at = Column(DateTime(timezone=True), nullable=False)

    organization = relationship("Organization")


# ── Engine Models ──────────────────────────────────────────────────────────────

class ExecutionCheckpoint(Base):
    """
    Durable snapshot of an execution's replay state at a given sequence number.
    Replay will load the most recent checkpoint and apply only subsequent events.
    """
    __tablename__ = "execution_checkpoints"

    id             = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    execution_id   = Column(UUID(as_uuid=True), ForeignKey("workflow_executions.id"), nullable=False, index=True)
    checkpoint_seq = Column(Integer, nullable=False)
    state_snapshot = Column(JSONB, nullable=False)
    created_at     = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    execution = relationship("WorkflowExecution", back_populates="checkpoints")


class WorkflowExecution(Base):
    __tablename__ = "workflow_executions"

    id            = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    workflow_type = Column(Text, nullable=False)
    workflow_version = Column(Text, nullable=False, default="1")
    status        : Mapped[str] = mapped_column(Text, nullable=False, default="RUNNING")
    input         = Column(JSONB, nullable=False, default=dict)
    current_seq   = Column(Integer, nullable=False, default=0)
    deadline_at   = Column(DateTime(timezone=True), nullable=True)
    cancel_requested_at = Column(DateTime(timezone=True), nullable=True)
    terminal_reason = Column(Text, nullable=True)
    
    # Child Workflow linkage
    parent_execution_id = Column(UUID(as_uuid=True), ForeignKey("workflow_executions.id"), nullable=True, index=True)
    parent_logical_step = Column(Integer, nullable=True)

    # Ownership / Tenant isolation
    tenant_id = Column(Text, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=True, index=True)
    owner_subject = Column(Text, nullable=True)

    created_at    = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at    = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    events = relationship("Event", back_populates="execution", order_by="Event.seq")
    tasks  = relationship("Task", back_populates="execution")
    checkpoints = relationship("ExecutionCheckpoint", back_populates="execution", order_by="ExecutionCheckpoint.checkpoint_seq.desc()")


class Event(Base):
    __tablename__ = "events"
    __table_args__ = (UniqueConstraint("execution_id", "seq", name="uq_events_execution_seq"),)

    id           = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    execution_id = Column(UUID(as_uuid=True), ForeignKey("workflow_executions.id"), nullable=True, index=True)  # None for global actions
    seq          = Column(Integer, nullable=False)
    event_type   = Column(Text, nullable=False)
    payload      = Column(JSONB, nullable=False, default=dict)
    created_at   = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    execution = relationship("WorkflowExecution", back_populates="events")


class Task(Base):
    __tablename__ = "tasks"

    id               = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    execution_id     = Column(UUID(as_uuid=True), ForeignKey("workflow_executions.id"), nullable=False, index=True)
    task_type        = Column(Text, nullable=False)   # WORKFLOW_TASK | ACTIVITY_TASK
    status           : Mapped[str] = mapped_column(Text, nullable=False, default="PENDING")
    claimed_by       = Column(Text, nullable=True)
    claimed_at       = Column(DateTime(timezone=True), nullable=True)
    lease_expires_at = Column(DateTime(timezone=True), nullable=True)
    last_heartbeat_at = Column(DateTime(timezone=True), nullable=True)
    available_at     = Column(DateTime(timezone=True), nullable=True)
    attempt          = Column(Integer, nullable=False, default=0)
    # For ACTIVITY_TASK rows only: the seq of the ActivityScheduled event
    # this task was created for. Lets a worker derive a stable idempotency
    # key (execution_id + related_seq) without re-deriving index-matching.
    related_seq      = Column(Integer, nullable=True)
    created_at       = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    execution = relationship("WorkflowExecution", back_populates="tasks")


class Timer(Base):
    """Table exists for schema stability; no logic in Phase 1."""
    __tablename__ = "timers"

    id           = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    execution_id = Column(UUID(as_uuid=True), ForeignKey("workflow_executions.id"), nullable=True, index=True)  # None for global actions
    fire_at      = Column(DateTime(timezone=True), nullable=False)
    status       : Mapped[str] = mapped_column(Text, nullable=False, default="PENDING")

    execution = relationship("WorkflowExecution")


class SideEffectCounter(Base):
    """Single-row table used to prove exactly-once activity execution in later phases."""
    __tablename__ = "side_effect_counter"

    id    = Column(Integer, primary_key=True)
    count = Column(Integer, nullable=False, default=0)


class SideEffect(Base):
    """
    Durable, idempotency-keyed outbox record for a workflow side-effect intent.

    Identity / replay:
      `idempotency_key` = "{execution_id}:{event_seq}" — globally unique per
      logical side effect scheduled in the event log.  The UNIQUE constraint
      prevents duplicate rows even under concurrent scheduler retries.

    Lease / reclaim:
      `claimed_by` records which worker owns the current lease so a late
      completion can detect it was reclaimed and must not write outcome.
      `lease_expires_at` gates reclaim eligibility.

    Retry policy:
      `max_attempts` is stored per-row so future per-workflow-definition
      configuration can override the system default.
    """
    __tablename__ = "side_effects"
    __table_args__ = (UniqueConstraint("idempotency_key", name="uq_side_effects_idempotency_key"),)

    id               = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    idempotency_key  = Column(Text, nullable=False)
    execution_id     = Column(UUID(as_uuid=True), ForeignKey("workflow_executions.id"), nullable=True, index=True)
    status           : Mapped[str] = mapped_column(Text, nullable=False, default="PENDING")
    target           = Column(Text, nullable=False)
    payload          = Column(JSONB, nullable=False, default=dict)
    result           = Column(JSONB, nullable=True)
    attempt          = Column(Integer, nullable=False, default=0)
    max_attempts     = Column(Integer, nullable=False, default=3)
    last_error       = Column(Text, nullable=True)
    claimed_by       = Column(Text, nullable=True)
    lease_expires_at = Column(DateTime(timezone=True), nullable=True)
    created_at       = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)



class AdminAuditEvent(Base):
    """
    Durable audit record for every admin repair action.
    Kept separate from the engine event log so admin actions do not pollute
    the deterministic workflow event stream.
    """
    __tablename__ = "admin_audit_events"

    id           = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    execution_id = Column(UUID(as_uuid=True), ForeignKey("workflow_executions.id"), nullable=True, index=True)  # None for global actions
    task_id      = Column(UUID(as_uuid=True), nullable=True)  # None for execution-level actions
    action_type  = Column(Text, nullable=False)  # e.g. "AdminLeaseForceExpired"
    operator     = Column(Text, nullable=True)    # reserved for future auth integration
    details      = Column(JSONB, nullable=False, default=dict)
    created_at   = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class WorkerRegistry(Base):
    """
    Durable record of worker liveness.
    Workers register on startup and heartbeat periodically.
    """
    __tablename__ = "worker_registry"

    worker_id         = Column(Text, primary_key=True)
    started_at        = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    last_heartbeat_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    max_leased_slots  = Column(Integer, nullable=False, default=10)


class ReconciliationRun(Base):
    """
    Durable record of an executed auto-repair sweep.
    """
    __tablename__ = "reconciliation_runs"

    id                 = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    started_at         = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    finished_at        = Column(DateTime(timezone=True), nullable=True)
    findings_count     = Column(Integer, nullable=False, default=0)
    auto_repairs_count = Column(Integer, nullable=False, default=0)

    findings = relationship("ReconciliationFinding", back_populates="run", cascade="all, delete-orphan")


class ReconciliationFinding(Base):
    """
    A specific issue or inconsistency found during a reconciliation sweep.
    """
    __tablename__ = "reconciliation_findings"

    id           = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    run_id       = Column(UUID(as_uuid=True), ForeignKey("reconciliation_runs.id"), nullable=False, index=True)
    finding_type = Column(Text, nullable=False) # DEAD_WORKER, ORPHANED_LEASE, LEFTOVER_TASK, STUCK_EXECUTION, CONTRADICTORY_RESUMABLE_STATE
    severity     = Column(Text, nullable=False) # INFO, WARNING, CRITICAL
    action_taken = Column(Text, nullable=False) # AUTO_EXPIRED_LEASE, AUTO_CANCELLED_TASK, OPERATOR_REQUIRED
    
    worker_id    = Column(Text, nullable=True)
    execution_id = Column(UUID(as_uuid=True), nullable=True)
    task_id      = Column(UUID(as_uuid=True), nullable=True)
    
    details      = Column(JSONB, nullable=False, default=dict)
    created_at   = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    run = relationship("ReconciliationRun", back_populates="findings")

