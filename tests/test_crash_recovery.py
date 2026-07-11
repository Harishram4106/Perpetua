"""
Phase 3: crash-recovery demonstration.

common.db.get_session() wraps worker.run_once (claim -> run activity ->
append events -> increment side_effect_counter -> enqueue next task ->
mark task DONE) in a SINGLE transaction, committed once at the end. This
test proves that claim structurally: if the worker process is SIGKILLed
after every mutation of a step but before that step's commit, NOTHING from
that step persists — not the events, not the counter increment, not the
task state change — and a subsequent, non-crashing run_once resumes and
completes the activity exactly once.

What this test does NOT prove: effectively-once for an external side
effect that commits separately from its completion event. EchoActivity's
side effect (the counter increment) is welded into the same transaction as
its ActivityCompleted event, so it can never produce a "side effect ran,
no completion recorded" state — the real at-least-once/idempotency gap.
That state requires an activity whose side effect commits independently
of its event, which this codebase doesn't have yet; it's Phase 4's job
with a different activity. See DECISIONS.md.
"""
import os
import signal
import subprocess
import sys
import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

import orchestrator.main as orchestrator
import worker.main as worker
from common.models import Event, SideEffectCounter, Task, WorkflowExecution

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CRASH_SCRIPT = os.path.join(REPO_ROOT, "tests", "_crash_subprocess_worker.py")


@pytest.fixture
def committed_execution(db_engine):
    """
    Sets up a real, COMMITTED execution + WorkflowStarted event +
    WORKFLOW_TASK, visible to a separate subprocess connection — unlike
    the db_session fixture used elsewhere, which gives isolation by never
    committing. Cleans up via explicit delete since there's no rollback
    to rely on.
    """
    connection = db_engine.connect()
    session = Session(bind=connection)

    execution_id = uuid.uuid4()
    session.add(WorkflowExecution(
        id=execution_id, workflow_type="order_demo", status="RUNNING",
        input={"order_id": "crash-test"}, current_seq=1,
    ))
    session.add(Event(
        id=uuid.uuid4(), execution_id=execution_id, seq=1,
        event_type="WorkflowStarted", payload={"input": {"order_id": "crash-test"}},
    ))
    session.add(Task(
        id=uuid.uuid4(), execution_id=execution_id,
        task_type="WORKFLOW_TASK", status="PENDING",
    ))
    session.commit()
    session.close()
    connection.close()

    yield execution_id

    connection = db_engine.connect()
    session = Session(bind=connection)
    from sqlalchemy import delete
    session.execute(delete(Event).where(Event.execution_id == execution_id))
    session.execute(delete(Task).where(Task.execution_id == execution_id))
    session.execute(delete(WorkflowExecution).where(WorkflowExecution.id == execution_id))
    session.commit()
    session.close()
    connection.close()


def test_worker_crash_before_commit_leaves_no_partial_state(db_engine, committed_execution):
    execution_id = committed_execution

    connection = db_engine.connect()
    session = Session(bind=connection)

    counter_obj = session.get(SideEffectCounter, 1)
    assert counter_obj is not None
    baseline_count = counter_obj.count

    # 1. Orchestrator schedules EchoActivity — real, in-process, not crashed.
    assert orchestrator.run_once() is True
    session.commit()
    session.close()
    connection.close()

    # 2. Spawn the worker in a subprocess with the crash hook armed. SIGKILL
    #    it the instant it signals it reached the checkpoint (after every
    #    mutation, immediately before its transaction would commit).
    env = dict(os.environ)
    env["PERPETUA_CRASH_BEFORE_COMMIT"] = "1"
    proc = subprocess.Popen(
        [sys.executable, CRASH_SCRIPT],
        cwd=REPO_ROOT,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )

    marker_seen = False
    completed_normally = False
    output_lines = []
    assert proc.stdout is not None
    for line in proc.stdout:
        output_lines.append(line.rstrip())
        if "PERPETUA_CRASH_CHECKPOINT_REACHED" in line:
            marker_seen = True
            proc.kill()  # SIGKILL on POSIX
            break
        if "COMPLETED_NORMALLY" in line:
            completed_normally = True
            break
    proc.wait(timeout=5)

    assert not completed_normally, (
        "subprocess completed without hitting the crash checkpoint — the "
        "crash hook did not fire, so this test proved nothing about the "
        f"intended kill window. Output:\n{chr(10).join(output_lines)}"
    )
    assert marker_seen, (
        f"subprocess exited before reaching the crash checkpoint. "
        f"Output:\n{chr(10).join(output_lines)}"
    )
    assert proc.returncode == -signal.SIGKILL, (
        f"expected the child to die from SIGKILL, got returncode={proc.returncode}. "
        f"Output:\n{chr(10).join(output_lines)}"
    )

        # 3. Verify NOTHING from the killed transaction persisted.
    with db_engine.connect() as connection:
        with Session(bind=connection) as session:
            counter = session.get(SideEffectCounter, 1)
            assert counter is not None
            assert counter.count == baseline_count, (
                "side_effect_counter must be unchanged after a killed transaction "
                "— any increment here means the transaction was not atomic"
            )

            events = session.execute(
                select(Event).where(Event.execution_id == execution_id).order_by(Event.seq.asc())
            ).scalars().all()
            assert [e.event_type for e in events] == ["WorkflowStarted", "ActivityScheduled"], (
                "no ActivityStarted/ActivityCompleted should exist — the killed "
                "transaction must have rolled back completely, not partially"
            )

            activity_task = session.execute(
                select(Task).where(Task.execution_id == execution_id, Task.task_type == "ACTIVITY_TASK")
            ).scalar_one()
            assert activity_task.status == "PENDING", (
                "the task claim and execution happen in a single INLINE_TRANSACTIONAL "
                "block. A crash rolls back everything, leaving the task PENDING."
            )

            activity_task_id = activity_task.id

        # 4. Resume: a real, non-crashing run_once must complete the activity
        #    exactly once, and the workflow must reach COMPLETED with the exact
        #    expected event sequence. Because it was PENDING, it is immediately available.
        with db_engine.connect() as connection:
            with Session(bind=connection) as session:
                assert worker.run_once() is True
                assert orchestrator.run_once() is True
                session.commit()
    
            counter = session.get(SideEffectCounter, 1)
            assert counter is not None
            assert counter.count == baseline_count + 1, (
                "counter must increment by exactly one on the successful retry — "
                "not zero (stuck) and not more than one (double-executed)"
            )

            events = session.execute(
                select(Event).where(Event.execution_id == execution_id).order_by(Event.seq.asc())
            ).scalars().all()
            assert [e.event_type for e in events] == [
                "WorkflowStarted",
                "ActivityScheduled",
                "ActivityStarted",
                "ActivityCompleted",
                "WorkflowCompleted",
            ], "full recovery must append exactly the missing events"
