import uuid
import workflows.patch_demo

from common.db import get_session
from common.models import WorkflowExecution, Event, Task
import engine

def test_patch_evaluation(clean_db):
    import workflows.patch_demo
    """
    Test that evaluating a patch for the first time writes a PatchEvaluated event
    and suspends the workflow, and on replay it returns the recorded boolean.
    """
    with get_session() as session:
        execution = WorkflowExecution(
            id=uuid.uuid4(),
            workflow_type="patch_demo",
            workflow_version="1",
            status="RUNNING",
            input={"amount": 100},
            current_seq=1,
        )
        session.add(execution)
        session.add(Event(
            id=uuid.uuid4(), execution_id=execution.id, seq=1,
            event_type="WorkflowStarted", payload={"input": {"amount": 100}}
        ))
        session.add(Task(
            id=uuid.uuid4(), execution_id=execution.id,
            task_type="WORKFLOW_TASK", status="PENDING"
        ))
        execution_id = execution.id

    # advance_once will run the workflow.
    # The workflow will schedule "charge_card" (ActivityScheduled).
    with get_session() as session:
        engine.advance_once(session, execution_id)

    with get_session() as session:
        events = session.query(Event).filter_by(execution_id=execution_id).order_by(Event.seq).all()
        assert events[-1].event_type == "ActivityScheduled"
        assert events[-1].payload["activity"] == "charge_card"

        # Complete the activity
        last_seq = events[-1].seq
        session.add(Event(
            id=uuid.uuid4(), execution_id=execution_id, seq=last_seq + 1,
            event_type="ActivityStarted", payload={"activity": "charge_card"}
        ))
        session.add(Event(
            id=uuid.uuid4(), execution_id=execution_id, seq=last_seq + 2,
            event_type="ActivityCompleted", payload={"activity": "charge_card", "result": {"charged": True, "amount": 100}, "related_seq": last_seq}
        ))
        execution = session.get(WorkflowExecution, execution_id)
        execution.current_seq = last_seq + 2
        session.add(Task(
            id=uuid.uuid4(), execution_id=execution_id, task_type="WORKFLOW_TASK", status="PENDING"
        ))
        session.commit()

    # Engine advance: Now it should evaluate the patch "add-fraud-check"
    with get_session() as session:
        engine.advance_once(session, execution_id)

    with get_session() as session:
        events = session.query(Event).filter_by(execution_id=execution_id).order_by(Event.seq).all()
        assert events[-1].event_type == "PatchEvaluated"
        assert events[-1].payload["patch_id"] == "add-fraud-check"
        assert events[-1].payload["enabled"] is True

    # Engine advance: Now it re-runs, replay evaluates patch to True, schedules "check_fraud"
    with get_session() as session:
        engine.advance_once(session, execution_id)

    with get_session() as session:
        events = session.query(Event).filter_by(execution_id=execution_id).order_by(Event.seq).all()
        assert events[-1].event_type == "ActivityScheduled"
        assert events[-1].payload["activity"] == "check_fraud"
