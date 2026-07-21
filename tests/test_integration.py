"""
Integration test that drives the REAL orchestrator.main.run_once and
worker.main.run_once against Postgres through a full order_demo execution.

This is the only test in the suite that exercises worker/main.py and
orchestrator/main.py directly — every other test in test_replay.py uses the
complete_oldest_activity fixture, which only *simulates* a worker. A real
sequencing bug in worker/main.py (deriving next_seq from
execution.current_seq instead of the event log) shipped and passed the
whole suite, because nothing here ran the real module. Do not delete this
test to "clean up" — it is the only coverage of two production modules.
"""
import uuid

from sqlalchemy import select

import perpetua.orchestrator.main as orchestrator
import perpetua.worker.main as worker
from perpetua.common.models import Event, Task, WorkflowExecution


def test_order_demo_end_to_end_via_real_worker_and_orchestrator(db_session):
    execution_id = uuid.uuid4()
    execution = WorkflowExecution(
        id=execution_id,
        workflow_type="order_demo",
        status="RUNNING",
        input={"order_id": "abc123"},
        current_seq=1,
    )
    db_session.add(execution)
    db_session.add(Event(
        id=uuid.uuid4(),
        execution_id=execution_id,
        seq=1,
        event_type="WorkflowStarted",
        payload={"input": {"order_id": "abc123"}},
    ))
    db_session.add(Task(
        id=uuid.uuid4(),
        execution_id=execution_id,
        task_type="WORKFLOW_TASK",
        status="PENDING",
    ))
    db_session.commit()

    # 1. Orchestrator schedules EchoActivity
    assert orchestrator.run_once() is True
    # 2. Worker executes it
    assert worker.run_once() is True
    # 3. Orchestrator completes the workflow
    assert orchestrator.run_once() is True
    # 4. Nothing left to do
    assert orchestrator.run_once() is False
    assert worker.run_once() is False

    events = db_session.execute(
        select(Event)
        .where(Event.execution_id == execution_id)
        .order_by(Event.seq.asc())
    ).scalars().all()

    assert [e.seq for e in events] == [1, 2, 3, 4, 5]
    assert [e.event_type for e in events] == [
        "WorkflowStarted",
        "ActivityScheduled",
        "ActivityStarted",
        "ActivityCompleted",
        "WorkflowCompleted",
    ]
    assert events[1].payload == {"activity": "EchoActivity", "input": {"order_id": "abc123"}}
    assert events[3].payload["result"] == {"echo": {"order_id": "abc123"}}

    execution = db_session.get(WorkflowExecution, execution_id)
    assert execution.status == "COMPLETED"
    # current_seq is a write-only cache; assert it against the log rather
    # than trusting it as an independent source.
    assert execution.current_seq == events[-1].seq == 5

    tasks = db_session.execute(
        select(Task).where(Task.execution_id == execution_id)
    ).scalars().all()
    workflow_tasks = [t for t in tasks if t.task_type == "WORKFLOW_TASK"]
    activity_tasks = [t for t in tasks if t.task_type == "ACTIVITY_TASK"]
    assert len(workflow_tasks) == 2
    assert all(t.status == "DONE" for t in workflow_tasks)
    assert len(activity_tasks) == 1
    assert all(t.status == "DONE" for t in activity_tasks)


def test_branching_demo_end_to_end(db_session):
    execution_id = uuid.uuid4()
    execution = WorkflowExecution(
        id=execution_id,
        workflow_type="branching_demo",
        status="RUNNING",
        input={"item_id": "instock_item"},
        current_seq=1,
    )
    db_session.add(execution)
    db_session.add(Event(
        id=uuid.uuid4(),
        execution_id=execution_id,
        seq=1,
        event_type="WorkflowStarted",
        payload={"input": {"item_id": "instock_item"}},
    ))
    db_session.add(Task(
        id=uuid.uuid4(),
        execution_id=execution_id,
        task_type="WORKFLOW_TASK",
        status="PENDING",
    ))
    db_session.commit()

    # 1. Orchestrator schedules CheckInventory
    assert orchestrator.run_once() is True
    # 2. Worker executes CheckInventory
    assert worker.run_once() is True
    # 3. Orchestrator schedules ChargeActivity
    assert orchestrator.run_once() is True
    # 4. Worker executes ChargeActivity (Phase 1: write SideEffect)
    assert worker.run_once() is True
    # 5. Orchestrator executes ChargeActivity (Phase 2: commit ActivityCompleted)
    assert orchestrator.run_once() is True
    # 6. Orchestrator completes workflow
    assert orchestrator.run_once() is True
    
    assert orchestrator.run_once() is False

    events = db_session.execute(
        select(Event)
        .where(Event.execution_id == execution_id)
        .order_by(Event.seq.asc())
    ).scalars().all()

    assert [e.event_type for e in events] == [
        "WorkflowStarted",
        "ActivityScheduled", # CheckInventory
        "ActivityStarted",
        "ActivityCompleted",
        "ActivityScheduled", # ChargeActivity
        "ActivityStarted",
        "ActivityCompleted",
        "WorkflowCompleted",
    ]
    
    execution = db_session.get(WorkflowExecution, execution_id)
    assert execution.status == "COMPLETED"
