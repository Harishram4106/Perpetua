import logging
import uuid
from enum import Enum
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable, Optional, Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
import sqlalchemy.orm

from perpetua.common.models import Event, SideEffect, Task, WorkflowExecution
from perpetua.common.exceptions import NonRetryableError
from opentelemetry import trace

tracer = trace.get_tracer(__name__)

from perpetua.worker.activities import (
    run_echo_activity_inline, 
    run_charge_activity, 
    run_check_inventory,
    run_charge_card,
    run_check_fraud,
    run_ship_item,
)
log = logging.getLogger(__name__)


class ExecutionMode(str, Enum):
    INLINE_TRANSACTIONAL = "INLINE_TRANSACTIONAL"
    LEASED_EXTERNAL = "LEASED_EXTERNAL"
    LEASED_RESUMABLE = "LEASED_RESUMABLE"


@dataclass
class ActivityDefinition:
    name: str
    mode: ExecutionMode
    # For INLINE_TRANSACTIONAL activities: DB-local execution in the claim transaction
    inline_execute: Optional[Callable[[Any, dict[str, Any]], dict[str, Any]]] = None
    # For LEASED_EXTERNAL activities: run out-of-band, finalize in fresh transaction
    external_execute: Optional[Callable[[dict[str, Any]], dict[str, Any]]] = None
    # For LEASED_RESUMABLE activities: 2-phase idempotency execution
    resumable_execute: Optional[Callable[[dict[str, Any]], dict[str, Any]]] = None
    
    # Retry policy
    max_attempts: int = 3
    retry_backoff_seconds: int = 5


def _is_stale_activity(session, execution: WorkflowExecution, related_seq: int) -> bool:
    from perpetua.common.workflows import WorkflowStateView
    events = session.execute(
        select(Event)
        .where(Event.execution_id == execution.id)
        .order_by(Event.seq.asc())
    ).scalars().all()
    state_view = WorkflowStateView.build_from_events(execution, events)
    
    # Check if the execution is still actively waiting for this specific activity
    if state_view.active_wait_type != "Activity" or state_view.active_wait_key != str(related_seq):
        log.info("Activity (related_seq=%s) is stale; execution %s is actively waiting for %s:%s. Suppressing.",
                 related_seq, execution.id, state_view.active_wait_type, state_view.active_wait_key)
        return True
    return False


def handle_activity_failure(session, task: Task, execution: WorkflowExecution, defn: ActivityDefinition, exc: Exception, original_status: str):
    """
    Called when an activity execution throws.
    Appends ActivityFailed. If attempts exhausted or NonRetryableError, appends WorkflowFailed 
    and marks execution/task FAILED.
    Otherwise, reschedules the task by reverting its status to `original_status` and setting `available_at`.
    """
    is_terminal = False
    reason = str(exc)
    
    if isinstance(exc, NonRetryableError):
        is_terminal = True
        reason = f"NonRetryableError: {reason}"
    elif task.attempt >= defn.max_attempts:
        is_terminal = True
        reason = f"Exhausted {defn.max_attempts} attempts: {reason}"
        
    if _is_stale_activity(session, execution, task.related_seq):
        task.status = "DONE" # type: ignore
        return
    
    # We must determine the next seq for events
    last_seq = session.execute(
        select(Event.seq)
        .where(Event.execution_id == execution.id)
        .order_by(Event.seq.desc())
        .limit(1)
    ).scalar_one()
    seq_failed = last_seq + 1
    
    event_type = "ActivityFailed" if is_terminal else "ActivityTaskFailed"
    from perpetua.api.observability import ACTIVITY_FAILURES
    ACTIVITY_FAILURES.labels(activity_type=defn.name).inc()
    session.add(Event(
        id=uuid.uuid4(), execution_id=execution.id, seq=seq_failed,
        event_type=event_type, 
        payload={
            "activity": defn.name, 
            "attempt": task.attempt, 
            "reason": reason, 
            "related_seq": task.related_seq
        },
    ))
    
    if is_terminal:
        seq_wf_failed = seq_failed + 1
        session.add(Event(
            id=uuid.uuid4(), execution_id=execution.id, seq=seq_wf_failed,
            event_type="WorkflowFailed", 
            payload={"reason": f"Activity {defn.name} failed terminally: {reason}"},
        ))
        execution.current_seq = seq_wf_failed  # type: ignore
        execution.status = "FAILED"  # type: ignore
        task.status = "FAILED"  # type: ignore
        
        # Validation is centralized in common/db.py
        
        log.error("execution=%s  %s terminally failed (attempt %d) - %s", execution.id, defn.name, task.attempt, reason)
    else:
        # Reschedule
        from datetime import timedelta
        task.status = original_status  # type: ignore
        task.available_at = datetime.now(timezone.utc) + timedelta(seconds=defn.retry_backoff_seconds)  # type: ignore
        
        if original_status == "RUNNING":
            # For Phase 2 retries, the task stays RUNNING but needs to be reclaimable.
            # We set its lease to explicitly expired.
            task.lease_expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)  # type: ignore  # type: ignore
        else:
            task.claimed_by = None  # type: ignore
            task.claimed_at = None  # type: ignore
            task.lease_expires_at = None  # type: ignore
        
        # Validation is centralized in common/db.py
        
        log.warning("execution=%s  %s failed (attempt %d of %d), rescheduling in %ds - %s", 
                    execution.id, defn.name, task.attempt, defn.max_attempts, defn.retry_backoff_seconds, reason)


ACTIVITY_REGISTRY: dict[str, ActivityDefinition] = {
    "EchoActivity": ActivityDefinition(
        name="EchoActivity", 
        mode=ExecutionMode.INLINE_TRANSACTIONAL, 
        inline_execute=run_echo_activity_inline
    ),
    "ChargeActivity": ActivityDefinition(
        name="ChargeActivity", 
        mode=ExecutionMode.LEASED_RESUMABLE, 
        resumable_execute=run_charge_activity
    ),
    "CheckInventory": ActivityDefinition(
        name="CheckInventory",
        mode=ExecutionMode.INLINE_TRANSACTIONAL,
        inline_execute=run_check_inventory
    ),
    "charge_card": ActivityDefinition(
        name="charge_card",
        mode=ExecutionMode.INLINE_TRANSACTIONAL,
        inline_execute=run_charge_card
    ),
    "check_fraud": ActivityDefinition(
        name="check_fraud",
        mode=ExecutionMode.INLINE_TRANSACTIONAL,
        inline_execute=run_check_fraud
    ),
    "ship_item": ActivityDefinition(
        name="ship_item",
        mode=ExecutionMode.INLINE_TRANSACTIONAL,
        inline_execute=run_ship_item
    ),
}



from perpetua.common.db import get_session

class LostLeaseError(Exception):
    pass


class LifecycleAbortedError(Exception):
    """Raised when an execution has reached a terminal or cancelling state mid-flight."""
    pass


def _fence_and_load(
    session: sqlalchemy.orm.Session,
    task_id: uuid.UUID,
    execution_id: uuid.UUID,
    worker_id: str
) -> tuple[Task, WorkflowExecution]:
    """
    Finalization fencer for LEASED modes.
    1. Locks the task row.
    2. Enforces that `task.claimed_by == worker_id` (so we still own the lease).
    3. Enforces that `execution.status == 'RUNNING'`.
    Returns locked (task, execution). Raises if fenced.
    """
    task = session.execute(
        select(Task).where(Task.id == task_id).with_for_update()
    ).scalar_one()

    if task.claimed_by != worker_id:
        raise LostLeaseError(f"Worker {worker_id} no longer owns lease for task {task_id}")

    execution = session.execute(
        select(WorkflowExecution).where(WorkflowExecution.id == execution_id).with_for_update()
    ).scalar_one()

    if execution.status in ("CANCEL_REQUESTED", "CANCELLED"):
        raise LifecycleAbortedError(f"Execution {execution_id} was cancelled")
    elif execution.status != "RUNNING":
        raise LifecycleAbortedError(f"Execution {execution_id} is in terminal state {execution.status}")

    return task, execution

def execute_inline_transactional(
    session: sqlalchemy.orm.Session,
    task: Task,
    execution: WorkflowExecution,
    execution_input: dict,
    defn: ActivityDefinition,
    crash_hook: Optional[Callable] = None
) -> None:
    if defn.inline_execute is None:
        raise ValueError(f"Activity {defn.name} is INLINE_TRANSACTIONAL but missing inline_execute")

    if execution.status in ("CANCEL_REQUESTED", "CANCELLED"):
        return
    elif execution.status != "RUNNING":
        return
        
    if _is_stale_activity(session, execution, task.related_seq):
        task.status = "DONE" # type: ignore
        task.claimed_by = None # type: ignore
        task.claimed_at = None # type: ignore
        task.lease_expires_at = None # type: ignore
        return

    try:
        # DB-local activity mutates within the caller's (claim) transaction
        with tracer.start_as_current_span("activity_execute_inline") as span:
            span.set_attribute("activity_type", defn.name)
            span.set_attribute("execution_id", str(execution.id))
            result = defn.inline_execute(session, execution_input)
    except Exception as e:
        # Transaction rolled back: must revert all DB side effects inside this block
        session.rollback()
        
        # Open a completely fresh session just to record the failure
        with get_session() as new_session:
            fresh_task = new_session.get(Task, task.id)
            fresh_execution = new_session.get(WorkflowExecution, execution.id)
            if fresh_task and fresh_execution:
                fresh_task.attempt += 1 # We must re-increment attempt since the original increment was rolled back
                handle_activity_failure(new_session, fresh_task, fresh_execution, defn, e, original_status="PENDING")
        
        if crash_hook:
            crash_hook()
        return

    # Success path: finalize directly inside the same claim transaction
    last_seq = session.execute(
        select(Event.seq)
        .where(Event.execution_id == execution.id)
        .order_by(Event.seq.desc())
        .limit(1)
    ).scalar_one()
    
    seq_started   = last_seq + 1
    seq_completed = last_seq + 2

    session.add(Event(
        id=uuid.uuid4(), execution_id=execution.id, seq=seq_started,
        event_type="ActivityStarted", payload={"activity": defn.name},
    ))
    session.add(Event(
        id=uuid.uuid4(), execution_id=execution.id, seq=seq_completed,
        event_type="ActivityCompleted", payload={"activity": defn.name, "result": result, "related_seq": task.related_seq},
    ))
    from perpetua.api.observability import ACTIVITY_COMPLETIONS
    ACTIVITY_COMPLETIONS.labels(activity_type=defn.name).inc()
    
    execution.current_seq = seq_completed
    from perpetua.engine import enqueue_workflow_task_if_needed
    enqueue_workflow_task_if_needed(session, execution.id)
    # Type ignores are used here because Pyrefly sees SQLAlchemy 1.4 Column fields as types 
    # like Column[String] rather than str/None, leading to incorrect assignment errors.
    task.status = "DONE"  # type: ignore[assignment]
    task.claimed_by = None  # type: ignore[assignment]
    task.claimed_at = None  # type: ignore[assignment]
    task.lease_expires_at = None  # type: ignore[assignment]
    
    # Validation is centralized in common/db.py

    log.info(
        "execution=%s  %s completed inline (seqs=%d,%d) result=%s",
        execution.id, defn.name, seq_started, seq_completed, result,
    )
    if crash_hook:
        crash_hook()


def execute_leased_external(
    task_id: uuid.UUID,
    execution_id: uuid.UUID,
    related_seq: int,
    execution_input: dict,
    defn: ActivityDefinition,
    worker_id: str,
    crash_hook: Optional[Callable] = None
) -> None:
    if defn.external_execute is None:
        raise ValueError(f"Activity {defn.name} is LEASED_EXTERNAL but missing external_execute")
        
    try:
        with tracer.start_as_current_span("activity_execute_external") as span:
            span.set_attribute("activity_type", defn.name)
            span.set_attribute("execution_id", str(execution_id))
            result = defn.external_execute(execution_input)
    except Exception as e:
        with get_session() as session:
            try:
                task, execution = _fence_and_load(session, task_id, execution_id, worker_id)
                handle_activity_failure(session, task, execution, defn, e, original_status="PENDING")
            except LostLeaseError:
                log.warning("Lost lease for task %s, aborting failure finalization", task_id)
            except LifecycleAbortedError:
                log.warning("Execution %s aborted during failure finalization", execution_id)
            if crash_hook:
                crash_hook()
        return

    with get_session() as session:
        try:
            task, execution = _fence_and_load(session, task_id, execution_id, worker_id)
        except LostLeaseError:
            log.warning("Lost lease for task %s, aborting success finalization", task_id)
            return
        except LifecycleAbortedError:
            log.warning("Execution %s aborted during success finalization", execution_id)
            return

        already_finished = session.execute(
            select(Task.id)
            .where(
                Task.execution_id == execution_id,
                Task.related_seq == related_seq,
                Task.status.in_(["DONE", "FAILED"]),
                Task.id != task.id
            )
            .limit(1)
        ).scalar_one_or_none()

        if already_finished:
            log.info("Task %s is a duplicate of already-finished task %s — skipping events", task_id, already_finished)
            task.status = "DONE"  # type: ignore[assignment]
            # Validation is centralized in common/db.py
            return
            
        if _is_stale_activity(session, execution, related_seq):
            task.status = "DONE"  # type: ignore[assignment]
            return

        last_seq = session.execute(
            select(Event.seq)
            .where(Event.execution_id == execution.id)
            .order_by(Event.seq.desc())
            .limit(1)
        ).scalar_one()
        seq_started   = last_seq + 1
        seq_completed = last_seq + 2

        session.add(Event(
            id=uuid.uuid4(), execution_id=execution.id, seq=seq_started,
            event_type="ActivityStarted", payload={"activity": defn.name},
        ))
        session.add(Event(
            id=uuid.uuid4(), execution_id=execution.id, seq=seq_completed,
            event_type="ActivityCompleted", payload={"activity": defn.name, "result": result, "related_seq": related_seq},
        ))
        from perpetua.api.observability import ACTIVITY_COMPLETIONS
        ACTIVITY_COMPLETIONS.labels(activity_type=defn.name).inc()
        
        execution.current_seq = seq_completed
        from perpetua.engine import enqueue_workflow_task_if_needed
        enqueue_workflow_task_if_needed(session, execution.id)
        task.status = "DONE"  # type: ignore[assignment]
        
        # Validation is centralized in common/db.py

        log.info(
            "execution=%s  %s completed (seqs=%d,%d) result=%s",
            execution.id, defn.name, seq_started, seq_completed, result,
        )
        if crash_hook:
            crash_hook()


def execute_resumable_phase1(
    task_id: uuid.UUID,
    execution_id: uuid.UUID,
    related_seq: int,
    execution_input: dict,
    defn: ActivityDefinition,
    worker_id: str
) -> None:
    if defn.resumable_execute is None:
        raise ValueError(f"Activity {defn.name} is RESUMABLE but missing resumable_execute")
        
    idempotency_key = f"{execution_id}:{related_seq}"
    
    try:
        with tracer.start_as_current_span("activity_execute_resumable_phase1") as span:
            span.set_attribute("activity_type", defn.name)
            span.set_attribute("execution_id", str(execution_id))
            result = defn.resumable_execute(execution_input)
    except Exception as e:
        with get_session() as session:
            try:
                task, execution = _fence_and_load(session, task_id, execution_id, worker_id)
                handle_activity_failure(session, task, execution, defn, e, original_status="PENDING")
            except LostLeaseError:
                log.warning("Lost lease for task %s, aborting phase1 failure finalization", task_id)
            except LifecycleAbortedError:
                log.warning("Execution %s aborted during phase1 failure finalization", execution_id)
        return

    with get_session() as session:
        try:
            task, execution = _fence_and_load(session, task_id, execution_id, worker_id)
        except LostLeaseError:
            log.warning("Lost lease for task %s, aborting phase1 success finalization", task_id)
            return
        except LifecycleAbortedError:
            log.warning("Execution %s aborted during phase1 success finalization", execution_id)
            return

        session.execute(
            pg_insert(SideEffect)
            .values(
                id=uuid.uuid4(),
                idempotency_key=idempotency_key,
                target=defn.name,
                status="SUCCEEDED",
                result=result,
            )
            .on_conflict_do_nothing(index_elements=["idempotency_key"])
        )
        committed = session.execute(
            select(SideEffect).where(SideEffect.idempotency_key == idempotency_key)
        ).scalar_one()

        if committed.result == result:
            log.info(
                "execution=%s  %s side effect committed (key=%s) result=%s",
                execution.id, defn.name, idempotency_key, result,
            )
        else:
            log.info(
                "execution=%s  %s side effect already existed (key=%s) — not re-executed",
                execution.id, defn.name, idempotency_key,
            )
        task.lease_expires_at = datetime.now(timezone.utc)  # type: ignore[assignment]
        # Validation is centralized in common/db.py


def execute_resumable_phase2(
    task_id: uuid.UUID,
    execution_id: uuid.UUID,
    related_seq: int,
    defn: ActivityDefinition,
    worker_id: str
) -> None:
    idempotency_key = f"{execution_id}:{related_seq}"
    
    with get_session() as session:
        try:
            task, execution = _fence_and_load(session, task_id, execution_id, worker_id)
        except LostLeaseError:
            log.warning("Lost lease for task %s, aborting phase2", task_id)
            return
        except LifecycleAbortedError:
            log.warning("Execution %s aborted during phase2 finalization", execution_id)
            return
            
        already_finished = session.execute(
            select(Task.id)
            .where(
                Task.execution_id == execution_id,
                Task.related_seq == related_seq,
                Task.status.in_(["DONE", "FAILED"]),
                Task.id != task.id
            )
            .limit(1)
        ).scalar_one_or_none()

        if already_finished:
            log.info("Task %s is a duplicate of already-finished task %s — skipping events", task_id, already_finished)
            task.status = "DONE"  # type: ignore[assignment]
            # Validation is centralized in common/db.py
            return
            
        if _is_stale_activity(session, execution, related_seq):
            task.status = "DONE"  # type: ignore[assignment]
            return

        try:
            side_effect = session.execute(
                select(SideEffect).where(SideEffect.idempotency_key == idempotency_key)
            ).scalar_one()
        
            last_seq = session.execute(
                select(Event.seq)
                .where(Event.execution_id == execution.id)
                .order_by(Event.seq.desc())
                .limit(1)
            ).scalar_one()
            seq_started   = last_seq + 1
            seq_completed = last_seq + 2
        
            session.add(Event(
                id=uuid.uuid4(), execution_id=execution.id, seq=seq_started,
                event_type="ActivityStarted", payload={"activity": defn.name},
            ))
            session.add(Event(
                id=uuid.uuid4(), execution_id=execution.id, seq=seq_completed,
                event_type="ActivityCompleted",
                payload={"activity": defn.name, "result": side_effect.result, "related_seq": related_seq},
            ))
            from perpetua.api.observability import ACTIVITY_COMPLETIONS
            ACTIVITY_COMPLETIONS.labels(activity_type=defn.name).inc()
            execution.current_seq = seq_completed
            from perpetua.engine import enqueue_workflow_task_if_needed
            enqueue_workflow_task_if_needed(session, execution.id)
            task.status = "DONE"  # type: ignore[assignment]
            # Validation is centralized in common/db.py
        except Exception as e:
            handle_activity_failure(session, task, execution, defn, e, original_status="RUNNING")
            return

        log.info(
            "execution=%s  %s completion recorded (seqs=%d,%d) result=%s",
            execution.id, defn.name, seq_started, seq_completed, side_effect.result,
        )
