"""
common/invariants.py — Central engine invariants checker.

This module enforces strict consistency rules for the engine state, preventing 
impossible or dangerous transitions.

States are modeled as:
1. Forbidden: Mathematically impossible or logically corrupt state (aborts commit).
2. Degraded-but-Valid: Transitional states (like expired leases, leftover tasks in terminal executions before sweep) that reconciliation handles.
3. Healthy: Normal operating state.
"""
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import get_history
from perpetua.common.models import WorkflowExecution, Task
from perpetua.common.diagnosis import TERMINAL_STATUSES

def assert_execution_consistency(execution: WorkflowExecution) -> None:
    """Ensure the execution state is internally consistent (Forbidden check)."""
    # 1. Cancelled semantics
    if execution.status == "CANCEL_REQUESTED" and execution.cancel_requested_at is None:
        raise RuntimeError(f"Execution {execution.id} is CANCEL_REQUESTED but cancel_requested_at is None")

    # 2. Terminal executions
    if execution.status in TERMINAL_STATUSES:
        if execution.terminal_reason is None and execution.status != "COMPLETED":
            # Just a sanity check: normally FAILED/CANCELLED/TIMED_OUT should have a reason, though not strictly DB-enforced.
            pass

def assert_task_consistency(task: Task, execution: WorkflowExecution, is_new: bool, is_status_changed: bool) -> None:
    """Ensure the task state is internally consistent and legal for the execution."""
    if task.execution_id != execution.id:
        raise ValueError(f"Task {task.id} belongs to execution {task.execution_id}, but execution {execution.id} provided")
    
    # 1. Execution Lifecycle Restrictions
    # You cannot schedule NEW work or transition a task to RUNNING/PENDING if the execution is terminal.
    # (Leftover tasks exist, but they are NOT new, and we don't transition them TO Running).
    if execution.status in TERMINAL_STATUSES:
        if is_new and task.status in ("PENDING", "RUNNING"):
            raise RuntimeError(f"Cannot create new {task.status} task {task.id} for terminal execution {execution.id}")
        
        if is_status_changed and task.status in ("PENDING", "RUNNING"):
            raise RuntimeError(
                f"Execution {execution.id} is terminal ({execution.status}). "
                f"Mutating task {task.id} to non-terminal status {task.status} is forbidden."
            )

    # 2. Leased State Metadata (Worker/Lease Constraints)
    if task.status == "RUNNING" and task.claimed_by is None:
        raise RuntimeError(
            f"Task {task.id} is RUNNING but has no active lease (claimed_by is None). "
            f"A task cannot execute without an owner."
        )
        
    if task.claimed_by is not None and task.lease_expires_at is None:
        raise RuntimeError(f"Task {task.id} has claimed_by={task.claimed_by} but missing lease_expires_at")


def validate_session_state(session: Session) -> None:
    """
    Central validation boundary. 
    Intercepts any modified WorkflowExecution or Task before commit.
    """
    dirty_or_new = session.new.union(session.dirty)
    
    # Validate Executions first
    for obj in dirty_or_new:
        if isinstance(obj, WorkflowExecution):
            assert_execution_consistency(obj)
            
    # Validate Tasks
    for obj in dirty_or_new:
        if isinstance(obj, Task):
            execution = session.get(WorkflowExecution, obj.execution_id)
            if execution:
                is_new = obj in session.new
                hist = get_history(obj, 'status')
                is_status_changed = bool(hist.has_changes())
                assert_task_consistency(obj, execution, is_new=is_new, is_status_changed=is_status_changed)
