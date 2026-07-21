"""
Orchestrator process — lifecycle sweeps then scheduler-ordered task progression.

Priority order (each poll cycle, in order):
  1. sweep_expired_executions()   — deadline/timeout finalization
  2. sweep_cancelled_executions() — cancel finalization
  3. next_orchestrator_task()     — RESUMABLE_PHASE2 > WORKFLOW_TASK
  4. sweep_expired_tasks()        — LEASE_EXPIRED_NO_SE reclaim (dead workers)

Sweeps 1 and 2 are unconditional first because resource cleanup must
not be blocked by normal backlog depth. The task scheduler (3) handles
resumable phase-2 completions before new workflow tasks so that
already-committed side effects unblock forward progress without waiting
an extra poll cycle.  sweep_expired_tasks (4) runs last because it
re-enqueues work that other steps will then pick up.
"""
import signal
import threading
import time
import uuid

from sqlalchemy import select, func

from perpetua import engine
from perpetua import workflows  # noqa: F401 — populates WORKFLOW_REGISTRY with the deployed workflow definitions
from perpetua.common.db import get_session, engine as db_engine
from perpetua.common.models import Event, WorkflowExecution, Task, Timer
from perpetua.common.notify import TaskListener
from perpetua.common.scheduler import next_orchestrator_task

from perpetua.api.observability import setup_logging, setup_telemetry
from opentelemetry import trace
tracer = trace.get_tracer(__name__)

log = setup_logging("perpetua-orchestrator")
setup_telemetry("perpetua-orchestrator", engine=db_engine)

import os
POLL_INTERVAL    = float(os.environ.get("PERPETUA_ORCHESTRATOR_POLL_INTERVAL", "1.0"))
ORCHESTRATOR_ID  = f"orchestrator:{uuid.uuid4()}"




# ── Lifecycle sweeps ──────────────────────────────────────────────────────────

def sweep_expired_executions() -> bool:
    """Transition RUNNING executions past their deadline to TIMED_OUT."""
    with get_session() as session:
        execution = session.execute(
            select(WorkflowExecution)
            .where(
                WorkflowExecution.status == "RUNNING",
                WorkflowExecution.deadline_at < func.now(),
            )
            .limit(1)
            .with_for_update(skip_locked=True)
        ).scalar_one_or_none()

        if not execution:
            return False

        log.warning("Execution %s deadline exceeded — marking TIMED_OUT", execution.id)

        execution.status         = "TIMED_OUT"  # type: ignore
        execution.terminal_reason = "Execution deadline exceeded"  # type: ignore
        
        _cascade_cancel_children(session, execution.id)

        last_seq = session.execute(
            select(Event.seq)
            .where(Event.execution_id == execution.id)
            .order_by(Event.seq.desc())
            .limit(1)
        ).scalar_one()

        session.add(Event(
            id=uuid.uuid4(),
            execution_id=execution.id,
            seq=last_seq + 1,
            event_type="WorkflowTimedOut",
            payload={"reason": execution.terminal_reason},
        ))
        execution.current_seq = last_seq + 1  # type: ignore
        
        # Wake up parent if this timed out execution was a child
        from perpetua.engine import _wake_up_parent
        _wake_up_parent(session, execution, "ChildWorkflowFailed", {"child_execution_id": str(execution.id), "error": execution.terminal_reason})
        
        # Validation is now centralized in common/db.py
        return True


def sweep_cancelled_executions() -> bool:
    """Transition CANCEL_REQUESTED executions to CANCELLED."""
    with get_session() as session:
        execution = session.execute(
            select(WorkflowExecution)
            .where(WorkflowExecution.status == "CANCEL_REQUESTED")
            .limit(1)
            .with_for_update(skip_locked=True)
        ).scalar_one_or_none()

        if not execution:
            return False

        log.info("Execution %s CANCEL_REQUESTED — marking CANCELLED", execution.id)

        execution.status          = "CANCELLED"  # type: ignore
        execution.terminal_reason = "Execution was cancelled by user"  # type: ignore
        
        _cascade_cancel_children(session, execution.id)
        
        # Wake up parent if this cancelled execution was a child
        from perpetua.engine import _wake_up_parent
        _wake_up_parent(session, execution, "ChildWorkflowCancelled", {"child_execution_id": str(execution.id)})

        last_seq = session.execute(
            select(Event.seq)
            .where(Event.execution_id == execution.id)
            .order_by(Event.seq.desc())
            .limit(1)
        ).scalar_one()

        session.add(Event(
            id=uuid.uuid4(),
            execution_id=execution.id,
            seq=last_seq + 1,
            event_type="WorkflowCancelled",
            payload={"reason": execution.terminal_reason},
        ))
        execution.current_seq = last_seq + 1  # type: ignore
        # Validation is now centralized in common/db.py
        return True


def _cascade_cancel_children(session, parent_execution_id: uuid.UUID):
    children = session.execute(
        select(WorkflowExecution)
        .where(
            WorkflowExecution.parent_execution_id == parent_execution_id,
            WorkflowExecution.status == "RUNNING"
        )
        .with_for_update()
    ).scalars().all()
    
    for child in children:
        child.status = "CANCEL_REQUESTED"
        child.cancel_requested_at = func.now()

        last_seq = session.execute(
            select(Event.seq)
            .where(Event.execution_id == child.id)
            .order_by(Event.seq.desc())
            .limit(1)
        ).scalar_one()

        session.add(Event(
            id=uuid.uuid4(),
            execution_id=child.id,
            seq=last_seq + 1,
            event_type="WorkflowCancelRequested",
            payload={"reason": "Parent execution cancelled or timed out"},
        ))
        child.current_seq = last_seq + 1


def sweep_terminal_stranded_tasks() -> bool:
    """
    Finds any PENDING or RUNNING task attached to a terminal execution
    and marks it DONE so it doesn't pollute the task queue or get stuck forever.
    """
    with get_session() as session:
        task = session.execute(
            select(Task)
            .join(WorkflowExecution, Task.execution_id == WorkflowExecution.id)
            .where(
                WorkflowExecution.status.in_(["COMPLETED", "FAILED", "TIMED_OUT", "CANCELLED"]),
                Task.status.in_(["PENDING", "RUNNING"]),
            )
            .limit(1)
            .with_for_update(of=Task, skip_locked=True)
        ).scalar_one_or_none()

        if task:
            log.info("Task %s is stranded on terminal execution %s, marking DONE", task.id, task.execution_id)
            task.status = "DONE"
            return True
        return False


def sweep_expired_tasks() -> bool:
    """
    Reclaim expired-lease activity tasks with NO committed side effect.

    These represent dead workers that never committed a result.
    Reclaim means re-enqueueing for a retry, subject to max_attempts.

    This sweep runs AFTER the main scheduler pass so that normal
    RESUMABLE_PHASE2 reclaims (which are cheap) happen first.
    """
    from perpetua.worker.activity_runtime import handle_activity_failure, ACTIVITY_REGISTRY
    import sqlalchemy
    from perpetua.common.models import SideEffect

    with get_session() as session:
        task = session.execute(
            select(Task)
            .outerjoin(
                SideEffect,
                SideEffect.idempotency_key == func.concat(
                    func.cast(Task.execution_id, sqlalchemy.String),
                    ":",
                    func.cast(Task.related_seq, sqlalchemy.String),
                ),
            )
            .where(
                Task.task_type == "ACTIVITY_TASK",
                Task.status == "RUNNING",
                Task.lease_expires_at < func.now(),
                SideEffect.id.is_(None),
            )
            .order_by(Task.created_at.asc())
            .limit(1)
            .with_for_update(of=Task, skip_locked=True)
        ).scalar_one_or_none()

        if not task:
            return False

        execution = session.execute(
            select(WorkflowExecution)
            .where(WorkflowExecution.id == task.execution_id)
            .with_for_update()
        ).scalar_one()

        if execution.status != "RUNNING":
            log.info("Task %s expired but execution %s is not RUNNING, ignoring", task.id, execution.id)
            task.status = "DONE"
            return True

        events = session.execute(
            select(Event)
            .where(Event.execution_id == execution.id, Event.seq == task.related_seq)
        ).scalars().all()

        activity_name = next(
            (e.payload["activity"] for e in events if e.event_type == "ActivityScheduled"),
            None,
        )
        defn = ACTIVITY_REGISTRY.get(activity_name) if activity_name else None

        from perpetua.worker.activity_runtime import _is_stale_activity
        if _is_stale_activity(session, execution, task.related_seq):
            log.info("Task %s (seq %s) is stale, marking DONE without duplicate failure", task.id, task.related_seq)
            task.status = "DONE"
            return True

        log.warning(
            "Task %s (seq %s) lease expired without side effect — sweeping as timeout",
            task.id, task.related_seq,
        )
        handle_activity_failure(
            session, task, execution, defn,
            TimeoutError("Lease expired"), original_status="PENDING",
        )
        return True


def sweep_timers() -> bool:
    """
    Find mature timers, mark them FIRED, write TimerFired event,
    and enqueue a WORKFLOW_TASK to wake up the execution.

    SAFETY: skips timers belonging to terminal or CANCEL_REQUESTED executions.
    Without this guard, a timer that fires after its execution has been cancelled or
    timed-out would create a new WORKFLOW_TASK for a terminal execution, which the
    invariant layer would reject — crashing the orchestrator sweep loop.
    """
    with get_session() as session:
        # Only fire timers for executions that are still RUNNING
        # (not terminal, not CANCEL_REQUESTED which is about to become terminal)
        timer = session.execute(
            select(Timer)
            .join(WorkflowExecution, WorkflowExecution.id == Timer.execution_id)
            .where(
                Timer.status == "PENDING",
                Timer.fire_at <= func.now(),
                WorkflowExecution.status == "RUNNING",
            )
            .order_by(Timer.fire_at.asc())
            .limit(1)
            .with_for_update(skip_locked=True)
        ).scalar_one_or_none()

        if not timer:
            return False

        # Lock execution first to prevent race
        execution = session.execute(
            select(WorkflowExecution).where(WorkflowExecution.id == timer.execution_id).with_for_update()
        ).scalar_one()
        
        if execution.status != "RUNNING":
            log.info("Timer %s fired but execution %s is not RUNNING, skipping event", timer.id, timer.execution_id)
            timer.status = "FIRED"
            return True

        log.info("Timer %s (execution %s) fired", timer.id, timer.execution_id)
        
        # Verify the execution is actually waiting for THIS timer
        from perpetua.common.workflows import WorkflowStateView
        events = session.execute(
            select(Event)
            .where(Event.execution_id == execution.id)
            .order_by(Event.seq.asc())
        ).scalars().all()
        state_view = WorkflowStateView.build_from_events(execution, events)
        
        timer.status = "FIRED"
        
        if state_view.active_wait_type != "Timer" or state_view.active_wait_key != str(timer.id):
            log.info("Timer %s fired but execution %s is not actively waiting for it (active_wait=%s:%s), suppressing stale mutation", 
                     timer.id, timer.execution_id, state_view.active_wait_type, state_view.active_wait_key)
            return True

        with tracer.start_as_current_span("timer_fired") as span:
            span.set_attribute("execution_id", str(timer.execution_id))
            span.set_attribute("timer_id", str(timer.id))

            last_seq = session.execute(
                select(Event.seq)
                .where(Event.execution_id == timer.execution_id)
                .order_by(Event.seq.desc())
                .limit(1)
            ).scalar_one()

            next_seq = last_seq + 1
            session.add(Event(
                id=uuid.uuid4(),
                execution_id=timer.execution_id,
                seq=next_seq,
                event_type="TimerFired",
                payload={"timer_id": str(timer.id)},
            ))
            from perpetua.api.observability import TIMERS_FIRED
            TIMERS_FIRED.inc()

            execution.current_seq = next_seq
            engine.enqueue_workflow_task_if_needed(session, timer.execution_id)

        return True


# ── Scheduler-driven task progression ─────────────────────────────────────────

def run_once() -> bool:
    """
    Use the centralized scheduler to pick the next orchestrator task
    (RESUMABLE_PHASE2 before WORKFLOW_TASK) and advance it.
    """
    with get_session() as session:
        result = next_orchestrator_task(session)
        if result is None:
            return False

        task      = result.task
        is_phase2 = result.is_phase2
        execution_id = task.execution_id

        if is_phase2:
            # Resumable phase-2 reclaim: claim and dispatch via worker runtime
            from perpetua.worker.activity_runtime import ACTIVITY_REGISTRY, execute_resumable_phase2
            from datetime import timedelta

            # Verify side effect still exists before committing claim
            activity_name = session.execute(
                select(Event.payload)
                .where(
                    Event.execution_id == execution_id,
                    Event.seq == task.related_seq,
                    Event.event_type == "ActivityScheduled",
                )
            ).scalar_one_or_none()

            if activity_name is None:
                return False

            defn = ACTIVITY_REGISTRY.get(activity_name["activity"])
            if defn is None:
                return False

            task.status          = "RUNNING"         # type: ignore
            task.claimed_by      = ORCHESTRATOR_ID   # type: ignore
            task.claimed_at      = func.now()         # type: ignore
            task.last_heartbeat_at = func.now()       # type: ignore
            task.lease_expires_at  = func.now() + timedelta(seconds=30)  # type: ignore
            task.attempt += 1

            task_id_val     = task.id
            related_seq_val = task.related_seq

        else:
            # Standard WORKFLOW_TASK: advance via engine
            return engine.advance_once(session, execution_id, claimant_id=ORCHESTRATOR_ID)

    # Phase-2 runs outside the claim session
    if is_phase2:
        execute_resumable_phase2(
            task_id_val, execution_id, related_seq_val,
            defn, worker_id=ORCHESTRATOR_ID,
        )

    return True


# ── Main loop ─────────────────────────────────────────────────────────────────

def main() -> None:
    # Expose this process's Prometheus registry (timer/workflow counters live here).
    from prometheus_client import start_http_server
    try:
        start_http_server(int(os.environ.get("PERPETUA_ORCHESTRATOR_METRICS_PORT", "9102")))
    except OSError as e:
        # A metrics-port conflict must never take the process down.
        log.warning("Metrics server failed to bind (%s) — continuing without metrics endpoint", e)
    listener = TaskListener()

    # Graceful drain: SIGTERM finishes the current pass and exits cleanly.
    shutdown = threading.Event()

    def _handle_sigterm(signum, frame):
        log.info("Orchestrator %s received SIGTERM — finishing current pass then exiting", ORCHESTRATOR_ID)
        shutdown.set()

    signal.signal(signal.SIGTERM, _handle_sigterm)

    log.info(
        "Orchestrator %s started — LISTEN/NOTIFY dispatch with %.1fs poll fallback",
        ORCHESTRATOR_ID, POLL_INTERVAL,
    )
    while not shutdown.is_set():
        try:
            # Priority order within each poll cycle:
            # 1. Lifecycle sweeps (timeout / cancel) — always first
            # 2. Scheduler-driven task progression (RESUMABLE_PHASE2 > WORKFLOW_TASK)
            # 3. Expired-task sweep (dead worker reclaim — runs last, re-enqueues work)
            did_work = False
            did_work |= sweep_expired_executions()
            did_work |= sweep_cancelled_executions()
            did_work |= sweep_terminal_stranded_tasks()
            did_work |= sweep_timers()
            did_work |= run_once()
            did_work |= sweep_expired_tasks()

            if not did_work:
                # Wake immediately on task insert; time out at the poll
                # interval so timer/cancel/lease sweeps still run on schedule.
                listener.wait(POLL_INTERVAL)
        except Exception:
            log.exception("Orchestrator error — will retry")
            time.sleep(POLL_INTERVAL)


if __name__ == "__main__":
    main()
