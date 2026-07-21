import uuid
import pytest
from perpetua.common.models import WorkflowExecution, Task
from perpetua.common.invariants import assert_task_consistency, assert_execution_consistency

def test_assert_task_consistency():
    execution = WorkflowExecution(id=uuid.uuid4(), status="RUNNING")
    
    # Matching execution_id
    task = Task(id=uuid.uuid4(), execution_id=execution.id, status="PENDING")
    assert_task_consistency(task, execution, is_new=True, is_status_changed=False) # should pass
    
    # Mismatched execution_id
    task_mismatched = Task(id=uuid.uuid4(), execution_id=uuid.uuid4(), status="PENDING")
    with pytest.raises(ValueError, match="belongs to execution"):
        assert_task_consistency(task_mismatched, execution, is_new=True, is_status_changed=False)
        
    # Terminal execution prevents new non-terminal tasks
    execution.status = "COMPLETED"
    with pytest.raises(RuntimeError, match="Cannot create new PENDING task"):
        assert_task_consistency(task, execution, is_new=True, is_status_changed=False)
        
    # Terminal execution prevents mutating task to non-terminal
    with pytest.raises(RuntimeError, match="is forbidden"):
        assert_task_consistency(task, execution, is_new=False, is_status_changed=True)
        
    # Terminal execution allows mutating task to terminal (e.g. CANCELLED by reconciliation)
    task.status = "CANCELLED"
    assert_task_consistency(task, execution, is_new=False, is_status_changed=True) # should pass
    
    execution.status = "RUNNING"
    # RUNNING task without claimed_by
    task.status = "RUNNING"
    task.claimed_by = None
    with pytest.raises(RuntimeError, match="but has no active lease"):
        assert_task_consistency(task, execution, is_new=False, is_status_changed=True)
        
    # claimed_by without lease_expires_at
    task.claimed_by = "worker-1"
    task.lease_expires_at = None
    with pytest.raises(RuntimeError, match="missing lease_expires_at"):
        assert_task_consistency(task, execution, is_new=False, is_status_changed=False)
        
def test_assert_execution_consistency():
    execution = WorkflowExecution(id=uuid.uuid4(), status="CANCEL_REQUESTED", cancel_requested_at=None)
    with pytest.raises(RuntimeError, match="but cancel_requested_at is None"):
        assert_execution_consistency(execution)
