"""
Phase 19.3 — Checkpoint Integrity and Active-Wait Persistence.

Proves that checkpoint creation and restore does not drop the
active wait state, and that tail replay on top of a restored checkpoint
preserves the wait state until the correct resolution event.
"""

import uuid
from perpetua.common.workflows import WorkflowStateView, ActivityState, ChildWorkflowState
from perpetua.common.models import Event

class TestCheckpointIntegrity:
    
    def test_signal_wait_checkpoint_round_trip(self):
        exec_id = uuid.uuid4()
        original = WorkflowStateView(
            execution_id=exec_id,
            workflow_type="Dummy",
            workflow_version="1",
            input={},
            activities=[],
            side_effects=[],
            timers=[],
            unconsumed_signals=[],
            consumed_signals=[],
            child_workflows=[],
            active_wait_type="Signal",
            active_wait_key="my_signal"
        )
        assert original.active_wait_type == "Signal"
        assert original.active_wait_key == "my_signal"
        assert original.is_waiting_for_signal is True
        
        data = original.to_json()
        restored = WorkflowStateView.from_json(data)
        
        assert restored.active_wait_type == "Signal"
        assert restored.active_wait_key == "my_signal"
        assert restored.is_waiting_for_signal is True

    def test_timer_wait_checkpoint_round_trip(self):
        exec_id = uuid.uuid4()
        original = WorkflowStateView(
            execution_id=exec_id,
            workflow_type="Dummy",
            workflow_version="1",
            input={},
            activities=[],
            side_effects=[],
            timers=[],
            unconsumed_signals=[],
            consumed_signals=[],
            child_workflows=[],
            active_wait_type="Timer",
            active_wait_key="timer_123"
        )
        data = original.to_json()
        restored = WorkflowStateView.from_json(data)
        
        assert restored.active_wait_type == "Timer"
        assert restored.active_wait_key == "timer_123"
        assert restored.is_waiting_for_timer is True

    def test_activity_wait_checkpoint_round_trip(self):
        exec_id = uuid.uuid4()
        original = WorkflowStateView(
            execution_id=exec_id,
            workflow_type="Dummy",
            workflow_version="1",
            input={},
            activities=[
                ActivityState(name="act1", input={}, status="SCHEDULED", scheduled_seq=5)
            ],
            side_effects=[],
            timers=[],
            unconsumed_signals=[],
            consumed_signals=[],
            child_workflows=[],
            active_wait_type="Activity",
            active_wait_key="5"
        )
        data = original.to_json()
        restored = WorkflowStateView.from_json(data)
        
        assert restored.active_wait_type == "Activity"
        assert restored.active_wait_key == "5"

    def test_child_wait_checkpoint_round_trip(self):
        exec_id = uuid.uuid4()
        child_id = uuid.uuid4()
        original = WorkflowStateView(
            execution_id=exec_id,
            workflow_type="Dummy",
            workflow_version="1",
            input={},
            activities=[],
            side_effects=[],
            timers=[],
            unconsumed_signals=[],
            consumed_signals=[],
            child_workflows=[
                ChildWorkflowState(execution_id=str(child_id), status="RUNNING", logical_id=10)
            ],
            active_wait_type="Child",
            active_wait_key="10"
        )
        data = original.to_json()
        restored = WorkflowStateView.from_json(data)
        
        assert restored.active_wait_type == "Child"
        assert restored.active_wait_key == "10"
        assert restored.is_waiting_for_child is True

    def test_tail_replay_on_checkpoint_backed_wait_state(self):
        """
        Build a checkpoint that already contains an active wait, then replay
        additional tail events and prove the wait is preserved until the correct
        resolution event, and that stale unrelated events do not clear it.
        """
        exec_id = uuid.uuid4()
        original = WorkflowStateView(
            execution_id=exec_id,
            workflow_type="Dummy",
            workflow_version="1",
            input={},
            activities=[],
            side_effects=[],
            timers=[],
            unconsumed_signals=[],
            consumed_signals=[],
            child_workflows=[],
            active_wait_type="Signal",
            active_wait_key="go"
        )
        
        data = original.to_json()
        checkpoint = WorkflowStateView.from_json(data)
        
        # Unrelated event (e.g. some stale activity finish that arrived late)
        unrelated_event = Event(
            id=uuid.uuid4(),
            execution_id=exec_id,
            seq=20,
            event_type="ActivityCompleted",
            payload={"related_seq": 5, "result": "stale"}
        )
        
        class DummyExec:
            id = exec_id
            workflow_type = "Dummy"
            workflow_version = "1"
            input = {}

        dummy = DummyExec()
        
        state1 = WorkflowStateView.build_from_events(dummy, [unrelated_event], base_view=checkpoint)
        
        # The unrelated event should NOT clear the signal wait
        assert state1.active_wait_type == "Signal"
        assert state1.active_wait_key == "go"
        
        # Matching resolution event
        match_event = Event(
            id=uuid.uuid4(),
            execution_id=exec_id,
            seq=21,
            event_type="SignalConsumed",
            payload={"signal_id": "dummy", "signal_name": "go"}
        )
        
        state2 = WorkflowStateView.build_from_events(dummy, [match_event], base_view=state1)
        
        # The matching event should clear it
        assert state2.active_wait_type is None
        assert state2.active_wait_key is None
