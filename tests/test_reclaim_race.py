import uuid
import threading
import pytest
from datetime import datetime, timedelta, timezone
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from sqlalchemy import func, select

from perpetua.common.models import WorkflowExecution, Event, Task, SideEffect
from perpetua.worker.main import run_once, _scheduled_activity_payload
from perpetua.worker.activity_runtime import execute_resumable_phase2, ACTIVITY_REGISTRY

@pytest.fixture
def reclaim_state(db_engine):
    """
    Sets up a committed state representing a workflow execution that has
    successfully completed step 1 of ChargeActivity (side effect durable)
    but crashed/yielded before step 2 (no completion events yet).
    """
    execution_id = uuid.uuid4()
    
    with Session(db_engine) as session:
        execution = WorkflowExecution(
            id=execution_id,
            workflow_type="MyWorkflow",
            status="RUNNING",
            input={},
            current_seq=2
        )
        session.add(execution)
        
        session.add(Event(
            id=uuid.uuid4(), execution_id=execution_id, seq=1,
            event_type="WorkflowStarted", payload={"input": {}}
        ))
        
        session.add(Event(
            id=uuid.uuid4(), execution_id=execution_id, seq=2,
            event_type="ActivityScheduled", payload={"activity": "ChargeActivity"}
        ))
        
        task_id = uuid.uuid4()
        session.add(Task(
            id=task_id, execution_id=execution_id,
            task_type="ACTIVITY_TASK", status="RUNNING",
            related_seq=2,
            lease_expires_at=datetime.now(timezone.utc) - timedelta(hours=1)
        ))
        
        idempotency_key = f"{execution_id}:2"
        session.add(SideEffect(
            id=uuid.uuid4(),
            idempotency_key=idempotency_key,
            target="ChargeActivity",
            payload={"charge_id": "ch_123"},
            status="SUCCEEDED",
        ))
        
        session.commit()
    
    yield execution_id
    
    # Cleanup after test
    with Session(db_engine) as session:
        session.query(SideEffect).delete()
        session.query(Task).delete()
        session.query(Event).delete()
        session.query(WorkflowExecution).delete()
        session.commit()

def test_reclaim_race(db_engine, reclaim_state):
    """
    Proves that exactly one concurrent worker will successfully complete the RUNNING
    ChargeActivity task, and the final persisted state has no duplicates.
    """
    execution_id = reclaim_state
    barrier = threading.Barrier(2)
    results: list[bool | None] = [None, None]
    exceptions: list[Exception | None] = [None, None]
    
    def worker_thread(index):
        try:
            with Session(db_engine) as session:
                barrier.wait()
                processed = run_once()
                session.commit()
                results[index] = processed
        except Exception as e:
            exceptions[index] = e

    t1 = threading.Thread(target=worker_thread, args=(0,))
    t2 = threading.Thread(target=worker_thread, args=(1,))
    
    t1.start()
    t2.start()
    t1.join()
    t2.join()
    
    # Verify the correctness of the final persisted state
    with Session(db_engine) as session:
        events = session.execute(
            select(Event).where(Event.execution_id == execution_id).order_by(Event.seq)
        ).scalars().all()
        
        started_events = [e for e in events if e.event_type == "ActivityStarted"]
        completed_events = [e for e in events if e.event_type == "ActivityCompleted"]
        
        # Event log correctness
        assert not any(exceptions), exceptions; print("RESULTS", results); assert len(started_events) == 1, f"Expected exactly 1 ActivityStarted, got {len(started_events)}"
        assert len(completed_events) == 1, f"Expected exactly 1 ActivityCompleted, got {len(completed_events)}"
        
        tasks = session.execute(
            select(Task).where(Task.execution_id == execution_id).order_by(Task.created_at)
        ).scalars().all()
        
        # Task correctness
        activity_tasks = [t for t in tasks if t.task_type == "ACTIVITY_TASK"]
        assert len(activity_tasks) == 1, "Expected exactly 1 ACTIVITY_TASK"
        assert activity_tasks[0].status == "DONE", "The original ACTIVITY_TASK must be DONE"
        
        # Workflow progression correctness
        workflow_tasks = [t for t in tasks if t.task_type == "WORKFLOW_TASK"]
        assert len(workflow_tasks) == 1, "Expected exactly 1 newly enqueued WORKFLOW_TASK"
        assert workflow_tasks[0].status == "PENDING"
        
        # Side-effect correctness
        side_effects = session.execute(
            select(SideEffect).where(SideEffect.idempotency_key == f"{execution_id}:2")
        ).scalars().all()
        assert len(side_effects) == 1, "Expected exactly 1 side_effects row"

def weakened_run_once():
    """
    Test-local variant of the worker's run_once reclaim logic, BUT with the
    row-level lock (with_for_update(skip_locked=True)) intentionally removed
    from the initial Task selection to prove the race hazard is real.
    """
    from perpetua.common.db import get_session
    from perpetua.common.models import Task, WorkflowExecution
    from sqlalchemy import select
    
    with get_session() as session:
        # 2. Claim RUNNING (WEAKENED: NO LOCK)
        task = session.execute(
            select(Task)
            .where(
                Task.task_type == "ACTIVITY_TASK", 
                Task.status == "RUNNING",
                Task.lease_expires_at < func.now()
            )
            .order_by(Task.created_at.asc())
            .limit(1)
        ).scalar_one_or_none()

        if task is None:
            return False

        execution = session.execute(
            select(WorkflowExecution).where(WorkflowExecution.id == task.execution_id).with_for_update()
        ).scalar_one()
        activity_payload = _scheduled_activity_payload(session, execution.id, task.related_seq)
        activity_name = activity_payload["activity"]
        defn = ACTIVITY_REGISTRY.get(activity_name)
        if not defn or defn.mode.name != "LEASED_RESUMABLE":
            return False
            
        task.status = "RUNNING"
        task.claimed_by = "worker:test"
        task.claimed_at = func.now()
        task.last_heartbeat_at = func.now()
        task.lease_expires_at = func.now()
        
        task_id = task.id
        exec_id = execution.id
        rel_seq = task.related_seq
        session.commit()
        
    execute_resumable_phase2(task_id, exec_id, rel_seq, defn, worker_id="worker:test")
    return True

def test_reclaim_race_negative(db_engine, reclaim_state):
    """
    Negative verification: runs the same concurrent race against the weakened helper.
    Previously, this proved that without row locks, duplicate activity completions occurred.
    As of Phase 20, _is_stale_activity acts as a second layer of defense, so even the
    weakened version correctly suppresses duplicates.
    """
    execution_id = reclaim_state
    barrier = threading.Barrier(2)
    exceptions: list[Exception | None] = [None, None]
    results: list[bool | None] = [None, None]
    
    def worker_thread(index):
        try:
            with Session(db_engine) as session:
                barrier.wait()
                processed = weakened_run_once()
                session.commit()
                results[index] = processed
        except Exception as e:
            exceptions[index] = e

    t1 = threading.Thread(target=worker_thread, args=(0,))
    t2 = threading.Thread(target=worker_thread, args=(1,))
    
    t1.start()
    t2.start()
    t1.join()
    t2.join()
    
    from sqlalchemy.exc import OperationalError
    has_integrity_error = any(isinstance(e, (IntegrityError, OperationalError)) for e in exceptions)
    
    with Session(db_engine) as session:
        completed = session.execute(
            select(Event).where(Event.execution_id == execution_id, Event.event_type == "ActivityCompleted")
        ).scalars().all()
        
        # As of Phase 20, _is_stale_activity acts as a second layer of defense.
        # Even without the row lock in the outer task claim, the inner transaction 
        # detects that the workflow is no longer actively waiting on this activity,
        # and suppresses the duplicate completion event.
        if not has_integrity_error:
            assert len(completed) == 1, (
                f"Expected weakened version to produce exactly 1 completion due to "
                f"Phase 20 stale activity suppression, but found {len(completed)}. "
                f"Results: {results}, Exceptions: {exceptions}"
            )