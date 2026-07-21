import uuid

from perpetua.common.db import get_session
from perpetua.common.models import WorkflowExecution, Event, Task, ExecutionCheckpoint
from perpetua import engine
from perpetua.common.workflows import WORKFLOW_REGISTRY, WorkflowDefinition, WorkflowContext

def dummy_long_workflow(ctx: WorkflowContext) -> dict:
    for i in range(100):
        ctx.activity("charge_card", {"amount": i})
    return {"done": True}

WORKFLOW_REGISTRY.register(WorkflowDefinition("dummy_long", dummy_long_workflow, "1"))

def test_checkpointing_triggers(clean_db):
    """
    Test that a checkpoint is created when the sequence threshold (50) is crossed.
    """
    with get_session() as session:
        execution = WorkflowExecution(
            id=uuid.uuid4(),
            workflow_type="dummy_long",
            workflow_version="1",
            status="RUNNING",
            input={},
            current_seq=1,
        )
        session.add(execution)
        session.add(Event(
            id=uuid.uuid4(), execution_id=execution.id, seq=1,
            event_type="WorkflowStarted", payload={"input": {}}
        ))
        session.add(Task(
            id=uuid.uuid4(), execution_id=execution.id,
            task_type="WORKFLOW_TASK", status="PENDING"
        ))
        execution_id = execution.id

    # The workflow loops 100 times, but it waits on the first one immediately.
    with get_session() as session:
        engine.advance_once(session, execution_id)

    with get_session() as session:
        events = session.query(Event).filter_by(execution_id=execution_id).order_by(Event.seq).all()
        assert events[-1].event_type == "ActivityScheduled"
        last_seq = events[-1].seq

    # Manually append 60 events to trigger a checkpoint
    with get_session() as session:
        for i in range(20):
            # 3 events per activity
            session.add(Event(id=uuid.uuid4(), execution_id=execution_id, seq=last_seq + 1, event_type="ActivityStarted", payload={}))
            session.add(Event(id=uuid.uuid4(), execution_id=execution_id, seq=last_seq + 2, event_type="ActivityCompleted", payload={"result": {}, "related_seq": last_seq}))
            last_seq += 2
            
            session.add(Event(id=uuid.uuid4(), execution_id=execution_id, seq=last_seq + 1, event_type="ActivityScheduled", payload={"activity": "charge_card", "input": {"amount": i + 1}}))
            last_seq += 1
            
        execution = session.get(WorkflowExecution, execution_id)
        execution.current_seq = last_seq
        session.add(Task(id=uuid.uuid4(), execution_id=execution_id, task_type="WORKFLOW_TASK", status="PENDING"))
        session.commit()

    # Now we advance once
    with get_session() as session:
        engine.advance_once(session, execution_id)

    # Checkpoint should have been created
    with get_session() as session:
        checkpoints = session.query(ExecutionCheckpoint).filter_by(execution_id=execution_id).all()
        assert len(checkpoints) >= 1
        assert checkpoints[-1].checkpoint_seq >= 50
        assert "activities" in checkpoints[-1].state_snapshot
