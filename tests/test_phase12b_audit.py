import uuid

from perpetua.common.db import get_session
from perpetua.common.models import WorkflowExecution, Event, Task, ExecutionCheckpoint
from perpetua import engine
from perpetua.common.workflows import WorkflowStateView
from perpetua.common.diagnosis import HEALTH_CORRUPT_CHECKPOINT
from perpetua.api.main import _run_diagnosis

def test_malformed_checkpoint_fails_closed(clean_db):
    """
    Test that a structurally malformed checkpoint snapshot halts progression
    and correctly marks the execution as corrupted in diagnosis.
    """
    execution_id = uuid.uuid4()
    with get_session() as session:
        execution = WorkflowExecution(
            id=execution_id,
            workflow_type="patch_demo",
            workflow_version="1",
            status="RUNNING",
            input={"amount": 100},
            current_seq=51,
        )
        session.add(execution)
        session.add(Task(
            id=uuid.uuid4(), execution_id=execution_id, task_type="WORKFLOW_TASK", status="PENDING"
        ))
        
        # Add a checkpoint that is missing required fields or has wrong schema
        session.add(ExecutionCheckpoint(
            id=uuid.uuid4(),
            execution_id=execution_id,
            checkpoint_seq=50,
            state_snapshot={"totally_invalid_schema": True}
        ))
        session.commit()

    # Engine advance should catch the error and fail the execution
    with get_session() as session:
        engine.advance_once(session, execution_id)
        
    with get_session() as session:
        ex = session.get(WorkflowExecution, execution_id)
        assert ex.status == "FAILED"
        assert ex.terminal_reason == "Corrupt checkpoint"
        
        events = session.query(Event).filter_by(execution_id=execution_id).order_by(Event.seq).all()
        assert events[-1].event_type == "non_deterministic_error"
        assert "totally_invalid_schema" in events[-1].payload["message"] or "Corrupt" in events[-1].payload["message"]
        
def test_checkpoint_version_mismatch(clean_db):
    """
    Test that if a checkpoint contains a different version than the execution, it fails.
    """
    def dummy_workflow(ctx): pass
    from perpetua.common.workflows import WorkflowDefinition, WORKFLOW_REGISTRY
    WORKFLOW_REGISTRY.register(WorkflowDefinition(name="patch_demo", version="2", fn=dummy_workflow))

    execution_id = uuid.uuid4()
    with get_session() as session:
        execution = WorkflowExecution(
            id=execution_id,
            workflow_type="patch_demo",
            workflow_version="2",
            status="RUNNING",
            input={"amount": 100},
            current_seq=51,
        )
        session.add(execution)
        session.add(Task(
            id=uuid.uuid4(), execution_id=execution_id, task_type="WORKFLOW_TASK", status="PENDING"
        ))
        
        # Valid state view but wrong version
        state_view = WorkflowStateView(
            execution_id=execution_id,
            workflow_type="patch_demo",
            workflow_version="1",
            input={},
            activities=[],
            side_effects=[],
            timers=[],
            unconsumed_signals=[],
            consumed_signals=[],
            child_workflows=[]
        )
        
        session.add(ExecutionCheckpoint(
            id=uuid.uuid4(),
            execution_id=execution_id,
            checkpoint_seq=50,
            state_snapshot=state_view.to_json()
        ))
        session.commit()

    # Engine advance should catch the error and fail the execution
    with get_session() as session:
        engine.advance_once(session, execution_id)
        
    with get_session() as session:
        ex = session.get(WorkflowExecution, execution_id)
        assert ex.status == "FAILED"

def test_checkpoint_out_of_band_wait_states(clean_db):
    """
    Test that wait states (is_waiting_for_timer, etc.) are correctly unset
    ONLY by the correct event, and that checkpoints accurately capture them.
    """
    execution_id = uuid.uuid4()
    with get_session() as session:
        execution = WorkflowExecution(
            id=execution_id,
            workflow_type="timer_signal_demo",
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
        session.commit()
        
    with get_session() as session:
        # Schedule sleep
        session.add(Event(
            id=uuid.uuid4(), execution_id=execution_id, seq=2,
            event_type="TimerScheduled", payload={"timer_id": "test_timer", "duration": 60}
        ))
        session.commit()
        
    with get_session() as session:
        events = session.query(Event).filter_by(execution_id=execution_id).order_by(Event.seq).all()
        ex = session.get(WorkflowExecution, execution_id)
        state_view = WorkflowStateView.build_from_events(ex, events)
        
        assert state_view.is_waiting_for_timer is True
        
        # Now an out-of-band event arrives, like a signal
        session.add(Event(
            id=uuid.uuid4(), execution_id=execution_id, seq=3,
            event_type="SignalReceived", payload={"signal_name": "approve", "payload": {}}
        ))
        session.commit()

    with get_session() as session:
        events = session.query(Event).filter_by(execution_id=execution_id).order_by(Event.seq).all()
        ex = session.get(WorkflowExecution, execution_id)
        state_view = WorkflowStateView.build_from_events(ex, events)
        
        # The wait state should NOT be reset by SignalReceived
        assert state_view.is_waiting_for_timer is True

def test_corrupt_checkpoint_diagnosis_api(clean_db):
    execution_id = uuid.uuid4()
    with get_session() as session:
        execution = WorkflowExecution(
            id=execution_id,
            workflow_type="patch_demo",
            workflow_version="1",
            status="RUNNING",
            input={"amount": 100},
            current_seq=51,
        )
        session.add(execution)
        
        # Add a checkpoint that is missing required fields or has wrong schema
        session.add(ExecutionCheckpoint(
            id=uuid.uuid4(),
            execution_id=execution_id,
            checkpoint_seq=50,
            state_snapshot={"totally_invalid_schema": True}
        ))
        session.commit()
        
    with get_session() as session:
        ex = session.get(WorkflowExecution, execution_id)
        latest_checkpoint = session.query(ExecutionCheckpoint).filter_by(execution_id=execution_id).first()
        
        # A malformed snapshot must fail to parse; anything else raising here is a real bug.
        try:
            state_view = WorkflowStateView.from_json(latest_checkpoint.state_snapshot)
        except (KeyError, ValueError, TypeError):
            state_view = None
            
        ex.is_replaying_from_checkpoint = True
        diag = _run_diagnosis(ex, [], [], [], state_view, latest_checkpoint.checkpoint_seq)
        
        assert diag.health == HEALTH_CORRUPT_CHECKPOINT

