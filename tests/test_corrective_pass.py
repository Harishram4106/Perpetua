import uuid
import pytest
from datetime import datetime, timezone
from perpetua.common.db import get_session
from perpetua.common.models import WorkflowExecution, Task

def test_central_validation_boundary():
    # Verify that get_session() intercepts and enforces invariants before commit
    with pytest.raises(RuntimeError, match="but cancel_requested_at is None"):
        with get_session() as session:
            ex = WorkflowExecution(
                id=uuid.uuid4(),
                status="CANCEL_REQUESTED",
                workflow_type="dummy",
                current_seq=0
            )
            session.add(ex)
            # Should fail during session.commit() inside get_session

def test_reconciliation_degraded_valid_state_is_allowed():
    # Verify that a dead-worker lease (RUNNING without claimed_by) is caught if modified to RUNNING without claimed_by,
    # but what if it's already in the DB and we only modify something else?
    
    with get_session() as session:
        ex = WorkflowExecution(
            id=uuid.uuid4(),
            status="RUNNING",
            workflow_type="dummy",
            current_seq=0
        )
        task = Task(
            id=uuid.uuid4(),
            execution_id=ex.id,
            task_type="WORKFLOW_TASK",
            status="RUNNING",
            claimed_by="worker-1",
            lease_expires_at=datetime.now(timezone.utc)
        )
        session.add(ex)
        session.add(task)
        session.flush()
        task_id = task.id
        
    # Now let's try to simulate force-expire-lease
    with get_session() as session:
        t = session.get(Task, task_id)
        # Push lease to the past (legal)
        t.lease_expires_at = datetime(2000, 1, 1, tzinfo=timezone.utc)
        # This should commit successfully without hitting invariant failures
        
    with get_session() as session:
        t = session.get(Task, task_id)
        assert t.lease_expires_at.year == 2000
