import uuid
from sqlalchemy import select

from perpetua.common.db import get_session
from perpetua.common.models import (
    WorkflowExecution, Event, Task
)
from perpetua.engine import enqueue_workflow_task_if_needed, _wake_up_parent

def test_b30_1_terminal_immutability_enforced(clean_db):
    """Verify that enqueue_workflow_task_if_needed does not enqueue tasks on terminal executions."""
    statuses = ["COMPLETED", "FAILED", "TIMED_OUT", "CANCELLED"]
    
    for status in statuses:
        exec_id = uuid.uuid4()
        with get_session() as session:
            execution = WorkflowExecution(
                id=exec_id,
                workflow_type="biz",
                workflow_version="1",
                status=status,
                current_seq=1,
            )
            session.add(execution)
            session.add(Event(id=uuid.uuid4(), execution_id=exec_id, seq=1, event_type="WorkflowStarted", payload={}))
            session.commit()
            
        with get_session() as session:
            enqueue_workflow_task_if_needed(session, exec_id)
            session.commit()
            
        with get_session() as session:
            tasks = session.execute(
                select(Task).where(Task.execution_id == exec_id, Task.task_type == "WORKFLOW_TASK")
            ).scalars().all()
            assert len(tasks) == 0, f"Expected no workflow tasks for status {status}, but got {len(tasks)}"


def test_b30_2_parent_wakeup_deduplicated(clean_db):
    """Verify that parent wakeup enqueues are deduplicated and do not create duplicate workflow tasks."""
    parent_id = uuid.uuid4()
    child_id = uuid.uuid4()
    
    with get_session() as session:
        # Create parent execution
        parent = WorkflowExecution(
            id=parent_id,
            workflow_type="parent_wf",
            workflow_version="1",
            status="RUNNING",
            current_seq=2,
        )
        session.add(parent)
        session.add(Event(id=uuid.uuid4(), execution_id=parent_id, seq=1, event_type="WorkflowStarted", payload={}))
        
        # Parent is waiting for child child_id
        session.add(Event(id=uuid.uuid4(), execution_id=parent_id, seq=2, event_type="ChildWorkflowStarted", payload={
            "child_execution_id": str(child_id),
            "workflow_type": "child_wf",
            "version": "1",
            "logical_id": 0
        }))
        
        # Parent already has a PENDING workflow task
        task = Task(
            id=uuid.uuid4(),
            execution_id=parent_id,
            task_type="WORKFLOW_TASK",
            status="PENDING",
        )
        session.add(task)
        
        # Create child execution
        child = WorkflowExecution(
            id=child_id,
            workflow_type="child_wf",
            workflow_version="1",
            status="RUNNING",
            current_seq=1,
            parent_execution_id=parent_id,
            parent_logical_step=0,
        )
        session.add(child)
        session.add(Event(id=uuid.uuid4(), execution_id=child_id, seq=1, event_type="WorkflowStarted", payload={}))
        session.commit()
        
    # Trigger parent wakeup
    with get_session() as session:
        child_exec = session.get(WorkflowExecution, child_id)
        _wake_up_parent(session, child_exec, "ChildWorkflowCompleted", {"child_execution_id": str(child_id), "result": "ok"})
        session.commit()
        
    # Verify events and tasks on parent
    with get_session() as session:
        events = session.execute(
            select(Event).where(Event.execution_id == parent_id).order_by(Event.seq)
        ).scalars().all()
        assert events[-1].event_type == "ChildWorkflowCompleted"
        
        # Parent should still have exactly ONE pending workflow task (deduplicated!)
        tasks = session.execute(
            select(Task).where(Task.execution_id == parent_id, Task.task_type == "WORKFLOW_TASK")
        ).scalars().all()
        assert len(tasks) == 1
        assert tasks[0].status == "PENDING"
