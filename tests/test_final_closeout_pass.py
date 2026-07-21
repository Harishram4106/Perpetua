import uuid
from fastapi.testclient import TestClient
from sqlalchemy import select

from perpetua.api.main import app
from perpetua.common.db import get_session
from perpetua.common.models import (
    WorkflowExecution, Event, Task, Timer, ExecutionCheckpoint
)
from perpetua.common.reconciliation import run_reconciliation_sweep

from tests.conftest import TEST_ADMIN_HEADERS
client = TestClient(app, headers=TEST_ADMIN_HEADERS)

def test_get_execution_corrupt_checkpoint_no_crash(clean_db):
    """Verify that get_execution handles corrupted checkpoints without raising HTTP 500."""
    exec_id = uuid.uuid4()
    with get_session() as session:
        execution = WorkflowExecution(
            id=exec_id,
            workflow_type="biz",
            workflow_version="1",
            status="RUNNING",
            current_seq=1,
        )
        session.add(execution)
        session.add(Event(id=uuid.uuid4(), execution_id=exec_id, seq=1, event_type="WorkflowStarted", payload={}))
        
        # Add a corrupt checkpoint (fails to load / invalid json)
        session.add(ExecutionCheckpoint(
            execution_id=exec_id,
            checkpoint_seq=1,
            state_snapshot="invalid-json-{{"
        ))
        session.commit()
        
    response = client.get(f"/executions/{exec_id}")
    assert response.status_code == 200
    data = response.json()
    assert data["diagnosis"]["health"] == "CORRUPT_CHECKPOINT"
    assert data["patch_decisions"] == {}


def test_terminal_status_drift_auto_repair(clean_db):
    """Verify that running executions with terminal events in log are repaired to terminal status."""
    exec_id = uuid.uuid4()
    with get_session() as session:
        execution = WorkflowExecution(
            id=exec_id,
            workflow_type="biz",
            workflow_version="1",
            status="RUNNING",
            current_seq=2,
        )
        session.add(execution)
        session.add(Event(id=uuid.uuid4(), execution_id=exec_id, seq=1, event_type="WorkflowStarted", payload={}))
        session.add(Event(id=uuid.uuid4(), execution_id=exec_id, seq=2, event_type="WorkflowCompleted", payload={"result": {"success": True}}))
        
        # Add a leftover pending task
        task = Task(
            id=uuid.uuid4(),
            execution_id=exec_id,
            task_type="WORKFLOW_TASK",
            status="PENDING",
        )
        session.add(task)
        session.commit()
        
    with get_session() as session:
        result = run_reconciliation_sweep(session)
        assert result["auto_repairs_count"] >= 1
        session.commit()
        
    with get_session() as session:
        ex = session.get(WorkflowExecution, exec_id)
        assert ex.status == "COMPLETED"
        assert ex.terminal_reason == "{'success': True}"
        
        tasks = session.execute(select(Task).where(Task.execution_id == exec_id)).scalars().all()
        assert len(tasks) == 1
        assert tasks[0].status == "CANCELLED"


def test_task_event_mismatch_auto_repair(clean_db):
    """Verify that activity task status is repaired to DONE if the activity resolved in history."""
    exec_id = uuid.uuid4()
    task_id = uuid.uuid4()
    with get_session() as session:
        execution = WorkflowExecution(
            id=exec_id,
            workflow_type="biz",
            workflow_version="1",
            status="RUNNING",
            current_seq=3,
        )
        session.add(execution)
        session.add(Event(id=uuid.uuid4(), execution_id=exec_id, seq=1, event_type="WorkflowStarted", payload={}))
        session.add(Event(id=uuid.uuid4(), execution_id=exec_id, seq=2, event_type="ActivityScheduled", payload={"activity": "EchoActivity"}))
        session.add(Event(id=uuid.uuid4(), execution_id=exec_id, seq=3, event_type="ActivityCompleted", payload={"activity": "EchoActivity", "related_seq": 2, "result": {}}))
        
        # Task remains PENDING/RUNNING
        task = Task(
            id=task_id,
            execution_id=exec_id,
            task_type="ACTIVITY_TASK",
            status="PENDING",
            related_seq=2,
        )
        session.add(task)
        session.commit()
        
    with get_session() as session:
        result = run_reconciliation_sweep(session)
        assert result["auto_repairs_count"] >= 1
        session.commit()
        
    with get_session() as session:
        t = session.get(Task, task_id)
        assert t.status == "DONE"


def test_timer_status_mismatch_auto_repair(clean_db):
    """Verify that timer status is repaired to FIRED if TimerFired event exists in history."""
    exec_id = uuid.uuid4()
    timer_id = uuid.uuid4()
    from datetime import datetime, timezone
    with get_session() as session:
        execution = WorkflowExecution(
            id=exec_id,
            workflow_type="biz",
            workflow_version="1",
            status="RUNNING",
            current_seq=3,
        )
        session.add(execution)
        session.add(Event(id=uuid.uuid4(), execution_id=exec_id, seq=1, event_type="WorkflowStarted", payload={}))
        session.add(Event(id=uuid.uuid4(), execution_id=exec_id, seq=2, event_type="TimerScheduled", payload={"timer_id": str(timer_id), "fire_at": datetime.now(timezone.utc).isoformat()}))
        session.add(Event(id=uuid.uuid4(), execution_id=exec_id, seq=3, event_type="TimerFired", payload={"timer_id": str(timer_id)}))
        
        # Timer remains PENDING
        timer = Timer(
            id=timer_id,
            execution_id=exec_id,
            fire_at=datetime.now(timezone.utc),
            status="PENDING",
        )
        session.add(timer)
        session.commit()
        
    with get_session() as session:
        result = run_reconciliation_sweep(session)
        assert result["auto_repairs_count"] >= 1
        session.commit()
        
    with get_session() as session:
        tm = session.get(Timer, timer_id)
        assert tm.status == "FIRED"
