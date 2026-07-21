from sqlalchemy import select
from perpetua.common.models import WorkflowExecution, Event, Task

def test_three_sequential_activities(db_session, register_workflow_fixture, start_execution, drive_to_terminal, complete_oldest_activity):
    """
    A workflow that schedules three activities in sequence completes with
    exactly the right event history.
    """
    # 1. Register workflow
    def my_workflow(ctx):
        ctx.activity("Step1")
        ctx.activity("Step2")
        ctx.activity("Step3")
    
    register_workflow_fixture("three_seq", my_workflow)

    # 2. Start execution
    execution_id = start_execution("three_seq", {})

    # 3. Drive 1st step
    status = drive_to_terminal(execution_id)
    assert status == "RUNNING"
    complete_oldest_activity(execution_id, {"n": 1})

    # 4. Drive 2nd step
    status = drive_to_terminal(execution_id)
    assert status == "RUNNING"
    complete_oldest_activity(execution_id, {"n": 2})

    # 5. Drive 3rd step
    status = drive_to_terminal(execution_id)
    assert status == "RUNNING"
    complete_oldest_activity(execution_id, {"n": 3})

    # 6. Drive to completion
    status = drive_to_terminal(execution_id)
    assert status == "COMPLETED"

    # 7. Assert event history
    events = db_session.execute(
        select(Event)
        .where(Event.execution_id == execution_id)
        .order_by(Event.seq.asc())
    ).scalars().all()

    assert len(events) == 11
    event_types = [e.event_type for e in events]
    assert event_types == [
        "WorkflowStarted",
        "ActivityScheduled", "ActivityStarted", "ActivityCompleted",
        "ActivityScheduled", "ActivityStarted", "ActivityCompleted",
        "ActivityScheduled", "ActivityStarted", "ActivityCompleted",
        "WorkflowCompleted"
    ]

    # Verify results are in the payloads
    completed_events = [e for e in events if e.event_type == "ActivityCompleted"]
    assert completed_events[0].payload["result"] == {"n": 1}
    assert completed_events[1].payload["result"] == {"n": 2}
    assert completed_events[2].payload["result"] == {"n": 3}


def test_same_named_activities(db_session, register_workflow_fixture, start_execution, drive_to_terminal, complete_oldest_activity):
    """
    A workflow that calls an activity named "Step" twice with different args.

    Proves the two calls are recorded and completed as distinct events with
    distinct args and results — not deduplicated or conflated by name. It
    does NOT prove index-matching over last-scheduled-matching: under this
    engine's single-outstanding-schedule invariant (ctx.activity suspends on
    the first unresolved call), those two matching rules are provably
    identical, so no test against this engine can distinguish them. See
    conftest.complete_oldest_activity for why it still matches by index.
    """
    def my_workflow(ctx):
        ctx.activity("Step", {"x": 1})
        ctx.activity("Step", {"x": 2})
        
    register_workflow_fixture("same_name", my_workflow)
    execution_id = start_execution("same_name", {})

    drive_to_terminal(execution_id)
    complete_oldest_activity(execution_id, {"res": 1})
    
    drive_to_terminal(execution_id)
    complete_oldest_activity(execution_id, {"res": 2})
    
    status = drive_to_terminal(execution_id)
    assert status == "COMPLETED"

    events = db_session.execute(
        select(Event)
        .where(Event.execution_id == execution_id)
        .order_by(Event.seq.asc())
    ).scalars().all()
    
    scheduled_events = [e for e in events if e.event_type == "ActivityScheduled"]
    assert len(scheduled_events) == 2
    assert scheduled_events[0].payload["activity"] == "Step"
    assert scheduled_events[0].payload.get("input") == {"x": 1}
    assert scheduled_events[1].payload["activity"] == "Step"
    assert scheduled_events[1].payload.get("input") == {"x": 2}
    
    completed_events = [e for e in events if e.event_type == "ActivityCompleted"]
    assert completed_events[0].payload["result"] == {"res": 1}
    assert completed_events[1].payload["result"] == {"res": 2}


def test_no_activities(db_session, register_workflow_fixture, start_execution, drive_to_terminal):
    """
    A workflow that calls zero activities completes in one orchestrator step.
    """
    def my_workflow(ctx):
        pass
        
    register_workflow_fixture("no_act", my_workflow)
    execution_id = start_execution("no_act", {})
    
    status = drive_to_terminal(execution_id)
    assert status == "COMPLETED"
    
    events = db_session.execute(
        select(Event)
        .where(Event.execution_id == execution_id)
        .order_by(Event.seq.asc())
    ).scalars().all()
    
    assert len(events) == 2
    assert events[0].event_type == "WorkflowStarted"
    assert events[1].event_type == "WorkflowCompleted"


def test_suspends_when_activity_in_flight(db_session, register_workflow_fixture, start_execution, drive_to_terminal):
    """
    After one orchestrator step schedules an activity, further steps do
    NOT append additional events.
    """
    def my_workflow(ctx):
        ctx.activity("Step1")
        
    register_workflow_fixture("suspend", my_workflow)
    execution_id = start_execution("suspend", {})
    
    status = drive_to_terminal(execution_id, max_steps=5) # should exit early due to block
    assert status == "RUNNING"
    
    events = db_session.execute(
        select(Event)
        .where(Event.execution_id == execution_id)
        .order_by(Event.seq.asc())
    ).scalars().all()
    
    assert len(events) == 2
    assert events[0].event_type == "WorkflowStarted"
    assert events[1].event_type == "ActivityScheduled"
    
    # Assert EXACTLY one pending activity task
    tasks = db_session.execute(
        select(Task)
        .where(Task.execution_id == execution_id, Task.task_type == "ACTIVITY_TASK")
    ).scalars().all()
    assert len(tasks) == 1
    assert tasks[0].status == "PENDING"
    
    # Double check another drive_to_terminal doesn't double schedule
    drive_to_terminal(execution_id)
    events2 = db_session.execute(
        select(Event)
        .where(Event.execution_id == execution_id)
    ).scalars().all()
    assert len(events2) == 2


def test_determinism_violation_halts(db_session, register_workflow_fixture, start_execution, drive_to_terminal):
    """
    If a recorded ActivityScheduled event's payload is mutated, the engine
    must append a non_deterministic_error event, set status=FAILED, and
    append nothing further.
    """
    def my_workflow(ctx):
        ctx.activity("RightActivity")
        
    register_workflow_fixture("det_viol", my_workflow)
    execution_id = start_execution("det_viol", {})
    
    # 1. Drive to schedule the first activity
    drive_to_terminal(execution_id)
    
    # 2. Mutate the scheduled event payload directly in the DB
    event = db_session.execute(
        select(Event)
        .where(Event.execution_id == execution_id, Event.event_type == "ActivityScheduled")
    ).scalar_one()
    
    # Pretend it was "WrongActivity" in history
    event.payload = {"activity": "WrongActivity"}
    db_session.commit()
    
    # 3. Add a new WORKFLOW_TASK so it's ready to be processed. The engine
    # rebuilds replay state from the actual event rows (not execution.current_seq),
    # so no bookkeeping field needs to be reset to force a re-replay.
    from uuid import uuid4
    db_session.add(Task(id=uuid4(), execution_id=execution_id, task_type="WORKFLOW_TASK", status="PENDING"))
    db_session.commit()

    # 4. Advance once. The engine replays history, calls ctx.activity("RightActivity")
    # for command index 0, and finds the recorded event says "WrongActivity" instead.
    status = drive_to_terminal(execution_id)
    
    assert status == "FAILED"
    
    events = db_session.execute(
        select(Event)
        .where(Event.execution_id == execution_id)
        .order_by(Event.seq.asc())
    ).scalars().all()
    
    last_event = events[-1]
    # We assume 'non_deterministic_error' string for now as requested.
    assert last_event.event_type == "non_deterministic_error"
    
    # Assert nothing else was appended after the error
    assert last_event.seq == len(events)


def test_branches_on_activity_result(db_session, register_workflow_fixture, start_execution, drive_to_terminal, complete_oldest_activity):
    """
    Register a workflow that branches based on an activity's recorded result.
    Proves that results are correctly replayed back into the workflow function.
    """
    def branching_workflow(ctx):
        res = ctx.activity("Check")
        if res.get("approve") is True:
            ctx.activity("Approve")
        else:
            ctx.activity("Reject")
            
    register_workflow_fixture("branching", branching_workflow)
    execution_id = start_execution("branching", {})
    
    # Drive to first activity
    status = drive_to_terminal(execution_id)
    assert status == "RUNNING"
    
    # Complete "Check" with {"approve": True}
    complete_oldest_activity(execution_id, {"approve": True})

    # Drive to schedule "Approve"
    status = drive_to_terminal(execution_id)
    assert status == "RUNNING"

    # Complete "Approve"
    complete_oldest_activity(execution_id, {})

    # Drive to completion
    status = drive_to_terminal(execution_id)
    assert status == "COMPLETED"
    
    # Assert event history contains Approve but NOT Reject
    events = db_session.execute(
        select(Event)
        .where(Event.execution_id == execution_id)
        .order_by(Event.seq.asc())
    ).scalars().all()
    
    event_types_and_activities = [(e.event_type, e.payload.get("activity")) for e in events]
    
    # Validate the exact sequence and ensure "Reject" is entirely absent
    assert ("ActivityScheduled", "Approve") in event_types_and_activities
    assert ("ActivityScheduled", "Reject") not in event_types_and_activities
    
    # Ensure the full exact sequence is correct
    assert event_types_and_activities == [
        ("WorkflowStarted", None),
        ("ActivityScheduled", "Check"),
        ("ActivityStarted", "Check"),
        ("ActivityCompleted", "Check"),
        ("ActivityScheduled", "Approve"),
        ("ActivityStarted", "Approve"),
        ("ActivityCompleted", "Approve"),
        ("WorkflowCompleted", None)
    ]


def test_current_seq_cache_divergence_self_heals(db_session, register_workflow_fixture, start_execution, drive_to_terminal):
    """
    execution.current_seq is a denormalized cache of "last event seq";
    the event log is the source of truth. If the cache is wrong (stale or
    corrupted by some other writer), the engine must sequence the next
    event from the actual log, not from the cache, and then self-heal the
    cache to match. It must NOT crash, and it must NOT adopt the cache's
    wrong value as a base for the next seq.
    """
    def my_workflow(ctx):
        ctx.activity("Step")

    register_workflow_fixture("cache_divergence", my_workflow)
    execution_id = start_execution("cache_divergence", {})

    # Corrupt the cache directly, independent of the event log (only one
    # WorkflowStarted event exists at seq=1).
    execution = db_session.get(WorkflowExecution, execution_id)
    execution.current_seq = 999
    db_session.commit()

    # Engine must still process correctly: derive next_seq from the log
    # (last real seq = 1, so next_seq = 2), not from the corrupted cache.
    status = drive_to_terminal(execution_id)
    assert status == "RUNNING"

    events = db_session.execute(
        select(Event)
        .where(Event.execution_id == execution_id)
        .order_by(Event.seq.asc())
    ).scalars().all()

    assert [e.seq for e in events] == [1, 2]
    assert events[1].event_type == "ActivityScheduled"

    # Cache self-healed to match the log, not left at the corrupted value.
    execution = db_session.get(WorkflowExecution, execution_id)
    assert execution.current_seq == 2
