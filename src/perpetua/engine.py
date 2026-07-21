"""
Generic replay engine.

A workflow is a plain function `fn(ctx)` registered under a name. Each call
to `advance_once` re-runs the workflow function from the start against the
recorded event history (replay), and appends whatever new event the replay
produces: either the next ActivityScheduled command, a WorkflowCompleted
event, or (on a determinism mismatch) a non_deterministic_error event.

Activity calls are matched to history by POSITION (call index), not by
name, because two calls can share a name (see test_same_named_activities).
Since a workflow can only have one activity in flight at a time — a call to
ctx.activity() blocks until the corresponding result is available — the Nth
ActivityScheduled event always corresponds to the Nth ctx.activity() call,
and likewise for the Nth ActivityCompleted event.
"""
import logging
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from perpetua.common.models import WorkflowExecution, Event, Task, Timer, SideEffect
from perpetua.common.exceptions import StaleTaskException
from perpetua.common.workflows import (
    WORKFLOW_REGISTRY,
    ScheduleActivity,
    ScheduleSideEffect,
    CompleteWorkflow,
    FailWorkflow,
    AwaitActivityResult,
    ScheduleTimer,
    AwaitTimer,
    AwaitSignal,
    ConsumeSignal,
    StartChildWorkflow,
    AwaitChildWorkflow,
    EvaluatePatch,
    WorkflowRunner,
)

log = logging.getLogger(__name__)

def enqueue_workflow_task_if_needed(session: Session, execution_id: uuid.UUID) -> None:
    """
    Enqueue a PENDING WORKFLOW_TASK for this execution if one does not already exist.
    Guarantees at most one PENDING workflow task to prevent task pollution.
    """
    execution = session.get(WorkflowExecution, execution_id)
    if not execution:
        for obj in session.new:
            if isinstance(obj, WorkflowExecution) and obj.id == execution_id:
                execution = obj
                break
    if execution and execution.status in ("COMPLETED", "FAILED", "TIMED_OUT", "CANCELLED"):
        return

    # Check in-memory session.new first
    for obj in session.new:
        if (
            isinstance(obj, Task)
            and obj.execution_id == execution_id
            and obj.task_type == "WORKFLOW_TASK"
            and obj.status == "PENDING"
        ):
            return

    pending_exists = session.execute(
        select(Task)
        .where(
            Task.execution_id == execution_id,
            Task.task_type == "WORKFLOW_TASK",
            Task.status == "PENDING"
        )
        .limit(1)
        .with_for_update()
    ).scalar_one_or_none()

    if not pending_exists:
        session.add(Task(
            id=uuid.uuid4(),
            execution_id=execution_id,
            task_type="WORKFLOW_TASK",
            status="PENDING"
        ))

def advance_once(session: Session, execution_id: uuid.UUID, claimant_id: str | None = "orchestrator:system") -> bool:
    """
    Claim one PENDING (or lease-expired RUNNING) WORKFLOW_TASK for `execution_id` and advance it by one
    step. Returns True if a task was processed, False if there was nothing
    to do.
    """
    from sqlalchemy import or_, func
    from datetime import timedelta

    def check_lease():
        db_claimed_by = session.execute(
            select(Task.claimed_by).where(Task.id == task.id)
        ).scalar()
        if db_claimed_by != claimant_id:
            raise StaleTaskException(
                f"Task lease was lost or reclaimed by another worker (current={db_claimed_by}, ours={claimant_id})"
            )

    task = session.execute(
        select(Task)
        .where(
            Task.execution_id == execution_id,
            Task.task_type == "WORKFLOW_TASK",
            or_(
                Task.status == "PENDING",
                (Task.status == "RUNNING") & (Task.lease_expires_at < func.now())
            )
        )
        .order_by(Task.created_at.asc())
        .limit(1)
        .with_for_update(skip_locked=True)
    ).scalar_one_or_none()

    if task is None:
        return False

    exec_seq = session.execute(
        select(WorkflowExecution.current_seq).where(WorkflowExecution.id == execution_id)
    ).scalar()

    task.status = "RUNNING"
    task.claimed_by = claimant_id
    task.claimed_at = func.now()
    task.last_heartbeat_at = func.now()
    task.lease_expires_at = func.now() + timedelta(seconds=60)
    task.attempt += 1
    task.related_seq = exec_seq
    session.flush()

    execution = session.execute(
        select(WorkflowExecution).where(WorkflowExecution.id == execution_id).with_for_update()
    ).scalar_one()

    # Fail-fast check
    check_lease()

    # Stale runner detection
    if task.related_seq is not None and task.related_seq < execution.current_seq:
        log.info("task=%s is stale: task.related_seq=%s < execution.current_seq=%s. Skipping.",
                 task.id, task.related_seq, execution.current_seq)
        task.status = "DONE"
        return True

    if execution.status != "RUNNING":
        log.info("execution=%s is not RUNNING (status=%s), skipping task", execution_id, execution.status)
        task.status = "DONE"
        return True

    try:
        workflow_def = WORKFLOW_REGISTRY.get(execution.workflow_type, execution.workflow_version)
    except KeyError:
        log.error("execution=%s: Missing workflow version %s for type %s", execution_id, execution.workflow_version, execution.workflow_type)
        session.add(Event(
            id=uuid.uuid4(),
            execution_id=execution_id,
            seq=execution.current_seq + 1,
            event_type="missing_workflow_version_error",
            payload={"message": f"Missing workflow version {execution.workflow_version} for type {execution.workflow_type}"},
        ))
        execution.current_seq += 1
        execution.status = "FAILED"
        execution.terminal_reason = "Missing workflow version"
        check_lease()
        task.status = "DONE"
        return True

    from perpetua.common.models import ExecutionCheckpoint
    latest_checkpoint = session.execute(
        select(ExecutionCheckpoint)
        .where(ExecutionCheckpoint.execution_id == execution_id)
        .order_by(ExecutionCheckpoint.checkpoint_seq.desc())
        .limit(1)
    ).scalar_one_or_none()

    all_events = session.execute(
        select(Event).where(Event.execution_id == execution_id).order_by(Event.seq.asc())
    ).scalars().all()

    from perpetua.common.workflows import WorkflowStateView
    full_state_view = WorkflowStateView.build_from_events(execution, all_events)

    if latest_checkpoint:
        try:
            state_view = WorkflowStateView.from_json(latest_checkpoint.state_snapshot)
            if state_view.workflow_version != execution.workflow_version:
                raise ValueError(f"Checkpoint workflow_version '{state_view.workflow_version}' does not match execution '{execution.workflow_version}'")
            
            tail_events = [e for e in all_events if e.seq > latest_checkpoint.checkpoint_seq]
            state_view = WorkflowStateView.build_from_events(execution, tail_events, base_view=state_view)
            
            # Cross-validate to prevent checkpoint drift. Event truth wins.
            if state_view.to_json() != full_state_view.to_json():
                log.warning("execution=%s: Checkpoint state view mismatched with full event replay. Checkpoint discarded.", execution_id)
                state_view = full_state_view
            
            last_seq = all_events[-1].seq if all_events else latest_checkpoint.checkpoint_seq
        except Exception as exc:
            log.error("execution=%s: corrupt checkpoint seq %d: %s", execution_id, latest_checkpoint.checkpoint_seq, exc)
            session.add(Event(
                id=uuid.uuid4(),
                execution_id=execution_id,
                seq=execution.current_seq + 1,
                event_type="non_deterministic_error",
                payload={"message": f"Corrupt checkpoint seq {latest_checkpoint.checkpoint_seq}: {exc}"},
            ))
            execution.current_seq += 1
            execution.status = "FAILED"
            execution.terminal_reason = "Corrupt checkpoint"
            check_lease()
            task.status = "DONE"
            return True
    else:
        state_view = full_state_view
        last_seq = all_events[-1].seq if all_events else 0
    if execution.current_seq != last_seq:
        log.warning(
            "execution=%s: current_seq cache (%d) disagreed with event log (%d) — self-healing",
            execution_id, execution.current_seq, last_seq,
        )
    next_seq = last_seq + 1

    try:
        command = WorkflowRunner.evaluate(workflow_def, state_view)
    except ValueError as exc:
        # Non-determinism detected
        session.add(Event(
            id=uuid.uuid4(),
            execution_id=execution_id,
            seq=next_seq,
            event_type="non_deterministic_error",
            payload={"message": str(exc)},
        ))
        execution.current_seq = next_seq
        execution.status = "FAILED"
        execution.terminal_reason = "Non-determinism"
        check_lease()
        task.status = "DONE"
        return True

    if isinstance(command, ScheduleActivity):
        session.add(Event(
            id=uuid.uuid4(),
            execution_id=execution_id,
            seq=next_seq,
            event_type="ActivityScheduled",
            payload={"activity": command.activity_name, "input": command.input},
        ))
        execution.current_seq = next_seq
        session.add(Task(
            id=uuid.uuid4(),
            execution_id=execution_id,
            task_type="ACTIVITY_TASK",
            status="PENDING",
            related_seq=next_seq,
        ))
    elif isinstance(command, ScheduleSideEffect):
        TERMINAL_STATUSES = {"COMPLETED", "FAILED", "TIMED_OUT", "CANCELLED"}
        if execution.status in TERMINAL_STATUSES:
            # Execution became terminal between workflow evaluation and commit.
            # Do NOT persist this side-effect intent — the workflow is done.
            pass
        else:
            session.add(Event(
                id=uuid.uuid4(),
                execution_id=execution_id,
                seq=next_seq,
                event_type="SideEffectScheduled",
                payload={"target": command.target, "payload": command.payload, "logical_id": command.logical_id},
            ))
            execution.current_seq = next_seq
            # The SideEffect row is the outbox record for the side-effect worker.
            # execution_id enables terminal-workflow guards at delivery time.
            # max_attempts encodes the retry policy for this specific side effect.
            session.add(SideEffect(
                id=uuid.uuid4(),
                idempotency_key=f"{execution_id}:{next_seq}",
                execution_id=execution_id,
                target=command.target,
                payload=command.payload,
                status="PENDING",
                attempt=0,
                max_attempts=3,
            ))
            # Non-blocking: immediately schedule the next workflow step.
            enqueue_workflow_task_if_needed(session, execution_id)

    elif isinstance(command, CompleteWorkflow):
        session.add(Event(
            id=uuid.uuid4(),
            execution_id=execution_id,
            seq=next_seq,
            event_type="WorkflowCompleted",
            payload={"result": command.result},
        ))
        from perpetua.api.observability import WORKFLOW_COMPLETIONS
        WORKFLOW_COMPLETIONS.labels(workflow_type=execution.workflow_type).inc()
        execution.current_seq = next_seq
        execution.status = "COMPLETED"
        _wake_up_parent(session, execution, "ChildWorkflowCompleted", {"child_execution_id": str(execution_id), "result": command.result})
    elif isinstance(command, FailWorkflow):
        session.add(Event(
            id=uuid.uuid4(),
            execution_id=execution_id,
            seq=next_seq,
            event_type="WorkflowFailed",
            payload={"reason": command.reason},
        ))
        from perpetua.api.observability import WORKFLOW_FAILURES
        WORKFLOW_FAILURES.labels(workflow_type=execution.workflow_type).inc()
        execution.current_seq = next_seq
        execution.status = "FAILED"
        _wake_up_parent(session, execution, "ChildWorkflowFailed", {"child_execution_id": str(execution_id), "error": command.reason})
    elif isinstance(command, AwaitActivityResult):
        pass # activity in-flight — nothing new to append this step
    elif isinstance(command, ScheduleTimer):
        timer_id = str(uuid.uuid4())
        session.add(Event(
            id=uuid.uuid4(),
            execution_id=execution_id,
            seq=next_seq,
            event_type="TimerScheduled",
            payload={"timer_id": timer_id, "fire_at": command.fire_at.isoformat(), "logical_id": command.logical_id},
        ))
        execution.current_seq = next_seq
        session.add(Timer(
            id=uuid.UUID(timer_id),
            execution_id=execution_id,
            fire_at=command.fire_at,
            status="PENDING",
        ))
    elif isinstance(command, AwaitTimer):
        pass # timer is pending — orchestrator sweep will wake us up
    elif isinstance(command, AwaitSignal):
        if not state_view.is_waiting_for_signal:
            session.add(Event(
                id=uuid.uuid4(),
                execution_id=execution_id,
                seq=next_seq,
                event_type="SignalWaitStarted",
                payload={"signal_name": command.signal_name},
            ))
            execution.current_seq = next_seq
    elif isinstance(command, ConsumeSignal):
        session.add(Event(
            id=uuid.uuid4(),
            execution_id=execution_id,
            seq=next_seq,
            event_type="SignalConsumed",
            payload={"signal_id": command.signal_id, "signal_name": command.signal_name, "payload": command.payload},
        ))
        from perpetua.api.observability import SIGNALS_CONSUMED
        SIGNALS_CONSUMED.labels(signal_name=command.signal_name).inc()
        execution.current_seq = next_seq
        enqueue_workflow_task_if_needed(session, execution_id)
    elif isinstance(command, StartChildWorkflow):
        child_id = uuid.uuid4()
        session.add(Event(
            id=uuid.uuid4(),
            execution_id=execution_id,
            seq=next_seq,
            event_type="ChildWorkflowStarted",
            payload={"child_execution_id": str(child_id), "workflow_type": command.workflow_type, "version": command.version, "logical_id": command.logical_id},
        ))
        execution.current_seq = next_seq
        
        # Create the child execution
        child_exec = WorkflowExecution(
            id=child_id,
            workflow_type=command.workflow_type,
            workflow_version=command.version,
            status="RUNNING",
            input=command.input,
            current_seq=1,
            parent_execution_id=execution_id,
            parent_logical_step=command.logical_id,
        )
        session.add(child_exec)
        session.add(Event(
            id=uuid.uuid4(),
            execution_id=child_id,
            seq=1,
            event_type="WorkflowStarted",
            payload={"input": command.input},
        ))
        enqueue_workflow_task_if_needed(session, child_id)
        
        # Parent needs to re-evaluate to process the next step (e.g. AwaitChildWorkflow)
        enqueue_workflow_task_if_needed(session, execution_id)
    elif isinstance(command, AwaitChildWorkflow):
        pass # waiting for child to complete, parent wake up handles it
    elif isinstance(command, EvaluatePatch):
        # We can default to True for newly evaluated patches or look up a registry.
        # For Phase 12, we evaluate patches as True (enabled) by default.
        enabled = True
        session.add(Event(
            id=uuid.uuid4(),
            execution_id=execution_id,
            seq=next_seq,
            event_type="PatchEvaluated",
            payload={"patch_id": command.patch_id, "enabled": enabled},
        ))
        execution.current_seq = next_seq
        enqueue_workflow_task_if_needed(session, execution_id)

    check_lease()
    task.status = "DONE"
    
    # Checkpoint evaluation
    # If the workflow has processed more than 50 events since the last checkpoint,
    # and it is in a "safe" boundary (e.g., Await commands, or it just generated a command),
    # we can just rebuild the state view from the new events and save it.
    checkpoint_threshold = 50
    last_checkpoint_seq = latest_checkpoint.checkpoint_seq if latest_checkpoint else 0
    if execution.current_seq - last_checkpoint_seq >= checkpoint_threshold:
        # We fetch the exact events again to ensure we include the event we just added above.
        all_tail_events = session.execute(
            select(Event)
            .where(Event.execution_id == execution_id, Event.seq > last_checkpoint_seq)
            .order_by(Event.seq.asc())
        ).scalars().all()
        
        # We rebuild from the last checkpoint
        if latest_checkpoint:
            base_view = WorkflowStateView.from_json(latest_checkpoint.state_snapshot)
            updated_view = WorkflowStateView.build_from_events(execution, all_tail_events, base_view=base_view)
        else:
            updated_view = WorkflowStateView.build_from_events(execution, all_tail_events)
            
        session.add(ExecutionCheckpoint(
            execution_id=execution_id,
            checkpoint_seq=execution.current_seq,
            state_snapshot=updated_view.to_json(),
        ))
        
    return True


def _wake_up_parent(session: Session, child_exec: WorkflowExecution, event_type: str, payload: dict):
    if not child_exec.parent_execution_id:
        return
        
    parent = session.execute(
        select(WorkflowExecution).where(WorkflowExecution.id == child_exec.parent_execution_id).with_for_update()
    ).scalar_one_or_none()
    
    if not parent or parent.status != "RUNNING":
        # Parent is terminal or gone, skip wake up
        return
        
    # Verify the parent is actively waiting for THIS child
    from perpetua.common.workflows import WorkflowStateView
    events = session.execute(
        select(Event)
        .where(Event.execution_id == parent.id)
        .order_by(Event.seq.asc())
    ).scalars().all()
    state_view = WorkflowStateView.build_from_events(parent, events)
    
    if state_view.active_wait_type != "Child" or state_view.active_wait_key != str(child_exec.id):
        log.info("Child %s completed but parent %s is not actively waiting for it (active_wait=%s:%s), suppressing stale mutation",
                 child_exec.id, parent.id, state_view.active_wait_type, state_view.active_wait_key)
        return
        
    last_seq = events[-1].seq if events else 0
    
    next_seq = last_seq + 1
    session.add(Event(
        id=uuid.uuid4(),
        execution_id=parent.id,
        seq=next_seq,
        event_type=event_type,
        payload=payload,
    ))
    parent.current_seq = next_seq
    
    enqueue_workflow_task_if_needed(session, parent.id)
