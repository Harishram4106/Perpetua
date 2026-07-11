import uuid
from sqlalchemy import select

from common.models import WorkflowExecution, Event
import engine
from orchestrator.main import sweep_cancelled_executions
from api.main import app
from fastapi.testclient import TestClient

from tests.conftest import TEST_ADMIN_HEADERS
client = TestClient(app, headers=TEST_ADMIN_HEADERS)

def test_child_workflow_happy_path(db_session):
    # Register demo workflows first, they are registered in child_demo.py
    import workflows.child_demo
    
    # Start parent workflow
    response = client.post("/workflows/start", json={
        "workflow_type": "parent_workflow",
        "workflow_version": "1",
        "input": {}
    })
    assert response.status_code == 201
    parent_id = response.json()["id"]
    parent_uuid = uuid.UUID(parent_id)

    # 1. Advance parent to start child
    assert engine.advance_once(db_session, parent_uuid) == True
    
    # Parent should be RUNNING and emit ChildWorkflowStarted
    parent_exec = db_session.get(WorkflowExecution, parent_uuid)
    assert parent_exec.status == "RUNNING"
    
    events = db_session.execute(select(Event).where(Event.execution_id == parent_uuid).order_by(Event.seq)).scalars().all()
    assert events[-1].event_type == "ChildWorkflowStarted"
    
    # 2. Child should be created
    child_id = uuid.UUID(events[-1].payload["child_execution_id"])
    child_exec = db_session.get(WorkflowExecution, child_id)
    assert child_exec is not None
    assert child_exec.status == "RUNNING"
    assert child_exec.parent_execution_id == parent_uuid
    
    # 3. Advance parent again - should suspend on AwaitChildWorkflow
    # Since child is running, parent won't emit new events but it processes AwaitChildWorkflow
    assert engine.advance_once(db_session, parent_uuid) == True

    # Now there are no WORKFLOW_TASKs for the parent
    assert engine.advance_once(db_session, parent_uuid) == False

    # 4. Advance child to start and complete (simple child doesn't use activities)
    assert engine.advance_once(db_session, child_id) == True # evaluates simple child, issues CompleteWorkflow
    
    # Child is complete
    child_exec = db_session.get(WorkflowExecution, child_id)
    assert child_exec.status == "COMPLETED"
    
    # Parent should have received ChildWorkflowCompleted
    events = db_session.execute(select(Event).where(Event.execution_id == parent_uuid).order_by(Event.seq)).scalars().all()
    assert events[-1].event_type == "ChildWorkflowCompleted"
    
    # 5. Advance parent (now child is complete, continues to start second child)
    assert engine.advance_once(db_session, parent_uuid) == True
    events = db_session.execute(select(Event).where(Event.execution_id == parent_uuid).order_by(Event.seq)).scalars().all()
    assert events[-1].event_type == "ChildWorkflowStarted"
    
    # 6. Second child is created and runs
    child2_id = uuid.UUID(events[-1].payload["child_execution_id"])
    assert engine.advance_once(db_session, child2_id) == True # evaluates failing child
    
    child2_exec = db_session.get(WorkflowExecution, child2_id)
    assert child2_exec.status == "FAILED"
    
    # 7. Parent receives ChildWorkflowFailed, catches exception, and completes
    events = db_session.execute(select(Event).where(Event.execution_id == parent_uuid).order_by(Event.seq)).scalars().all()
    assert events[-1].event_type == "ChildWorkflowFailed"
    
    assert engine.advance_once(db_session, parent_uuid) == True
    
    parent_exec = db_session.get(WorkflowExecution, parent_uuid)
    assert parent_exec.status == "COMPLETED"
    
    events = db_session.execute(select(Event).where(Event.execution_id == parent_uuid).order_by(Event.seq)).scalars().all()
    assert events[-1].event_type == "WorkflowCompleted"
    assert events[-1].payload["result"]["result1"] == "Hello, Child1!"
    assert events[-1].payload["result"]["error2"] == "This child is destined to fail"

def test_child_workflow_cancel_cascade(db_session):
    import workflows.child_demo
    
    # Custom parent that starts looping child
    def cancel_cascade_parent(ctx):
        ctx.child_workflow("looping_child_workflow", {})
        
    from common.workflows import WorkflowDefinition, WORKFLOW_REGISTRY
    WORKFLOW_REGISTRY.register(WorkflowDefinition("cancel_cascade_parent", cancel_cascade_parent))

    response = client.post("/workflows/start", json={
        "workflow_type": "cancel_cascade_parent",
        "workflow_version": "1",
        "input": {}
    })
    parent_uuid = uuid.UUID(response.json()["id"])
    
    # Advance parent -> starts child
    engine.advance_once(db_session, parent_uuid)
    
    events = db_session.execute(select(Event).where(Event.execution_id == parent_uuid).order_by(Event.seq)).scalars().all()
    child_id = uuid.UUID(events[-1].payload["child_execution_id"])
    
    # Advance child -> suspends on Timer
    engine.advance_once(db_session, child_id)
    
    # Commit so other connections (FastAPI / orchestrator sweeps) can see the changes and grab locks
    db_session.commit()
    
    # Cancel parent
    res = client.post(f"/executions/{parent_uuid}/cancel")
    assert res.status_code == 200
    
    # Orchestrator sweeps
    while sweep_cancelled_executions():
        pass
    
    # Both should be CANCELLED
    parent_exec = db_session.get(WorkflowExecution, parent_uuid)
    child_exec = db_session.get(WorkflowExecution, child_id)
    
    assert parent_exec.status == "CANCELLED"
    assert child_exec.status == "CANCELLED"
