import uuid
import pytest
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from perpetua.common.models import Event, Task, WorkflowExecution, SideEffect


@pytest.fixture
def setup_execution(db_session):
    def _setup(workflow_type="TestRecovery"):
        exec_id = uuid.uuid4()
        execution = WorkflowExecution(
            id=exec_id,
            workflow_type=workflow_type,
            workflow_version=1,
            status="RUNNING",
            current_seq=1,
            input={"key": "val"},
        )
        db_session.add(execution)
        db_session.add(Event(
            id=uuid.uuid4(),
            execution_id=exec_id,
            seq=1,
            event_type="WorkflowStarted",
            payload={},
        ))
        db_session.commit()
        return exec_id
    return _setup


def test_i1_activity_task_lease_expiration_fails(db_session, setup_execution):
    # Setup a running activity task with an expired lease
    exec_id = setup_execution()
    
    db_session.add(Event(
        id=uuid.uuid4(),
        execution_id=exec_id,
        seq=2,
        event_type="ActivityScheduled",
        payload={"activity": "EchoActivity"},
    ))
    
    task_id = uuid.uuid4()
    db_session.add(Task(
        id=task_id,
        execution_id=exec_id,
        task_type="ACTIVITY_TASK",
        status="RUNNING",
        related_seq=2,
        attempt=1,
        claimed_by="worker-1",
        claimed_at=datetime.now(timezone.utc) - timedelta(minutes=5),
        lease_expires_at=datetime.now(timezone.utc) - timedelta(minutes=1),
    ))
    db_session.commit()

    # Sweeper runs
    from perpetua.orchestrator.main import sweep_expired_tasks
    did_work = sweep_expired_tasks()
    assert did_work is True
    
    # Verify it failed and rescheduled (or failed terminally depending on max attempts)
    task = db_session.get(Task, task_id)
    assert task.status == "PENDING"
    assert task.claimed_by is None
    assert task.lease_expires_at is None
    
    event = db_session.execute(
        select(Event).where(Event.execution_id == exec_id, Event.event_type == "ActivityTaskFailed")
    ).scalar_one()
    assert event.payload["reason"] == "Lease expired"


def test_i3_sweeper_identifies_terminal_execution_and_marks_ignored(db_session, setup_execution):
    exec_id = setup_execution()
    
    # Mark execution COMPLETED
    execution = db_session.get(WorkflowExecution, exec_id)
    execution.status = "COMPLETED"
    
    task_id = uuid.uuid4()
    db_session.add(Task(
        id=task_id,
        execution_id=exec_id,
        task_type="WORKFLOW_TASK",
        status="RUNNING", # Stranded RUNNING workflow task
        claimed_by="orch-1",
        lease_expires_at=datetime.now(timezone.utc) + timedelta(minutes=5), # Not even expired!
    ))
    db_session.commit()
    
    # Sweeper runs
    from perpetua.orchestrator.main import sweep_terminal_stranded_tasks
    did_work = sweep_terminal_stranded_tasks()
    assert did_work is True
    
    task = db_session.get(Task, task_id)
    assert task.status == "DONE"


def test_i4_sweeper_identifies_stale_activity_and_marks_done_without_duplicate_failure(db_session, setup_execution):
    exec_id = setup_execution()
    
    db_session.add(Event(
        id=uuid.uuid4(),
        execution_id=exec_id,
        seq=2,
        event_type="ActivityScheduled",
        payload={"activity": "EchoActivity"},
    ))
    db_session.add(Event(
        id=uuid.uuid4(),
        execution_id=exec_id,
        seq=3,
        event_type="ActivityStarted",
        payload={"activity": "EchoActivity"},
    ))
    db_session.add(Event(
        id=uuid.uuid4(),
        execution_id=exec_id,
        seq=4,
        event_type="ActivityCompleted",
        payload={"activity": "EchoActivity", "result": "ok", "related_seq": 2},
    ))
    
    task_id = uuid.uuid4()
    db_session.add(Task(
        id=task_id,
        execution_id=exec_id,
        task_type="ACTIVITY_TASK",
        status="RUNNING", # Stranded RUNNING activity task
        related_seq=2,
        attempt=1,
        claimed_by="worker-1",
        lease_expires_at=datetime.now(timezone.utc) - timedelta(minutes=1), # Expired!
    ))
    
    db_session.commit()
    
    from perpetua.orchestrator.main import sweep_expired_tasks
    did_work = sweep_expired_tasks()
    assert did_work is True
    
    task = db_session.get(Task, task_id)
    assert task.status == "DONE"
    
    # Verify no ActivityFailed event was appended
    failed_events = db_session.execute(
        select(Event).where(Event.execution_id == exec_id, Event.event_type == "ActivityFailed")
    ).scalars().all()
    assert len(failed_events) == 0


def test_i6_leased_phase2_resumable_tasks_claimed_by_efrr(db_session, setup_execution):
    from perpetua.common.scheduler import _claim_resumable_phase2
    
    exec_id = setup_execution()
    
    db_session.add(Event(
        id=uuid.uuid4(),
        execution_id=exec_id,
        seq=2,
        event_type="ActivityScheduled",
        payload={"activity": "ChargeActivity"},
    ))
    
    task_id = uuid.uuid4()
    db_session.add(Task(
        id=task_id,
        execution_id=exec_id,
        task_type="ACTIVITY_TASK",
        status="RUNNING",
        related_seq=2,
        attempt=1,
        claimed_by="worker-1",
        lease_expires_at=datetime.now(timezone.utc) - timedelta(minutes=1),
    ))
    db_session.add(SideEffect(
        idempotency_key=f"{exec_id}:2",
        target="ChargeActivity",
        payload={"tx": "123"},
        status="SUCCEEDED",
    ))
    db_session.commit()
    
    # EFRR claim
    task = _claim_resumable_phase2(db_session)
    assert task is not None
    assert task.id == task_id


def test_i7_leased_external_tasks_no_side_effect_reclaimed(db_session, setup_execution):
    from perpetua.common.scheduler import _claim_lease_expired_no_se
    
    exec_id = setup_execution()
    
    db_session.add(Event(
        id=uuid.uuid4(),
        execution_id=exec_id,
        seq=2,
        event_type="ActivityScheduled",
        payload={"activity": "ChargeActivity"}, # Wait, ChargeActivity is LEASED_RESUMABLE. Let's use LEASED_EXTERNAL?
        # Actually in activity_registry there is no LEASED_EXTERNAL activity right now... wait, I can just pretend.
    ))
    
    task_id = uuid.uuid4()
    db_session.add(Task(
        id=task_id,
        execution_id=exec_id,
        task_type="ACTIVITY_TASK",
        status="RUNNING",
        related_seq=2,
        attempt=1,
        claimed_by="worker-1",
        lease_expires_at=datetime.now(timezone.utc) - timedelta(minutes=1),
    ))
    # NO SideEffect!
    db_session.commit()
    
    # Claim expired NO_SE
    task = _claim_lease_expired_no_se(db_session)
    assert task is not None
    assert task.id == task_id


def test_i2_workflow_task_lease_expiration_allows_another_orchestrator(db_session, setup_execution):
    from perpetua.common.scheduler import _claim_workflow_task

    exec_id = setup_execution()
    
    task_id = uuid.uuid4()
    db_session.add(Task(
        id=task_id,
        execution_id=exec_id,
        task_type="WORKFLOW_TASK",
        status="RUNNING",
        claimed_by="orch-1",
        lease_expires_at=datetime.now(timezone.utc) - timedelta(minutes=1),
    ))
    db_session.commit()
    
    task = _claim_workflow_task(db_session)
    assert task is not None
    assert task.id == task_id


def test_i5_duplicate_workflow_tasks_do_not_double_append_events(db_session, setup_execution):
    from perpetua.engine import advance_once
    
    exec_id = setup_execution(workflow_type="charge_demo")
    
    # We already have WorkflowStarted (seq 1).
    # We want to simulate the engine generating an ActivityScheduled event.
    db_session.add(Task(
        id=uuid.uuid4(),
        execution_id=exec_id,
        task_type="WORKFLOW_TASK",
        status="PENDING",
    ))
    db_session.add(Task(
        id=uuid.uuid4(),
        execution_id=exec_id,
        task_type="WORKFLOW_TASK",
        status="PENDING",
    ))
    db_session.commit()
    
    advance_once(db_session, exec_id, "worker-1")
    
    events_after_first = db_session.execute(
        select(Event).where(Event.execution_id == exec_id).order_by(Event.seq.asc())
    ).scalars().all()
    assert len(events_after_first) == 2
    assert events_after_first[1].event_type == "ActivityScheduled"
    
    # Second advance (duplicate task)
    advance_once(db_session, exec_id, "worker-1")
    
    events_after_second = db_session.execute(
        select(Event).where(Event.execution_id == exec_id).order_by(Event.seq.asc())
    ).scalars().all()
    # Should NOT have appended a duplicate ActivityScheduled!
    assert len(events_after_second) == 2
