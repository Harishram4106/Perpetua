"""
common/diagnosis.py — Centralised health-classification and derived-diagnosis layer.

All operational inference about an execution's current state lives here.
API routes call diagnose_execution(); the frontend only renders the result.

Health buckets (ordered by priority in classify_health):

    TERMINAL              status in {COMPLETED, FAILED, TIMED_OUT, CANCELLED}
    WAITING_ON_CANCEL_SWEEP  status = CANCEL_REQUESTED
    RESUMABLE_RECLAIMABLE durable side effect present + activity task lease expired
    ACTION_REQUIRED       activity task lease expired, no durable side effect
    WAITING_ON_LEASE      RUNNING + active (non-expired) ACTIVITY_TASK lease
    WAITING_ON_RETRY      RUNNING + ACTIVITY_TASK with future available_at, no live lease
    WAITING_ON_WORKFLOW_TASK  RUNNING + PENDING WORKFLOW_TASK only
    STUCK                 RUNNING + none of the above
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any


# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------

@dataclass
class TaskSnapshot:
    id: Any                      # UUID
    task_type: str
    status: str
    attempt: int
    related_seq: int | None
    claimed_by: str | None
    claimed_at: datetime | None
    lease_expires_at: datetime | None
    last_heartbeat_at: datetime | None
    available_at: datetime | None
    created_at: datetime


@dataclass
class SideEffectSnapshot:
    id: Any                      # UUID
    idempotency_key: str
    status: str
    target: str
    payload: dict
    result: dict | None
    attempt: int
    last_error: str | None
    lease_expires_at: datetime | None
    created_at: datetime
    claimed_by: str | None = None
    execution_id: Any = None


@dataclass
class TimerSnapshot:
    id: Any                      # UUID
    status: str
    fire_at: datetime
    
@dataclass
class ExecutionSnapshot:
    id: Any                      # UUID
    workflow_type: str
    status: str
    current_seq: int
    created_at: datetime
    updated_at: datetime
    deadline_at: datetime | None
    cancel_requested_at: datetime | None
    terminal_reason: str | None
    workflow_version: str | None = None
    patch_decisions: dict[str, bool] = field(default_factory=dict)
    latest_checkpoint_seq: int = 0
    is_replaying_from_checkpoint: bool = False



@dataclass
class DiagnosisResult:
    health: str                        # one of the HEALTH_* constants below
    derived_state: str                 # human-readable explanation
    derived_reason: str                # short machine-readable code
    admin_actions: list[str] = field(default_factory=list)
    affected_task_id: Any = None       # if a specific task is highlighted
    severity: str = "INFO"             # INFO | WARNING | CRITICAL
    repairability: str = "IRREPARABLE"  # AUTO_REPAIRABLE | SAFE_REQUEUEABLE | OPERATOR_REQUIRED | IRREPARABLE


# ---------------------------------------------------------------------------
# Health constants
# ---------------------------------------------------------------------------

HEALTH_TERMINAL = "TERMINAL"
HEALTH_WAITING_ON_CANCEL_SWEEP = "WAITING_ON_CANCEL_SWEEP"
HEALTH_RESUMABLE_RECLAIMABLE = "RESUMABLE_RECLAIMABLE"
HEALTH_ACTION_REQUIRED = "ACTION_REQUIRED"
HEALTH_WAITING_ON_LEASE = "WAITING_ON_LEASE"
HEALTH_WAITING_ON_RETRY = "WAITING_ON_RETRY"
HEALTH_WAITING_ON_TIMER = "WAITING_ON_TIMER"
HEALTH_WAITING_ON_SIGNAL = "WAITING_ON_SIGNAL"
HEALTH_WAITING_ON_CHILD = "WAITING_ON_CHILD"
HEALTH_WAITING_ON_WORKFLOW_TASK = "WAITING_ON_WORKFLOW_TASK"
HEALTH_STUCK = "STUCK"

HEALTH_STUCK_ORPHANED_RETRY = "STUCK_ORPHANED_RETRY"
HEALTH_STUCK_TERMINAL_TASK_NO_PROPAGATION = "STUCK_TERMINAL_TASK_NO_PROPAGATION"
HEALTH_STUCK_MISSING_BACKOFF = "STUCK_MISSING_BACKOFF"
HEALTH_STUCK_EVENT_MISMATCH = "STUCK_EVENT_MISMATCH"
HEALTH_CORRUPT_CHECKPOINT = "CORRUPT_CHECKPOINT"
HEALTH_MISSING_WORKFLOW_VERSION = "MISSING_WORKFLOW_VERSION"
HEALTH_NON_DETERMINISTIC_REPLAY = "NON_DETERMINISTIC_REPLAY"
HEALTH_STUCK_ORPHANED_SIDE_EFFECT = "STUCK_ORPHANED_SIDE_EFFECT"
HEALTH_STUCK_MISSING_SIDE_EFFECT_ROW = "STUCK_MISSING_SIDE_EFFECT_ROW"

# Phase 29 precise 14 buckets
HEALTH_HEALTHY_PROGRESSING = "HEALTHY_PROGRESSING"
HEALTH_HEALTHY_WAITING = "HEALTHY_WAITING"
HEALTH_HEALTHY_TERMINAL = "HEALTHY_TERMINAL"
HEALTH_STUCK_NO_RUNNABLE_WORK = "STUCK_NO_RUNNABLE_WORK"
HEALTH_STUCK_UNRESOLVED_WAIT = "STUCK_UNRESOLVED_WAIT"
HEALTH_DRIFTED_TASK_EVENT_MISMATCH = "DRIFTED_TASK_EVENT_MISMATCH"
HEALTH_DRIFTED_TIMER_MISMATCH = "DRIFTED_TIMER_MISMATCH"
HEALTH_DRIFTED_SIDE_EFFECT_MISMATCH = "DRIFTED_SIDE_EFFECT_MISMATCH"
HEALTH_DRIFTED_SIGNAL_CORRUPTION = "DRIFTED_SIGNAL_CORRUPTION"
HEALTH_DRIFTED_CHILD_LINKAGE_MISMATCH = "DRIFTED_CHILD_LINKAGE_MISMATCH"
HEALTH_TERMINAL_CONTRADICTORY_ACTIVITY = "TERMINAL_CONTRADICTORY_ACTIVITY"
HEALTH_IRREPARABLE_OPERATOR_REQUIRED = "IRREPARABLE_OPERATOR_REQUIRED"

TERMINAL_STATUSES = {"COMPLETED", "FAILED", "TIMED_OUT", "CANCELLED"}

# Admin actions that can be returned in admin_actions
ADMIN_FORCE_EXPIRE_LEASE = "force_expire_lease"


# ---------------------------------------------------------------------------
# Core diagnosis logic
# ---------------------------------------------------------------------------

def _now() -> datetime:
    return datetime.now(timezone.utc)


def _lease_expired(task: TaskSnapshot, now: datetime) -> bool:
    if task.lease_expires_at is None:
        return False
    # Make timezone-aware if not
    exp = task.lease_expires_at
    if exp.tzinfo is None:
        from datetime import timezone as tz
        exp = exp.replace(tzinfo=tz.utc)
    return exp <= now


def _lease_active(task: TaskSnapshot, now: datetime) -> bool:
    return (
        task.status == "RUNNING"
        and task.claimed_by is not None
        and task.lease_expires_at is not None
        and not _lease_expired(task, now)
    )


def _available_in_future(task: TaskSnapshot, now: datetime) -> bool:
    if task.available_at is None:
        return False
    avail = task.available_at
    if avail.tzinfo is None:
        from datetime import timezone as tz
        avail = avail.replace(tzinfo=tz.utc)
    return avail > now



@dataclass
class SideEffectDriftReport:
    """Result of side-effect outbox integrity check."""
    orphaned_keys: list[str]   # outbox rows with no matching SideEffectScheduled event
    missing_rows: list[str]    # SideEffectScheduled events with no outbox row

    @property
    def has_drift(self) -> bool:
        return bool(self.orphaned_keys or self.missing_rows)


def detect_side_effect_drift(
    side_effects: list[SideEffectSnapshot],
    scheduled_event_keys: list[str],
) -> SideEffectDriftReport:
    """
    Compare outbox rows against event-log SideEffectScheduled events.

    Parameters
    ----------
    side_effects:
        Outbox rows for this execution (idempotency_key = "{exec_id}:{seq}").
    scheduled_event_keys:
        Idempotency keys derived from SideEffectScheduled events in the log
        (caller builds these as "{exec_id}:{event.seq}").
    """
    outbox_keys = {se.idempotency_key for se in side_effects}
    event_keys = set(scheduled_event_keys)

    orphaned = sorted(outbox_keys - event_keys)   # row exists, no event
    missing = sorted(event_keys - outbox_keys)    # event exists, no row

    return SideEffectDriftReport(orphaned_keys=orphaned, missing_rows=missing)


def diagnose_execution(
    execution: ExecutionSnapshot,
    tasks: list[TaskSnapshot],
    side_effects: list[SideEffectSnapshot],
    timers: list[TimerSnapshot] | None = None,
    state_view: Any = None,
    now: datetime | None = None,
    events: list[Any] | None = None,
) -> DiagnosisResult:
    """
    Compute a DiagnosisResult for an execution given its current tasks and side effects.

    This is a pure function — it takes snapshots and returns a result.
    It must never query the database directly.
    """
    if now is None:
        now = _now()

    status = execution.status

    # 1. Checkpoint Corruption (Irreparable)
    if state_view is None and execution.is_replaying_from_checkpoint:
        return DiagnosisResult(
            health=HEALTH_CORRUPT_CHECKPOINT,
            derived_state="Execution checkpoint is corrupt or malformed. Replay cannot safely continue.",
            derived_reason="CORRUPT_CHECKPOINT",
            admin_actions=[],
            severity="CRITICAL",
            repairability="IRREPARABLE",
        )

    # Analyze events if provided
    has_non_det_error = False
    has_missing_ver_error = False
    duplicate_signal_consume = False
    missing_signal_receive = False
    signal_post_terminal = False
    terminal_event_seq = None

    if events:
        for e in events:
            if getattr(e, "event_type", None) == "non_deterministic_error":
                has_non_det_error = True
            elif getattr(e, "event_type", None) == "missing_workflow_version_error":
                has_missing_ver_error = True
            elif getattr(e, "event_type", None) in ("WorkflowCompleted", "WorkflowFailed", "WorkflowTimedOut", "WorkflowCancelled"):
                terminal_event_seq = getattr(e, "seq", None)

        received_ids = {str(getattr(e, "id", "")) for e in events if getattr(e, "event_type", None) == "SignalReceived"}
        consumed_events = [e for e in events if getattr(e, "event_type", None) == "SignalConsumed"]
        seen_consumed_ids = set()
        for e in consumed_events:
            payload = getattr(e, "payload", {}) or {}
            sig_id = payload.get("signal_id")
            if sig_id:
                if sig_id in seen_consumed_ids:
                    duplicate_signal_consume = True
                seen_consumed_ids.add(sig_id)
                if sig_id not in received_ids:
                    missing_signal_receive = True

            if terminal_event_seq is not None and getattr(e, "seq", 0) > terminal_event_seq:
                signal_post_terminal = True
        
        for e in events:
            if getattr(e, "event_type", None) == "SignalReceived" and terminal_event_seq is not None and getattr(e, "seq", 0) > terminal_event_seq:
                signal_post_terminal = True

    # 2. Non-deterministic / version-invalid (Replay invalid)
    if has_non_det_error or execution.terminal_reason == "Non-determinism":
        return DiagnosisResult(
            health=HEALTH_NON_DETERMINISTIC_REPLAY,
            derived_state="Workflow execution failed replay determinism checks",
            derived_reason="NON_DETERMINISTIC_REPLAY",
            severity="CRITICAL",
            repairability="IRREPARABLE",
        )
    if has_missing_ver_error or execution.terminal_reason == "Missing workflow version":
        return DiagnosisResult(
            health=HEALTH_MISSING_WORKFLOW_VERSION,
            derived_state="Workflow execution is missing required workflow version",
            derived_reason="MISSING_WORKFLOW_VERSION",
            severity="CRITICAL",
            repairability="IRREPARABLE",
        )

    # 2b. Terminal status drift (Running but log has terminal event)
    if status == "RUNNING" and terminal_event_seq is not None:
        return DiagnosisResult(
            health=HEALTH_DRIFTED_TASK_EVENT_MISMATCH,
            derived_state=f"Execution status is RUNNING, but event history contains terminal event at seq {terminal_event_seq}.",
            derived_reason="TERMINAL_STATUS_DRIFT",
            severity="CRITICAL",
            repairability="AUTO_REPAIRABLE",
        )

    # 3. Terminal boundaries and contradictions
    if status in TERMINAL_STATUSES:
        has_leftover_tasks = any(t.status in ("PENDING", "RUNNING") for t in tasks)
        has_leftover_timers = any(t.status == "PENDING" for t in (timers or []))
        has_leftover_side_effects = any(se.status not in ("SUCCEEDED", "FAILED_TERMINAL", "CANCELLED") for se in side_effects)

        if has_leftover_tasks or has_leftover_timers or has_leftover_side_effects:
            return DiagnosisResult(
                health=HEALTH_TERMINAL_CONTRADICTORY_ACTIVITY,
                derived_state=f"Execution is terminal ({status}) but has contradictory leftover tasks, timers, or side-effects.",
                derived_reason="TERMINAL_CONTRADICTORY_ACTIVITY",
                severity="CRITICAL",
                repairability="OPERATOR_REQUIRED",
            )

        reason_map = {
            "COMPLETED": ("EXECUTION_COMPLETED", "Execution completed successfully"),
            "FAILED": ("EXECUTION_FAILED", f"Execution failed: {execution.terminal_reason or 'retries exhausted'}"),
            "TIMED_OUT": ("EXECUTION_TIMED_OUT", f"Execution timed out{f' at {execution.deadline_at.isoformat()}' if execution.deadline_at else ''}"),
            "CANCELLED": ("EXECUTION_CANCELLED", "Execution was cancelled by operator"),
        }
        reason_code, state_msg = reason_map.get(status, ("TERMINAL", "Execution is terminal"))
        return DiagnosisResult(
            health=HEALTH_TERMINAL,
            derived_state=state_msg,
            derived_reason=reason_code,
            severity="INFO",
            repairability="IRREPARABLE",
        )

    # ── RUNNING Executions ───────────────────────────────────────────────────

    # 4. Signal history corruption
    if duplicate_signal_consume or missing_signal_receive or signal_post_terminal:
        return DiagnosisResult(
            health=HEALTH_DRIFTED_SIGNAL_CORRUPTION,
            derived_state="Signal history is corrupted (duplicate consumption, missing receive, or post-terminal signal)",
            derived_reason="SIGNAL_HISTORY_CORRUPT",
            severity="CRITICAL",
            repairability="IRREPARABLE",
        )

    # 5. Child-workflow linkage mismatch
    if state_view and getattr(state_view, "active_wait_type", None) == "Child":
        child_ids = {c.execution_id for c in getattr(state_view, "child_workflows", [])}
        if getattr(state_view, "active_wait_key", None) not in child_ids:
            return DiagnosisResult(
                health=HEALTH_DRIFTED_CHILD_LINKAGE_MISMATCH,
                derived_state=f"Workflow is waiting on child {state_view.active_wait_key} but no parent-child linkage exists",
                derived_reason="CHILD_LINKAGE_MISMATCH",
                severity="CRITICAL",
                repairability="OPERATOR_REQUIRED",
            )

    # 6. Side-effect drift
    if state_view:
        scheduled_keys = [
            f"{execution.id}:{se.scheduled_seq}"
            for se in getattr(state_view, "side_effects", [])
        ]
        drift = detect_side_effect_drift(side_effects, scheduled_keys)
        if drift.has_drift:
            return DiagnosisResult(
                health=HEALTH_DRIFTED_SIDE_EFFECT_MISMATCH,
                derived_state=f"Side effect outbox drift detected: orphaned keys {drift.orphaned_keys}, missing rows {drift.missing_rows}",
                derived_reason="SIDE_EFFECT_DRIFT",
                severity="CRITICAL",
                repairability="OPERATOR_REQUIRED",
            )

    # 7. Timer drift
    if timers is not None and state_view is not None:
        db_timer_ids = {str(t.id) for t in timers}
        sv_timer_ids = {str(t.timer_id) for t in getattr(state_view, "timers", [])}
        if db_timer_ids != sv_timer_ids:
            return DiagnosisResult(
                health=HEALTH_DRIFTED_TIMER_MISMATCH,
                derived_state=f"Timer table disagrees with event history. DB: {db_timer_ids}, History: {sv_timer_ids}",
                derived_reason="TIMER_DRIFT",
                severity="CRITICAL",
                repairability="OPERATOR_REQUIRED",
            )
        for t in timers:
            sv_timer = next((st for st in getattr(state_view, "timers", []) if str(st.timer_id) == str(t.id)), None)
            if sv_timer and sv_timer.status == "FIRED" and t.status == "PENDING":
                return DiagnosisResult(
                    health=HEALTH_DRIFTED_TIMER_MISMATCH,
                    derived_state=f"Event log indicates timer {t.id} is FIRED, but database status is PENDING",
                    derived_reason="TIMER_STATUS_DRIFT",
                    severity="CRITICAL",
                    repairability="AUTO_REPAIRABLE",
                )

    # 8. Task/Event mismatch
    activity_tasks = [t for t in tasks if t.task_type == "ACTIVITY_TASK"]
    workflow_tasks = [t for t in tasks if t.task_type == "WORKFLOW_TASK"]
    active_activity_tasks = [t for t in activity_tasks if t.status != "DONE"]

    side_effect_seqs = set()
    for se in side_effects:
        parts = se.idempotency_key.rsplit(":", 1)
        if len(parts) == 2:
            try:
                side_effect_seqs.add(int(parts[1]))
            except ValueError:
                pass

    for t in active_activity_tasks:
        if state_view:
            sv_activity = next((a for a in getattr(state_view, "activities", []) if a.scheduled_seq == t.related_seq), None)
            if sv_activity and getattr(sv_activity, "status", None) in ("COMPLETED", "FAILED") and t.status in ("PENDING", "RUNNING"):
                return DiagnosisResult(
                    health=HEALTH_STUCK_EVENT_MISMATCH,
                    derived_state=f"Event log indicates activity seq {t.related_seq} is {sv_activity.status}, but task row status is {t.status}",
                    derived_reason="TASK_EVENT_MISMATCH",
                    affected_task_id=t.id,
                    severity="CRITICAL",
                    repairability="AUTO_REPAIRABLE",
                )

    # 9. Stuck due to unresolved active wait (stuck wakeup)
    pending_workflow_tasks = [t for t in workflow_tasks if t.status == "PENDING"]
    running_workflow_tasks = [t for t in workflow_tasks if t.status == "RUNNING"]
    active_workflow_task_exists = len(pending_workflow_tasks) > 0 or len(running_workflow_tasks) > 0
    has_active_activity = len(active_activity_tasks) > 0

    if state_view and not active_workflow_task_exists and not has_active_activity:
        is_unresolved_wait = False
        wait_reason = ""
        active_wait_type = getattr(state_view, "active_wait_type", None)
        active_wait_key = getattr(state_view, "active_wait_key", None)
        
        if active_wait_type == "Signal":
            has_matching_sig = any(sig.get("signal_name") == active_wait_key for sig in getattr(state_view, "unconsumed_signals", []))
            if has_matching_sig:
                is_unresolved_wait = True
                wait_reason = f"Signal '{active_wait_key}' received but not processed"
        elif active_wait_type == "Timer":
            timer_fired = any(getattr(e, "event_type", None) == "TimerFired" and (getattr(e, "payload", {}) or {}).get("timer_id") == active_wait_key for e in (events or []))
            if timer_fired:
                is_unresolved_wait = True
                wait_reason = f"Timer '{active_wait_key}' fired but not processed"
        elif active_wait_type == "Activity":
            act_resolved = any(getattr(e, "event_type", None) in ("ActivityCompleted", "ActivityFailed") and str((getattr(e, "payload", {}) or {}).get("related_seq")) == active_wait_key for e in (events or []))
            if act_resolved:
                is_unresolved_wait = True
                wait_reason = f"Activity '{active_wait_key}' resolved but not processed"
        elif active_wait_type == "Child":
            child_resolved = any(getattr(e, "event_type", None) in ("ChildWorkflowCompleted", "ChildWorkflowFailed") and (getattr(e, "payload", {}) or {}).get("child_execution_id") == active_wait_key for e in (events or []))
            if child_resolved:
                is_unresolved_wait = True
                wait_reason = f"Child workflow '{active_wait_key}' resolved but not processed"

        if is_unresolved_wait:
            health_map = {
                "Signal": HEALTH_WAITING_ON_SIGNAL,
                "Timer": HEALTH_WAITING_ON_TIMER,
                "Child": HEALTH_WAITING_ON_CHILD,
                "Activity": HEALTH_WAITING_ON_LEASE,
            }
            target_health = health_map.get(active_wait_type, HEALTH_STUCK)
            return DiagnosisResult(
                health=target_health,
                derived_state=f"Workflow stuck due to unresolved active wait: {wait_reason}.",
                derived_reason="STUCK_UNRESOLVED_WAIT",
                severity="WARNING",
                repairability="SAFE_REQUEUEABLE",
            )

    # 10. Stuck due to orphaned retry / orphaned task
    for t in active_activity_tasks:
        if t.status == "FAILED":
            return DiagnosisResult(
                health=HEALTH_STUCK_TERMINAL_TASK_NO_PROPAGATION,
                derived_state="Activity task failed terminally without workflow propagating",
                derived_reason="TERMINAL_TASK_NOT_PROPAGATED",
                affected_task_id=t.id,
                severity="CRITICAL",
                repairability="OPERATOR_REQUIRED",
            )
        
        has_durable_side_effect = (t.related_seq is not None and t.related_seq in side_effect_seqs)
        
        if _lease_expired(t, now):
            if has_durable_side_effect:
                return DiagnosisResult(
                    health=HEALTH_RESUMABLE_RECLAIMABLE,
                    derived_state="Resumable activity side effect is durable; task lease expired.",
                    derived_reason="RESUMABLE_PHASE2_AVAILABLE",
                    affected_task_id=t.id,
                    severity="WARNING",
                    repairability="AUTO_REPAIRABLE",
                )
            else:
                return DiagnosisResult(
                    health=HEALTH_ACTION_REQUIRED,
                    derived_state=f"Activity task lease expired (attempt {t.attempt}).",
                    derived_reason="LEASE_EXPIRED_NO_SIDE_EFFECT",
                    admin_actions=[ADMIN_FORCE_EXPIRE_LEASE],
                    affected_task_id=t.id,
                    severity="WARNING",
                    repairability="AUTO_REPAIRABLE",
                )

    # 11. Stuck due to missing runnable work
    if not active_workflow_task_exists and not has_active_activity:
        if state_view is None or getattr(state_view, "active_wait_type", None) is None:
            return DiagnosisResult(
                health=HEALTH_STUCK,
                derived_state="No runnable tasks, live leases, or active waits remain. Workflow is stuck.",
                derived_reason="STUCK_NO_RUNNABLE_WORK",
                severity="CRITICAL",
                repairability="SAFE_REQUEUEABLE",
            )

    # 12. Healthy progressing
    if pending_workflow_tasks:
        return DiagnosisResult(
            health=HEALTH_WAITING_ON_WORKFLOW_TASK,
            derived_state="Workflow has a pending task and is progressing.",
            derived_reason="WORKFLOW_TASK_PENDING",
            affected_task_id=pending_workflow_tasks[0].id,
            severity="INFO",
            repairability="AUTO_REPAIRABLE",
        )

    # 13. Healthy waiting
    for t in active_activity_tasks:
        if _lease_active(t, now):
            return DiagnosisResult(
                health=HEALTH_WAITING_ON_LEASE,
                derived_state=f"Activity task claimed by worker {t.claimed_by} (attempt {t.attempt}).",
                derived_reason="LEASE_ACTIVE",
                affected_task_id=t.id,
                severity="INFO",
                repairability="AUTO_REPAIRABLE",
            )
        if t.status == "PENDING":
            if _available_in_future(t, now):
                return DiagnosisResult(
                    health=HEALTH_WAITING_ON_RETRY,
                    derived_state=f"Activity task in retry backoff (attempt {t.attempt}).",
                    derived_reason="RETRY_BACKOFF",
                    affected_task_id=t.id,
                    severity="INFO",
                    repairability="AUTO_REPAIRABLE",
                )
            else:
                return DiagnosisResult(
                    health=HEALTH_WAITING_ON_LEASE,
                    derived_state="Activity task waiting for claim.",
                    derived_reason="WAITING_FOR_WORKER_CLAIM",
                    affected_task_id=t.id,
                    severity="INFO",
                    repairability="AUTO_REPAIRABLE",
                )

    if state_view:
        active_wait_type = getattr(state_view, "active_wait_type", None)
        if active_wait_type == "Signal":
            return DiagnosisResult(
                health=HEALTH_WAITING_ON_SIGNAL,
                derived_state="Legitimately suspended waiting on Signal.",
                derived_reason="WAITING_ON_SIGNAL",
                severity="INFO",
                repairability="AUTO_REPAIRABLE",
            )
        elif active_wait_type == "Timer":
            return DiagnosisResult(
                health=HEALTH_WAITING_ON_TIMER,
                derived_state="Legitimately suspended waiting on Timer.",
                derived_reason="WAITING_ON_TIMER",
                severity="INFO",
                repairability="AUTO_REPAIRABLE",
            )
        elif active_wait_type == "Child":
            return DiagnosisResult(
                health=HEALTH_WAITING_ON_CHILD,
                derived_state="Legitimately suspended waiting on Child.",
                derived_reason="WAITING_ON_CHILD",
                severity="INFO",
                repairability="AUTO_REPAIRABLE",
            )

    return DiagnosisResult(
        health=HEALTH_STUCK,
        derived_state="No runnable tasks or active waits remain. Execution is stuck.",
        derived_reason="STUCK_NO_RUNNABLE_WORK",
        severity="CRITICAL",
        repairability="SAFE_REQUEUEABLE",
    )


def build_execution_snapshot(orm_execution: Any, state_view: Any = None, latest_checkpoint_seq: int = 0) -> ExecutionSnapshot:
    """Build a snapshot from an ORM WorkflowExecution row."""
    return ExecutionSnapshot(
        id=orm_execution.id,
        workflow_type=orm_execution.workflow_type,
        workflow_version=getattr(orm_execution, "workflow_version", None),
        status=orm_execution.status,
        current_seq=orm_execution.current_seq,
        created_at=orm_execution.created_at,
        updated_at=orm_execution.updated_at,
        deadline_at=orm_execution.deadline_at,
        cancel_requested_at=orm_execution.cancel_requested_at,
        terminal_reason=orm_execution.terminal_reason,
        patch_decisions=state_view.patch_decisions if state_view else {},
        latest_checkpoint_seq=latest_checkpoint_seq,
        is_replaying_from_checkpoint=(latest_checkpoint_seq > 0),
    )



def build_task_snapshot(orm_task: Any) -> TaskSnapshot:
    """Build a snapshot from an ORM Task row."""
    return TaskSnapshot(
        id=orm_task.id,
        task_type=orm_task.task_type,
        status=orm_task.status,
        attempt=orm_task.attempt,
        related_seq=orm_task.related_seq,
        claimed_by=orm_task.claimed_by,
        claimed_at=orm_task.claimed_at,
        lease_expires_at=orm_task.lease_expires_at,
        last_heartbeat_at=orm_task.last_heartbeat_at,
        available_at=orm_task.available_at,
        created_at=orm_task.created_at,
    )


def build_side_effect_snapshot(orm_se: Any) -> SideEffectSnapshot:
    """Build a snapshot from an ORM SideEffect row."""
    return SideEffectSnapshot(
        id=orm_se.id,
        idempotency_key=orm_se.idempotency_key,
        status=orm_se.status,
        target=orm_se.target,
        payload=orm_se.payload,
        result=orm_se.result,
        attempt=orm_se.attempt,
        last_error=orm_se.last_error,
        lease_expires_at=orm_se.lease_expires_at,
        created_at=orm_se.created_at,
        claimed_by=getattr(orm_se, "claimed_by", None),
        execution_id=getattr(orm_se, "execution_id", None),
    )

def build_timer_snapshot(orm_timer: Any) -> TimerSnapshot:
    """Build a snapshot from an ORM Timer row."""
    return TimerSnapshot(
        id=orm_timer.id,
        status=orm_timer.status,
        fire_at=orm_timer.fire_at,
    )
