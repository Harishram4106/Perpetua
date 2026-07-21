"""
common/reconciliation.py — Runtime reconciliation, worker liveness, and auto-repair sweeps.

This module provides the runtime's control-plane sweep logic.
It evaluates worker liveness and repairs execution/task inconsistencies.
"""
import uuid
from datetime import datetime, timezone, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from perpetua.common.models import (
    WorkerRegistry,
    ReconciliationRun,
    ReconciliationFinding,
    WorkflowExecution,
    Task,
    SideEffect,
    Event,
    Timer,
)
from perpetua.common.diagnosis import (
    diagnose_execution,
    build_execution_snapshot,
    build_task_snapshot,
    build_side_effect_snapshot,
    build_timer_snapshot,
)


WORKER_HEALTH_STALE_THRESHOLD_SEC = 30
WORKER_HEALTH_DEAD_THRESHOLD_SEC = 120


def get_worker_liveness(last_heartbeat_at: datetime, now: datetime) -> str:
    """Derive worker liveness from its last heartbeat."""
    if last_heartbeat_at.tzinfo is None:
        last_heartbeat_at = last_heartbeat_at.replace(tzinfo=timezone.utc)
    
    delta_sec = (now - last_heartbeat_at).total_seconds()
    if delta_sec < WORKER_HEALTH_STALE_THRESHOLD_SEC:
        return "HEALTHY"
    elif delta_sec < WORKER_HEALTH_DEAD_THRESHOLD_SEC:
        return "STALE"
    else:
        return "DEAD"


def run_reconciliation_sweep(session: Session, mode: str = 'repair', limit: int = 1000, execution_id: uuid.UUID | None = None) -> dict[str, Any]:
    """
    Run a full reconciliation sweep across the system.
    Returns a summary of what was found and repaired.
    """
    now = datetime.now(timezone.utc)

    run = ReconciliationRun(
        id=uuid.uuid4(),
        started_at=now,
    )
    session.add(run)

    findings: list[ReconciliationFinding] = []
    auto_repairs = 0

    def add_finding(
        f_type: str, severity: str, action: str, details: dict,
        w_id=None, e_id=None, t_id=None
    ):
        findings.append(ReconciliationFinding(
            id=uuid.uuid4(),
            run_id=run.id,
            finding_type=f_type,
            severity=severity,
            action_taken=action,
            worker_id=w_id,
            execution_id=e_id,
            task_id=t_id,
            details=details,
            created_at=now,
        ))

    # PASS 1: Worker Liveness & Orphaned Leases
    workers = session.execute(select(WorkerRegistry)).scalars().all()
    dead_worker_ids = set()

    for w in workers:
        liveness = get_worker_liveness(w.last_heartbeat_at, now)
        if liveness == "DEAD":
            dead_worker_ids.add(w.worker_id)
            add_finding(
                "DEAD_WORKER", "WARNING", "OPERATOR_REQUIRED",
                {"last_heartbeat_at": str(w.last_heartbeat_at)},
                w_id=w.worker_id
            )
        elif liveness == "STALE":
            add_finding(
                "STALE_WORKER", "INFO", "OPERATOR_REQUIRED",
                {"last_heartbeat_at": str(w.last_heartbeat_at)},
                w_id=w.worker_id
            )

    if dead_worker_ids:
        # Find RUNNING tasks claimed by DEAD workers
        orphaned_tasks = session.execute(
            select(Task)
            .where(Task.status == "RUNNING")
            .where(Task.claimed_by.in_(dead_worker_ids))
            .with_for_update()
        ).scalars().all()

        for t in orphaned_tasks:
            old_claimed_by = t.claimed_by
            if mode == 'repair':
                t.lease_expires_at = now - timedelta(seconds=1)

            add_finding(
                "ORPHANED_LEASE", "WARNING", "AUTO_EXPIRED_LEASE",
                {"old_claimed_by": old_claimed_by},
                e_id=t.execution_id, t_id=t.id, w_id=old_claimed_by
            )
            auto_repairs += 1

    ex_diagnoses = {}
    q = select(WorkflowExecution)
    if execution_id:
        q = q.where(WorkflowExecution.id == execution_id)
    else:
        q = q.limit(limit)
    executions = session.execute(q).scalars().all()
    TERMINAL_STATUSES = {"COMPLETED", "FAILED", "TIMED_OUT", "CANCELLED"}

    for ex in executions:
        ex_tasks = session.execute(
            select(Task).where(Task.execution_id == ex.id)
        ).scalars().all()

        if ex.status in TERMINAL_STATUSES:
            # Check for leftover runnable tasks
            leftovers = [t for t in ex_tasks if t.status in ("PENDING", "RUNNING")]
            for t in leftovers:
                old_status = t.status
                if mode == 'repair':
                    t.status = "CANCELLED"
                add_finding(
                    "LEFTOVER_TASK", "WARNING", "AUTO_CANCELLED_TASK",
                    {"old_status": old_status, "execution_status": ex.status},
                    e_id=ex.id, t_id=t.id
                )
                auto_repairs += 1
        else:
            # Check for workflow task pollution: multiple active WORKFLOW_TASKs
            active_wf_tasks = [t for t in ex_tasks if t.task_type == "WORKFLOW_TASK" and t.status in ("PENDING", "RUNNING")]
            if len(active_wf_tasks) > 1:
                # Auto-repair: cancel all but the oldest
                active_wf_tasks.sort(key=lambda t: t.created_at)
                for t in active_wf_tasks[1:]:
                    old_status = t.status
                    if mode == 'repair':
                        t.status = "CANCELLED"
                    add_finding(
                        "LEFTOVER_TASK", "WARNING", "AUTO_CANCELLED_TASK",
                        {"reason": "Deduplicated active workflow task pollution", "old_status": old_status},
                        e_id=ex.id, t_id=t.id
                    )
                    auto_repairs += 1

            # RUNNING execution. Check if it's completely stuck.
            orm_ses = session.execute(
                select(SideEffect).where(SideEffect.idempotency_key.startswith(str(ex.id) + ":"))
            ).scalars().all()
            side_effects_snaps = [build_side_effect_snapshot(se) for se in orm_ses]

            # Build state_view from event log so diagnosis can detect
            # signal/timer/child waits (without this, executions that are
            # legitimately waiting but have no runnable tasks get
            # misclassified as STUCK).
            from perpetua.common.workflows import WorkflowStateView
            ex_events = session.execute(
                select(Event)
                .where(Event.execution_id == ex.id)
                .order_by(Event.seq.asc())
            ).scalars().all()
            state_view = WorkflowStateView.build_from_events(ex, ex_events)

            # Also load timer rows for a complete picture.
            ex_timers = session.execute(
                select(Timer).where(Timer.execution_id == ex.id)
            ).scalars().all()
            timer_snaps = [build_timer_snapshot(t) for t in ex_timers]

            ex_snap = build_execution_snapshot(ex, state_view)
            tasks_snaps = [build_task_snapshot(t) for t in ex_tasks]
            
            diag = diagnose_execution(
                ex_snap, tasks_snaps, side_effects_snaps,
                timers=timer_snaps, state_view=state_view, now=now,
                events=ex_events
            )
            ex_diagnoses[ex.id] = diag

            from perpetua.common.diagnosis import HEALTH_STUCK, HEALTH_STUCK_NO_RUNNABLE_WORK
            if diag.health in (HEALTH_STUCK, HEALTH_STUCK_NO_RUNNABLE_WORK):
                add_finding(
                    "STUCK_EXECUTION", "CRITICAL", "OPERATOR_REQUIRED",
                    {"derived_state": diag.derived_state},
                    e_id=ex.id
                )

    # PASS 4 — Side-Effect Outbox Integrity
    # For each execution, reconcile side-effect outbox rows against the event log.
    for ex in executions:
        TERMINAL_STATUSES = {"COMPLETED", "FAILED", "TIMED_OUT", "CANCELLED"}

        # Load side-effect rows for this execution (Phase 24: use execution_id FK where available,
        # fall back to idempotency_key prefix for pre-Phase-24 rows).
        se_rows = session.execute(
            select(SideEffect)
            .where(
                (SideEffect.execution_id == ex.id)
                | SideEffect.idempotency_key.startswith(str(ex.id) + ":")
            )
        ).scalars().all()

        # Load side-effect events to compare against rows.
        se_events = session.execute(
            select(Event)
            .where(Event.execution_id == ex.id)
            .where(Event.event_type == "SideEffectScheduled")
            .order_by(Event.seq.asc())
        ).scalars().all()

        # Build lookup maps.
        # Row key: idempotency_key (which encodes execution_id:event_seq)
        row_by_idem = {se.idempotency_key: se for se in se_rows}
        # Event key: "{execution_id}:{seq}" (same format as idempotency_key)
        expected_idem_keys = {f"{ex.id}:{e.seq}" for e in se_events}

        # 4a. RUNNING rows with expired lease → reset to FAILED_RETRYABLE so workers can reclaim.
        for se in se_rows:
            if se.status == "RUNNING" and se.lease_expires_at is not None:
                lease_exp = se.lease_expires_at
                if lease_exp.tzinfo is None:
                    lease_exp = lease_exp.replace(tzinfo=timezone.utc)
                else:
                    lease_exp = lease_exp.astimezone(timezone.utc)
                if lease_exp < now:
                    old_status = se.status
                    if mode == 'repair':
                        se.status = "FAILED_RETRYABLE"
                        se.claimed_by = None
                        se.lease_expires_at = now - timedelta(seconds=1)
                    add_finding(
                        "SIDE_EFFECT_EXPIRED_LEASE", "WARNING", "AUTO_RESET_TO_FAILED_RETRYABLE",
                        {"idempotency_key": se.idempotency_key, "old_status": old_status,
                         "execution_status": ex.status},
                        e_id=ex.id
                    )
                    auto_repairs += 1

        # 4b. Terminal execution with live (non-terminal) side-effect rows → auto-cancel.
        if ex.status in TERMINAL_STATUSES:
            for se in se_rows:
                if se.status not in ("SUCCEEDED", "FAILED_TERMINAL", "CANCELLED"):
                    old_status = se.status
                    se.status = "CANCELLED"
                    se.last_error = f"Execution terminated ({ex.status}); side effect cancelled by reconciliation"
                    se.lease_expires_at = None
                    add_finding(
                        "TERMINAL_EXEC_PENDING_SIDE_EFFECT", "WARNING", "AUTO_CANCELLED_SIDE_EFFECT",
                        {"idempotency_key": se.idempotency_key, "old_status": old_status,
                         "execution_status": ex.status},
                        e_id=ex.id
                    )
                    auto_repairs += 1

        # 4c. Orphaned rows / Contradictory Resumable State:
        # If an outbox row exists but has no matching SideEffectScheduled event,
        # it is either:
        # 1. An activity side effect (resumable activity). In this case, we expect
        #    a matching task in the tasks table (with related_seq == seq).
        #    If no matching task exists, or if the tasks are all failed/cancelled
        #    while execution is running, it is a CONTRADICTORY_RESUMABLE_STATE finding.
        # 2. A truly orphaned side effect row.
        for se in se_rows:
            if se.idempotency_key not in expected_idem_keys:
                parts = se.idempotency_key.rsplit(":", 1)
                try:
                    se_seq = int(parts[1]) if len(parts) == 2 else -1
                except ValueError:
                    se_seq = -1

                # Load tasks for this execution to check matching tasks
                ex_tasks = session.execute(
                    select(Task).where(Task.execution_id == ex.id)
                ).scalars().all()
                matching_tasks = [t for t in ex_tasks if t.related_seq == se_seq]

                if not matching_tasks:
                    add_finding(
                        "CONTRADICTORY_RESUMABLE_STATE", "CRITICAL", "OPERATOR_REQUIRED",
                        {"reason": "Durable side effect exists but no matching task found", "seq": se_seq},
                        e_id=ex.id
                    )
                elif all(t.status in ("FAILED", "CANCELLED") for t in matching_tasks) and ex.status == "RUNNING":
                    add_finding(
                        "CONTRADICTORY_RESUMABLE_STATE", "CRITICAL", "OPERATOR_REQUIRED",
                        {"reason": "Durable side effect exists but all matching tasks are FAILED/CANCELLED, and execution is RUNNING", "seq": se_seq},
                        e_id=ex.id
                    )


        # 4d. Missing rows: SideEffectScheduled event but no outbox row.
        for idem_key in expected_idem_keys:
            if idem_key not in row_by_idem:
                add_finding(
                    "MISSING_SIDE_EFFECT_ROW", "CRITICAL", "OPERATOR_REQUIRED",
                    {"idempotency_key": idem_key,
                     "reason": "SideEffectScheduled event exists but no outbox row found"},
                    e_id=ex.id
                )

        # ── PASS 5 ─────────────────────────────────────────────────────────────
        # PASS 5 — Signal History Integrity
        # Audit signal events in history for drift or contradiction.
        all_exec_events = session.execute(
            select(Event)
            .where(Event.execution_id == ex.id)
            .order_by(Event.seq.asc())
        ).scalars().all()

        received_events = [e for e in all_exec_events if e.event_type == "SignalReceived"]
        consumed_events = [e for e in all_exec_events if e.event_type == "SignalConsumed"]
        terminal_event = next((e for e in all_exec_events if e.event_type in ("WorkflowCompleted", "WorkflowFailed", "WorkflowTimedOut", "WorkflowCancelled")), None)

        received_ids = {str(e.id) for e in received_events}
        consumed_signal_ids = []

        # 5a. DUPLICATE_SIGNAL_CONSUMED: Multiple SignalConsumed events with same signal_id
        seen_consumed_ids = set()
        for e in consumed_events:
            sig_id = e.payload.get("signal_id")
            if sig_id:
                if sig_id in seen_consumed_ids:
                    add_finding(
                        "DUPLICATE_SIGNAL_CONSUMED", "CRITICAL", "OPERATOR_REQUIRED",
                        {"signal_id": sig_id, "reason": "Duplicate SignalConsumed event found in history"},
                        e_id=ex.id
                    )
                else:
                    seen_consumed_ids.add(sig_id)
                consumed_signal_ids.append(sig_id)

        # 5b. MISSING_SIGNAL_RECEIVED: SignalConsumed references a signal_id not in received_ids
        for sig_id in consumed_signal_ids:
            if sig_id not in received_ids:
                add_finding(
                    "MISSING_SIGNAL_RECEIVED", "CRITICAL", "OPERATOR_REQUIRED",
                    {"signal_id": sig_id, "reason": "SignalConsumed references a signal_id that was never received"},
                    e_id=ex.id
                )

        # 5c. UNBOUNDED_BUFFERED_SIGNALS: execution has > 50 unconsumed/buffered signals (warning)
        from perpetua.common.workflows import WorkflowStateView
        state_view = WorkflowStateView.build_from_events(ex, all_exec_events)
        if len(state_view.unconsumed_signals) > 50:
            add_finding(
                "UNBOUNDED_BUFFERED_SIGNALS", "WARNING", "OPERATOR_REQUIRED",
                {"count": len(state_view.unconsumed_signals), "reason": "Pathological unbounded buffered signals detected"},
                e_id=ex.id
            )

        # 5d. SIGNAL_POST_TERMINAL: SignalReceived/Consumed seq > terminal_event.seq
        if terminal_event:
            for e in received_events + consumed_events:
                if e.seq > terminal_event.seq:
                    add_finding(
                        "SIGNAL_POST_TERMINAL", "CRITICAL", "OPERATOR_REQUIRED",
                        {"event_type": e.event_type, "seq": e.seq, "terminal_seq": terminal_event.seq,
                         "reason": "Signal event appeared after workflow termination"},
                        e_id=ex.id
                    )

        # ── PASS 5b: Terminal Status Drift Auto-Repair ────────────────────────
        if ex.status == "RUNNING" and terminal_event is not None:
            # Map event type to status and reason
            target_status = "RUNNING"
            term_reason = "Repaired by reconciliation"
            if terminal_event.event_type == "WorkflowCompleted":
                target_status = "COMPLETED"
                term_reason = terminal_event.payload.get("result") or "Completed"
            elif terminal_event.event_type == "WorkflowFailed":
                target_status = "FAILED"
                term_reason = terminal_event.payload.get("reason") or "Failed"
            elif terminal_event.event_type == "WorkflowTimedOut":
                target_status = "TIMED_OUT"
                term_reason = terminal_event.payload.get("reason") or "Timed out"
            elif terminal_event.event_type == "WorkflowCancelled":
                target_status = "CANCELLED"
                term_reason = terminal_event.payload.get("reason") or "Cancelled"
            
            ex.status = target_status
            ex.terminal_reason = str(term_reason)
            
            # Immediately cancel leftover tasks for this now terminal execution
            leftover_tasks = session.execute(
                select(Task).where(Task.execution_id == ex.id, Task.status.in_(["PENDING", "RUNNING"]))
            ).scalars().all()
            for lt in leftover_tasks:
                lt.status = "CANCELLED"
            
            add_finding(
                "TERMINAL_STATUS_DRIFT", "CRITICAL", "TERMINAL_STATUS_REPAIRED",
                {"target_status": target_status, "reason": term_reason},
                e_id=ex.id
            )
            auto_repairs += 1

        # ── PASS 5c: Task Status Mismatch Auto-Repair ─────────────────────────
        if ex.status == "RUNNING":
            # For any pending or running task, check if the activity is completed/failed in event history.
            ex_tasks_mismatch = session.execute(
                select(Task).where(Task.execution_id == ex.id, Task.task_type == "ACTIVITY_TASK", Task.status.in_(["PENDING", "RUNNING"]))
            ).scalars().all()
            for t_mis in ex_tasks_mismatch:
                sv_activity = next((a for a in getattr(state_view, "activities", []) if a.scheduled_seq == t_mis.related_seq), None)
                if sv_activity and sv_activity.status in ("COMPLETED", "FAILED"):
                    t_mis.status = "DONE"
                    add_finding(
                        "TASK_EVENT_MISMATCH", "WARNING", "TASK_STATUS_REPAIRED",
                        {"related_seq": t_mis.related_seq, "old_status": t_mis.status},
                        e_id=ex.id, t_id=t_mis.id
                    )
                    auto_repairs += 1

        # ── PASS 5d: Timer Status Mismatch Auto-Repair ────────────────────────
        if ex.status == "RUNNING":
            ex_timers_mismatch = session.execute(
                select(Timer).where(Timer.execution_id == ex.id, Timer.status == "PENDING")
            ).scalars().all()
            for timer_mis in ex_timers_mismatch:
                sv_timer = next((st for st in getattr(state_view, "timers", []) if str(st.timer_id) == str(timer_mis.id)), None)
                if sv_timer and sv_timer.status == "FIRED":
                    timer_mis.status = "FIRED"
                    add_finding(
                        "TIMER_STATUS_DRIFT", "WARNING", "TIMER_STATUS_REPAIRED",
                        {"timer_id": str(timer_mis.id)},
                        e_id=ex.id
                    )
                    auto_repairs += 1

        # ── PASS 6 ────────────────---------------------------------------------
        # PASS 6 — Lost-Wakeup Detection and Repair
        if ex.status == "RUNNING":
            # Load tasks for this execution (excluding cached ones from previous sessions if needed,
            # but since we are in the same session, querying tasks is safe)
            ex_tasks = session.execute(
                select(Task).where(Task.execution_id == ex.id)
            ).scalars().all()

            active_workflow_task_exists = any(
                t.task_type == "WORKFLOW_TASK" and (
                    t.status == "PENDING" or
                    (t.status == "RUNNING" and (t.lease_expires_at is None or t.lease_expires_at >= now))
                )
                for t in ex_tasks
            )
            has_active_activity = any(
                t.task_type == "ACTIVITY_TASK" and t.status in ("PENDING", "RUNNING")
                for t in ex_tasks
            )

            # Refuse auto-repair for terminal, non-deterministic or corrupted executions
            diag = ex_diagnoses.get(ex.id)
            is_repairable = True
            if diag and diag.health in (
                "TERMINAL", "HEALTHY_TERMINAL", "NON_DETERMINISTIC_REPLAY",
                "MISSING_WORKFLOW_VERSION", "DRIFTED_SIGNAL_CORRUPTION",
                "CORRUPT_CHECKPOINT", "TERMINAL_CONTRADICTORY_ACTIVITY",
                "IRREPARABLE_OPERATOR_REQUIRED"
            ):
                is_repairable = False

            is_lost_wakeup = False
            reason = ""

            if is_repairable and not active_workflow_task_exists and not has_active_activity:
                if state_view.active_wait_type == "Signal":
                    # Check if matching signal is unconsumed/buffered
                    has_matching_sig = any(
                        sig["signal_name"] == state_view.active_wait_key
                        for sig in state_view.unconsumed_signals
                    )
                    if has_matching_sig:
                        is_lost_wakeup = True
                        reason = f"Execution is waiting on signal '{state_view.active_wait_key}', which has been received but no workflow task is pending"
                elif state_view.active_wait_type == "Timer":
                    # Check if timer fired in history
                    timer_fired = any(
                        e.event_type == "TimerFired" and e.payload.get("timer_id") == state_view.active_wait_key
                        for e in all_exec_events
                    )
                    if timer_fired:
                        is_lost_wakeup = True
                        reason = f"Execution is waiting on timer '{state_view.active_wait_key}', which has fired but no workflow task is pending"
                elif state_view.active_wait_type == "Activity":
                    # Check if activity resolved in history
                    act_resolved = any(
                        e.event_type in ("ActivityCompleted", "ActivityFailed") and str(e.payload.get("related_seq")) == state_view.active_wait_key
                        for e in all_exec_events
                    )
                    if act_resolved:
                        is_lost_wakeup = True
                        reason = f"Execution is waiting on activity seq '{state_view.active_wait_key}', which resolved but no workflow task is pending"
                elif state_view.active_wait_type == "Child":
                    # Check if child resolved in history
                    child_resolved = any(
                        e.event_type in ("ChildWorkflowCompleted", "ChildWorkflowFailed") and e.payload.get("child_execution_id") == state_view.active_wait_key
                        for e in all_exec_events
                    )
                    if child_resolved:
                        is_lost_wakeup = True
                        reason = f"Execution is waiting on child '{state_view.active_wait_key}', which resolved but no workflow task is pending"
                elif state_view.active_wait_type is None and len(all_exec_events) > 0:
                    # Not waiting, but no active tasks exist (stuck/stranded)
                    is_lost_wakeup = True
                    reason = "Execution has no active wait, but no workflow or activity tasks are pending/running"

            if is_lost_wakeup:
                # Auto-repair: enqueue a workflow task
                from perpetua.engine import enqueue_workflow_task_if_needed
                enqueue_workflow_task_if_needed(session, ex.id)
                add_finding(
                    "MISSING_WORKFLOW_WAKEUP", "WARNING", "AUTO_ENQUEUED_WORKFLOW_TASK",
                    {"reason": reason, "active_wait_type": state_view.active_wait_type, "active_wait_key": state_view.active_wait_key},
                    e_id=ex.id
                )
                auto_repairs += 1

    # Save findings
    for f in findings:
        session.add(f)

    run.finished_at = datetime.now(timezone.utc)
    run.findings_count = len(findings)
    run.auto_repairs_count = auto_repairs

    return {
        "run_id": str(run.id),
        "started_at": run.started_at.isoformat(),
        "finished_at": run.finished_at.isoformat(),
        "findings_count": run.findings_count,
        "auto_repairs_count": run.auto_repairs_count,
    }

