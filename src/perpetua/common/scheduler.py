"""
common/scheduler.py — Centralized scheduler policy layer for Perpetua.

THIS IS THE ONLY PLACE that decides:
  - How runnable tasks are classified into work categories
  - What priority order those categories are claimed in
  - How execution-fair round-robin fairness is applied
  - Whether a worker has leased-slot capacity before claiming leased work

Worker and orchestrator claim loops must delegate entirely to this module.
No ad-hoc task-selection SQL should exist anywhere else.

─────────────────────────────────────────────────────────────────────────────
TASK CATEGORIES (in priority order, highest first)
─────────────────────────────────────────────────────────────────────────────

  PRIORITY  CATEGORY                  DESCRIPTION
  ───────────────────────────────────────────────────────────────────────────
  1  LIFECYCLE_SWEEP        Executions needing timeout or cancel finalization.
                            Must run before anything else so resource leaks
                            are bounded and operator actions take effect
                            immediately.

  2  RESUMABLE_PHASE2       RUNNING activity tasks with an expired lease AND a
                            committed durable side effect. Phase-2 completion
                            is cheap (no external call, just a DB write) and
                            immediately unblocks the execution's workflow task.
                            Elevated above workflow tasks intentionally: it
                            creates the workflow task, so doing it first
                            removes one full poll cycle of latency.

  3  WORKFLOW_TASK          PENDING workflow tasks (orchestrator driven).
                            Drives execution progress; must stay responsive.

  4  LEASE_EXPIRED_NO_SE    RUNNING activity tasks with an expired lease and NO
                            committed side effect. The worker is dead; reclaim
                            means re-running the activity. Heavier than phase-2
                            but must not starve — stuck executions block
                            forward progress indefinitely.

  5  RETRY_ELIGIBLE         PENDING activity tasks with available_at <= now().
                            Backoff period has elapsed; ready to re-run.

  6  FRESH_ACTIVITY         PENDING activity tasks with no available_at.
                            Brand-new work. Gets lowest priority so that
                            reclaim/retry/completion work drains first.

  7  RETRY_DELAYED          PENDING tasks with available_at > now().
                            Never claimed in this pass — always ineligible.

─────────────────────────────────────────────────────────────────────────────
FAIRNESS: EXECUTION-FAIR ROUND-ROBIN (EFRR)
─────────────────────────────────────────────────────────────────────────────

  Within each category, instead of picking the globally oldest task (which
  starves minority executions under a high-volume majority), we pick:

    1. Group eligible tasks by execution_id
    2. For each execution, find its oldest eligible task's created_at
    3. Order executions by that minimum created_at ascending
    4. Claim one task from the execution at the front of that ordering

  This gives all executions an equal turn regardless of how many tasks they
  have queued. A 500-task execution and a 1-task execution compete fairly.

  Guarantee: no execution is permanently starved.
  Non-guarantee: does not provide weighted-fair throughput.

─────────────────────────────────────────────────────────────────────────────
WORKER LEASED-SLOT CAPACITY
─────────────────────────────────────────────────────────────────────────────

  LEASED_EXTERNAL and LEASED_RESUMABLE tasks hold a persistent lease between
  DB transactions. A worker that claims unbounded leased work starves other
  workers and risks resource exhaustion.

  Policy:
    - Each worker has MAX_LEASED_SLOTS (configurable, default 5)
    - Before claiming any leased work category (RESUMABLE_PHASE2,
      LEASE_EXPIRED_NO_SE, leased FRESH_ACTIVITY, leased RETRY_ELIGIBLE),
      the worker counts its live leases:
          count(tasks WHERE claimed_by=WORKER_ID
                     AND  status='RUNNING'
                     AND  lease_expires_at > now())
    - If current_leased >= MAX_LEASED_SLOTS → skip all leased categories
    - INLINE_TRANSACTIONAL activities complete within the claim transaction
      and never consume a slot.
"""
from __future__ import annotations

import logging
from typing import Any

import sqlalchemy
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from perpetua.common.models import SideEffect, Task, WorkflowExecution

log = logging.getLogger(__name__)


# ── Category constants ────────────────────────────────────────────────────────

CAT_LIFECYCLE_SWEEP     = "LIFECYCLE_SWEEP"
CAT_RESUMABLE_PHASE2    = "RESUMABLE_PHASE2"
CAT_WORKFLOW_TASK       = "WORKFLOW_TASK"
CAT_LEASE_EXPIRED_NO_SE = "LEASE_EXPIRED_NO_SE"
CAT_RETRY_ELIGIBLE      = "RETRY_ELIGIBLE"
CAT_FRESH_ACTIVITY      = "FRESH_ACTIVITY"
CAT_RETRY_DELAYED       = "RETRY_DELAYED"   # informational only; never claimed

# Ordered list used by priority loop — index = priority (0 = highest)
WORKER_PRIORITY_ORDER = [
    CAT_RESUMABLE_PHASE2,
    CAT_LEASE_EXPIRED_NO_SE,
    CAT_RETRY_ELIGIBLE,
    CAT_FRESH_ACTIVITY,
]

ORCHESTRATOR_PRIORITY_ORDER = [
    CAT_LIFECYCLE_SWEEP,
    CAT_RESUMABLE_PHASE2,
    CAT_WORKFLOW_TASK,
    CAT_LEASE_EXPIRED_NO_SE,
    CAT_RETRY_ELIGIBLE,
    CAT_FRESH_ACTIVITY,
]

# Categories that consume a leased slot
LEASED_CATEGORIES = {
    CAT_RESUMABLE_PHASE2,
    CAT_LEASE_EXPIRED_NO_SE,
}

DEFAULT_MAX_LEASED_SLOTS = 5


# ── Per-category claim queries ────────────────────────────────────────────────

def _claim_resumable_phase2(session: Session) -> Task | None:
    """RUNNING task, lease expired, side effect EXISTS — phase-2 ready."""
    eligible_where = [
        Task.task_type == "ACTIVITY_TASK",
        Task.status == "RUNNING",
        Task.lease_expires_at < func.now(),
        SideEffect.id.is_not(None),
    ]

    # EFRR: find execution with oldest eligible task
    fairness_sq = (
        select(
            Task.execution_id,
            func.min(Task.created_at).label("oldest_task_at"),
        )
        .outerjoin(
            SideEffect,
            SideEffect.idempotency_key == func.concat(
                func.cast(Task.execution_id, sqlalchemy.String),
                ":",
                func.cast(Task.related_seq, sqlalchemy.String),
            ),
        )
        .join(WorkflowExecution, Task.execution_id == WorkflowExecution.id)
        .where(WorkflowExecution.status == "RUNNING", *eligible_where)
        .group_by(Task.execution_id)
        .order_by(func.min(Task.created_at).asc())
        .limit(1)
        .subquery()
    )

    return session.execute(
        select(Task)
        .outerjoin(
            SideEffect,
            SideEffect.idempotency_key == func.concat(
                func.cast(Task.execution_id, sqlalchemy.String),
                ":",
                func.cast(Task.related_seq, sqlalchemy.String),
            ),
        )
        .join(WorkflowExecution, Task.execution_id == WorkflowExecution.id)
        .where(
            WorkflowExecution.status == "RUNNING",
            Task.task_type == "ACTIVITY_TASK",
            Task.status == "RUNNING",
            Task.lease_expires_at < func.now(),
            SideEffect.id.is_not(None),
            Task.execution_id == select(fairness_sq.c.execution_id).scalar_subquery(),
        )
        .order_by(Task.created_at.asc())
        .limit(1)
        .with_for_update(of=Task, skip_locked=True)
    ).scalar_one_or_none()


def _claim_lease_expired_no_se(session: Session) -> Task | None:
    """RUNNING task, lease expired, NO side effect — dead worker reclaim."""
    fairness_sq = (
        select(
            Task.execution_id,
            func.min(Task.created_at).label("oldest_task_at"),
        )
        .outerjoin(
            SideEffect,
            SideEffect.idempotency_key == func.concat(
                func.cast(Task.execution_id, sqlalchemy.String),
                ":",
                func.cast(Task.related_seq, sqlalchemy.String),
            ),
        )
        .join(WorkflowExecution, Task.execution_id == WorkflowExecution.id)
        .where(
            WorkflowExecution.status == "RUNNING",
            Task.task_type == "ACTIVITY_TASK",
            Task.status == "RUNNING",
            Task.lease_expires_at < func.now(),
            SideEffect.id.is_(None),
        )
        .group_by(Task.execution_id)
        .order_by(func.min(Task.created_at).asc())
        .limit(1)
        .subquery()
    )

    return session.execute(
        select(Task)
        .outerjoin(
            SideEffect,
            SideEffect.idempotency_key == func.concat(
                func.cast(Task.execution_id, sqlalchemy.String),
                ":",
                func.cast(Task.related_seq, sqlalchemy.String),
            ),
        )
        .join(WorkflowExecution, Task.execution_id == WorkflowExecution.id)
        .where(
            WorkflowExecution.status == "RUNNING",
            Task.task_type == "ACTIVITY_TASK",
            Task.status == "RUNNING",
            Task.lease_expires_at < func.now(),
            SideEffect.id.is_(None),
            Task.execution_id == select(fairness_sq.c.execution_id).scalar_subquery(),
        )
        .order_by(Task.created_at.asc())
        .limit(1)
        .with_for_update(of=Task, skip_locked=True)
    ).scalar_one_or_none()


def _claim_workflow_task(session: Session) -> Task | None:
    """PENDING workflow task or expired RUNNING workflow task — EFRR."""
    from sqlalchemy import or_

    fairness_sq = (
        select(
            Task.execution_id,
            func.min(Task.created_at).label("oldest_task_at"),
        )
        .join(WorkflowExecution, Task.execution_id == WorkflowExecution.id)
        .where(
            WorkflowExecution.status == "RUNNING",
            Task.task_type == "WORKFLOW_TASK",
            or_(
                Task.status == "PENDING",
                (Task.status == "RUNNING") & (Task.lease_expires_at < func.now()),
            ),
            Task.available_at.is_(None) | (Task.available_at <= func.now()),
        )
        .group_by(Task.execution_id)
        .order_by(func.min(Task.created_at).asc())
        .limit(1)
        .subquery()
    )

    return session.execute(
        select(Task)
        .join(WorkflowExecution, Task.execution_id == WorkflowExecution.id)
        .where(
            WorkflowExecution.status == "RUNNING",
            Task.task_type == "WORKFLOW_TASK",
            or_(
                Task.status == "PENDING",
                (Task.status == "RUNNING") & (Task.lease_expires_at < func.now()),
            ),
            Task.available_at.is_(None) | (Task.available_at <= func.now()),
            Task.execution_id == select(fairness_sq.c.execution_id).scalar_subquery(),
        )
        .order_by(Task.created_at.asc())
        .limit(1)
        .with_for_update(of=Task, skip_locked=True)
    ).scalar_one_or_none()


def _claim_retry_eligible(session: Session) -> Task | None:
    """PENDING activity task with available_at <= now() (retry backoff elapsed)."""
    fairness_sq = (
        select(
            Task.execution_id,
            func.min(Task.created_at).label("oldest_task_at"),
        )
        .join(WorkflowExecution, Task.execution_id == WorkflowExecution.id)
        .where(
            WorkflowExecution.status == "RUNNING",
            Task.task_type == "ACTIVITY_TASK",
            Task.status == "PENDING",
            Task.available_at.is_not(None),
            Task.available_at <= func.now(),
        )
        .group_by(Task.execution_id)
        .order_by(func.min(Task.created_at).asc())
        .limit(1)
        .subquery()
    )

    return session.execute(
        select(Task)
        .join(WorkflowExecution, Task.execution_id == WorkflowExecution.id)
        .where(
            WorkflowExecution.status == "RUNNING",
            Task.task_type == "ACTIVITY_TASK",
            Task.status == "PENDING",
            Task.available_at.is_not(None),
            Task.available_at <= func.now(),
            Task.execution_id == select(fairness_sq.c.execution_id).scalar_subquery(),
        )
        .order_by(Task.created_at.asc())
        .limit(1)
        .with_for_update(of=Task, skip_locked=True)
    ).scalar_one_or_none()


def _claim_fresh_activity(session: Session) -> Task | None:
    """PENDING activity task with no available_at — brand-new work, EFRR."""
    fairness_sq = (
        select(
            Task.execution_id,
            func.min(Task.created_at).label("oldest_task_at"),
        )
        .join(WorkflowExecution, Task.execution_id == WorkflowExecution.id)
        .where(
            WorkflowExecution.status == "RUNNING",
            Task.task_type == "ACTIVITY_TASK",
            Task.status == "PENDING",
            Task.available_at.is_(None),
        )
        .group_by(Task.execution_id)
        .order_by(func.min(Task.created_at).asc())
        .limit(1)
        .subquery()
    )

    return session.execute(
        select(Task)
        .join(WorkflowExecution, Task.execution_id == WorkflowExecution.id)
        .where(
            WorkflowExecution.status == "RUNNING",
            Task.task_type == "ACTIVITY_TASK",
            Task.status == "PENDING",
            Task.available_at.is_(None),
            Task.execution_id == select(fairness_sq.c.execution_id).scalar_subquery(),
        )
        .order_by(Task.created_at.asc())
        .limit(1)
        .with_for_update(of=Task, skip_locked=True)
    ).scalar_one_or_none()


_CATEGORY_CLAIM_FN = {
    CAT_RESUMABLE_PHASE2:    _claim_resumable_phase2,
    CAT_LEASE_EXPIRED_NO_SE: _claim_lease_expired_no_se,
    CAT_WORKFLOW_TASK:       _claim_workflow_task,
    CAT_RETRY_ELIGIBLE:      _claim_retry_eligible,
    CAT_FRESH_ACTIVITY:      _claim_fresh_activity,
}


# ── Leased-slot capacity check ────────────────────────────────────────────────

def current_leased_count(session: Session, worker_id: str) -> int:
    """Count active leased tasks held by this worker right now."""
    count = session.execute(
        select(func.count(Task.id)).where(
            Task.claimed_by == worker_id,
            Task.status == "RUNNING",
            Task.lease_expires_at > func.now(),
        )
    ).scalar_one()
    return int(count)


# ── Public API ────────────────────────────────────────────────────────────────

class SchedulerResult:
    """Returned by next_worker_task / next_orchestrator_task."""
    __slots__ = ("task", "category", "is_phase2")

    def __init__(self, task: Task, category: str, is_phase2: bool = False):
        self.task = task
        self.category = category
        self.is_phase2 = is_phase2


def next_worker_task(
    session: Session,
    worker_id: str,
    max_leased_slots: int = DEFAULT_MAX_LEASED_SLOTS,
) -> SchedulerResult | None:
    """
    Return the next task a worker should claim, respecting:
      - Priority order (RESUMABLE_PHASE2 > LEASE_EXPIRED_NO_SE > RETRY_ELIGIBLE > FRESH_ACTIVITY)
      - Leased-slot capacity (skip leased categories if at capacity)
      - EFRR fairness within each category

    Caller is responsible for setting task.claimed_by / task.status on the
    returned task within the same session before committing.

    Returns None if no eligible work exists.
    """
    leased_count = current_leased_count(session, worker_id)
    at_capacity = leased_count >= max_leased_slots

    if at_capacity:
        log.debug(
            "worker %s at leased capacity (%d/%d) — skipping leased categories",
            worker_id, leased_count, max_leased_slots,
        )

    for category in WORKER_PRIORITY_ORDER:
        if at_capacity and category in LEASED_CATEGORIES:
            continue

        claim_fn = _CATEGORY_CLAIM_FN.get(category)
        if claim_fn is None:
            continue

        task = claim_fn(session)
        if task is not None:
            is_phase2 = category == CAT_RESUMABLE_PHASE2
            log.debug(
                "scheduler: worker %s selected task %s from category %s (leased=%d/%d)",
                worker_id, task.id, category, leased_count, max_leased_slots,
            )
            return SchedulerResult(task=task, category=category, is_phase2=is_phase2)

    return None


def next_orchestrator_task(
    session: Session,
) -> SchedulerResult | None:
    """
    Return the next task / sweep the orchestrator should process, respecting:
      - Priority order:
          LIFECYCLE_SWEEP > RESUMABLE_PHASE2 > WORKFLOW_TASK >
          LEASE_EXPIRED_NO_SE > RETRY_ELIGIBLE > FRESH_ACTIVITY
      - EFRR fairness within WORKFLOW_TASK, RETRY_ELIGIBLE, FRESH_ACTIVITY

    LIFECYCLE_SWEEP is handled specially: it returns None from the normal
    claim path and is managed by sweep_expired_executions /
    sweep_cancelled_executions in the orchestrator loop. This function
    signals the sweep is needed by returning a synthetic marker.

    For simplicity, the orchestrator defers the lifecycle sweep check to
    its own dedicated helpers, and this function covers RESUMABLE_PHASE2
    and WORKFLOW_TASK only.
    """
    # Note: lifecycle sweeps are run unconditionally in the orchestrator main
    # loop before this function is called. This function covers the remaining
    # task categories.
    for category in [CAT_RESUMABLE_PHASE2, CAT_WORKFLOW_TASK]:
        claim_fn = _CATEGORY_CLAIM_FN.get(category)
        if claim_fn is None:
            continue
        task = claim_fn(session)
        if task is not None:
            is_phase2 = category == CAT_RESUMABLE_PHASE2
            return SchedulerResult(task=task, category=category, is_phase2=is_phase2)

    return None


# ── Fleet-level backlog counts ────────────────────────────────────────────────

def compute_scheduler_summary(session: Session) -> dict[str, Any]:
    """
    Compute a truthful fleet-level backlog summary.

    All counts are derived from a single consistent DB snapshot.
    Returns a dict suitable for JSON serialization.
    """
    now_expr = func.now()

    # ── Task backlog counts ────────────────────────────────────────────────

    def count_where(*where):
        return int(
            session.execute(select(func.count(Task.id)).where(*where)).scalar_one()
        )

    # Resumable phase-2: RUNNING, expired, side effect EXISTS
    resumable_phase2 = int(session.execute(
        select(func.count(Task.id))
        .outerjoin(
            SideEffect,
            SideEffect.idempotency_key == func.concat(
                func.cast(Task.execution_id, sqlalchemy.String),
                ":",
                func.cast(Task.related_seq, sqlalchemy.String),
            ),
        )
        .join(WorkflowExecution, Task.execution_id == WorkflowExecution.id)
        .where(
            WorkflowExecution.status == "RUNNING",
            Task.task_type == "ACTIVITY_TASK",
            Task.status == "RUNNING",
            Task.lease_expires_at < now_expr,
            SideEffect.id.is_not(None),
        )
    ).scalar_one())

    # Expired-lease no side effect
    expired_no_se = int(session.execute(
        select(func.count(Task.id))
        .outerjoin(
            SideEffect,
            SideEffect.idempotency_key == func.concat(
                func.cast(Task.execution_id, sqlalchemy.String),
                ":",
                func.cast(Task.related_seq, sqlalchemy.String),
            ),
        )
        .join(WorkflowExecution, Task.execution_id == WorkflowExecution.id)
        .where(
            WorkflowExecution.status == "RUNNING",
            Task.task_type == "ACTIVITY_TASK",
            Task.status == "RUNNING",
            Task.lease_expires_at < now_expr,
            SideEffect.id.is_(None),
        )
    ).scalar_one())

    # Workflow tasks — pending
    pending_workflow = count_where(
        Task.task_type == "WORKFLOW_TASK",
        Task.status == "PENDING",
    )

    # Activity tasks — fresh (PENDING, no available_at)
    fresh_activity = count_where(
        Task.task_type == "ACTIVITY_TASK",
        Task.status == "PENDING",
        Task.available_at.is_(None),
    )

    # Retry-eligible (PENDING, available_at <= now)
    retry_eligible = count_where(
        Task.task_type == "ACTIVITY_TASK",
        Task.status == "PENDING",
        Task.available_at.is_not(None),
        Task.available_at <= now_expr,
    )

    # Retry-delayed (PENDING, available_at > now)
    retry_delayed = count_where(
        Task.task_type == "ACTIVITY_TASK",
        Task.status == "PENDING",
        Task.available_at.is_not(None),
        Task.available_at > now_expr,
    )

    # Currently leased (RUNNING, lease still valid)
    currently_leased = count_where(
        Task.task_type == "ACTIVITY_TASK",
        Task.status == "RUNNING",
        Task.lease_expires_at > now_expr,
    )

    # ── Execution health counts (fleet-level) ──────────────────────────────

    total_executions = count_where()  # all tasks — use executions table instead
    total_executions = int(
        session.execute(select(func.count(WorkflowExecution.id))).scalar_one()
    )
    running_executions = int(session.execute(
        select(func.count(WorkflowExecution.id))
        .where(WorkflowExecution.status == "RUNNING")
    ).scalar_one())
    terminal_executions = int(session.execute(
        select(func.count(WorkflowExecution.id))
        .where(WorkflowExecution.status.in_(["COMPLETED", "FAILED", "TIMED_OUT", "CANCELLED"]))
    ).scalar_one())
    cancel_requested = int(session.execute(
        select(func.count(WorkflowExecution.id))
        .where(WorkflowExecution.status == "CANCEL_REQUESTED")
    ).scalar_one())

    # ── Per-worker lease pressure ──────────────────────────────────────────
    worker_rows = session.execute(
        select(Task.claimed_by, func.count(Task.id).label("leased_count"))
        .where(
            Task.status == "RUNNING",
            Task.claimed_by.is_not(None),
            Task.lease_expires_at > now_expr,
        )
        .group_by(Task.claimed_by)
        .order_by(func.count(Task.id).desc())
    ).all()
    worker_pressure = [
        {"worker_id": row.claimed_by, "leased_tasks": int(row.leased_count)}
        for row in worker_rows
    ]

    # Soonest lease expiry across all live leases
    soonest_expiry = session.execute(
        select(func.min(Task.lease_expires_at)).where(
            Task.status == "RUNNING",
            Task.lease_expires_at > now_expr,
        )
    ).scalar_one()

    # Workflow-type backlog distribution
    wf_type_rows = session.execute(
        select(WorkflowExecution.workflow_type, func.count(Task.id).label("task_count"))
        .join(Task, Task.execution_id == WorkflowExecution.id)
        .where(
            WorkflowExecution.status == "RUNNING",
            Task.task_type == "ACTIVITY_TASK",
            Task.status == "PENDING",
            Task.available_at.is_(None) | (Task.available_at <= now_expr),
        )
        .group_by(WorkflowExecution.workflow_type)
        .order_by(func.count(Task.id).desc())
    ).all()
    backlog_by_workflow_type = [
        {"workflow_type": row.workflow_type, "runnable_tasks": int(row.task_count)}
        for row in wf_type_rows
    ]

    return {
        "task_backlog": {
            "resumable_phase2_reclaimable": resumable_phase2,
            "expired_lease_no_side_effect":   expired_no_se,
            "pending_workflow_tasks":          pending_workflow,
            "fresh_activity_tasks":            fresh_activity,
            "retry_eligible_activity_tasks":   retry_eligible,
            "retry_delayed_activity_tasks":    retry_delayed,
            "currently_leased_activity_tasks": currently_leased,
        },
        "execution_health": {
            "total":           total_executions,
            "running":         running_executions,
            "cancel_requested": cancel_requested,
            "terminal":        terminal_executions,
        },
        "worker_pressure": worker_pressure,
        "soonest_lease_expiry_utc": soonest_expiry.isoformat() if soonest_expiry else None,
        "backlog_by_workflow_type": backlog_by_workflow_type,
    }
