"""
Phase 4: idempotency demonstration.

ChargeActivity's side effect (a row in `side_effects`, keyed by
idempotency_key = execution_id + related_seq) commits in its OWN
transaction, separately from the ActivityStarted/ActivityCompleted events
that record completion (see worker/main.py). That separation is what makes
the crash-B state constructible: a process can commit the side effect and
then die — by real SIGKILL here — before ever recording that the activity
finished. EchoActivity cannot produce this state (Phase 3 proved its
side effect is welded into the same transaction as its event); this test
exercises the activity that can.

The claim under test: at-least-once execution (the side effect commits;
the process dies; a fresh run_once resumes and completes the activity) is
made effectively-once by the idempotency key — the resume reads the
ALREADY-COMMITTED result and never re-executes run_charge_activity, and
retrying the resume step multiple times still produces exactly one
side_effects row and exactly one ActivityCompleted event.
"""
import os
import signal
import subprocess
import sys
import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

import perpetua.orchestrator.main as orchestrator
import perpetua.worker.main as worker
from perpetua.common.models import Event, SideEffect, Task, WorkflowExecution
from perpetua.common.workflows import WorkflowContext

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CRASH_SCRIPT = os.path.join(REPO_ROOT, "tests", "_crash_subprocess_charge_worker.py")


def charge_demo_workflow(ctx: WorkflowContext) -> None:
    ctx.activity("ChargeActivity", ctx.input)


from perpetua.common.workflows import WORKFLOW_REGISTRY, WorkflowDefinition
if ("charge_demo", "1") in WORKFLOW_REGISTRY._workflows:
    del WORKFLOW_REGISTRY._workflows[("charge_demo", "1")]
WORKFLOW_REGISTRY.register(WorkflowDefinition(name="charge_demo", fn=charge_demo_workflow))


@pytest.fixture
def committed_charge_execution(db_engine):
    """
    Real, COMMITTED execution + WorkflowStarted event + WORKFLOW_TASK for
    the charge_demo workflow, visible to a separate subprocess connection.
    Mirrors tests/test_crash_recovery.py's committed_execution fixture —
    the db_session fixture used elsewhere only ever rolls back, so a
    subprocess on its own connection would see none of that data.
    """
    connection = db_engine.connect()
    session = Session(bind=connection)

    execution_id = uuid.uuid4()
    session.add(WorkflowExecution(
        id=execution_id, workflow_type="charge_demo", status="RUNNING",
        input={"amount": 42}, current_seq=1,
    ))
    session.add(Event(
        id=uuid.uuid4(), execution_id=execution_id, seq=1,
        event_type="WorkflowStarted", payload={"input": {"amount": 42}},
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
    session.execute(Event.__table__.delete().where(Event.execution_id == execution_id))
    session.execute(Task.__table__.delete().where(Task.execution_id == execution_id))
    session.execute(WorkflowExecution.__table__.delete().where(WorkflowExecution.id == execution_id))
    session.commit()
    session.close()
    connection.close()


def test_charge_survives_kill_and_resumes_without_double_charge(db_engine, committed_charge_execution):
    execution_id = committed_charge_execution

    connection = db_engine.connect()
    session = Session(bind=connection)

    # 1. Orchestrator schedules ChargeActivity — real, in-process.
    assert orchestrator.run_once() is True
    session.commit()

    activity_task = session.execute(
        select(Task).where(Task.execution_id == execution_id, Task.task_type == "ACTIVITY_TASK")
    ).scalar_one()
    idempotency_key = f"{execution_id}:{activity_task.related_seq}"
    session.close()
    connection.close()

    # 2. Spawn the worker in a subprocess. It runs step 1 for real (commits
    #    the side_effects row, leaves the task RUNNING), then waits to be
    #    SIGKILLed before it ever gets a chance to run step 2.
    proc = subprocess.Popen(
        [sys.executable, CRASH_SCRIPT],
        cwd=REPO_ROOT,
        env=dict(os.environ),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )

    step1_committed = False
    completed_without_being_killed = False
    output_lines = []
    assert proc.stdout is not None
    for line in proc.stdout:
        output_lines.append(line.rstrip())
        if "PERPETUA_STEP1_COMMITTED" in line:
            step1_committed = True
            proc.kill()  # SIGKILL on POSIX
            break
        if "COMPLETED_WITHOUT_BEING_KILLED" in line:
            completed_without_being_killed = True
            break
    proc.wait(timeout=5)

    assert not completed_without_being_killed, (
        "subprocess wasn't killed in time — this test proves nothing about "
        f"a real abrupt-death interleaving. Output:\n{chr(10).join(output_lines)}"
    )
    assert step1_committed, (
        f"subprocess exited before step 1 committed. Output:\n{chr(10).join(output_lines)}"
    )
    assert proc.returncode == -signal.SIGKILL, (
        f"expected the child to die from SIGKILL, got returncode={proc.returncode}. "
        f"Output:\n{chr(10).join(output_lines)}"
    )

    # 3. Verify the crash-B state: side effect durable, completion NOT recorded.
    connection = db_engine.connect()
    session = Session(bind=connection)

    side_effects = session.execute(
        select(SideEffect).where(SideEffect.idempotency_key == idempotency_key)
    ).scalars().all()
    assert len(side_effects) == 1, (
        "exactly one side_effects row must exist after step 1's real commit"
    )
    assert side_effects[0].result == {"charged": True, "amount": 42}

    events = session.execute(
        select(Event).where(Event.execution_id == execution_id).order_by(Event.seq.asc())
    ).scalars().all()
    assert [e.event_type for e in events] == ["WorkflowStarted", "ActivityScheduled"], (
        "no ActivityStarted/ActivityCompleted should exist yet — step 2 never ran"
    )

    activity_task = session.execute(
        select(Task).where(Task.id == activity_task.id)
    ).scalar_one()
    assert activity_task.status == "RUNNING", (
        "the task must be stuck RUNNING between step 1 and step 2 — this is "
        "the actual gap idempotency exists to handle"
    )
    session.close()
    connection.close()

    # 4. Reclaim: this is a NEW connection/session, not the killed
    #    subprocess resuming itself — the subprocess is dead. This models a
    #    worker (the same one restarted, or any other) discovering a task
    #    left RUNNING by a process that died between step 1 and step 2, and
    #    completing it without re-executing the side effect. The step-2
    #    query (worker.run_once) filters only on task_type + status, with
    #    no worker-identity column, so this is not a special "self-resume"
    #    path — any process's next run_once reaches the same result.
    connection = db_engine.connect()
    session = Session(bind=connection)

    assert worker.run_once() is True   # step 2: reclaims and completes
    session.commit()

    # Exactly once, not zero (orphaned) and not two (double-charged): the
    # reclaim must not have created a second side_effects row.
    side_effects_after_reclaim = session.execute(
        select(SideEffect).where(SideEffect.idempotency_key == idempotency_key)
    ).scalars().all()
    assert len(side_effects_after_reclaim) == 1, (
        "reclaiming a task left RUNNING by a dead process must not "
        "re-execute the side effect — exactly one side_effects row must "
        "exist after the reclaim, same as before it"
    )

    # 5. Simulate a duplicate attempt through the PUBLIC run_once interface
    #    — not by calling internal step functions directly — by adding a
    #    second ACTIVITY_TASK row with the SAME related_seq (same
    #    idempotency key). This models exactly what the idempotency key
    #    defends against: some duplicate claim/dispatch producing a second
    #    attempt at "the same" activity. It must not re-execute the side
    #    effect or create a second side_effects row.
    duplicate_task = Task(
        id=uuid.uuid4(), execution_id=execution_id, task_type="ACTIVITY_TASK",
        status="PENDING", related_seq=activity_task.related_seq,
    )
    session.add(duplicate_task)
    session.commit()

    assert worker.run_once() is True  # claims duplicate_task, runs step 1 again
    session.commit()

    side_effects = session.execute(
        select(SideEffect).where(SideEffect.idempotency_key == idempotency_key)
    ).scalars().all()
    assert len(side_effects) == 1, (
        "a duplicate attempt at the same idempotency key must not create a "
        "second side_effects row — this is the actual dedup proof"
    )

    events = session.execute(
        select(Event).where(Event.execution_id == execution_id).order_by(Event.seq.asc())
    ).scalars().all()
    assert [e.event_type for e in events] == [
        "WorkflowStarted", "ActivityScheduled", "ActivityStarted",
        "ActivityCompleted",
    ]
    completed_event = [e for e in events if e.event_type == "ActivityCompleted"][0]
    assert completed_event.payload["result"] == {"charged": True, "amount": 42}, (
        "the completion must carry the ORIGINAL result from step 1, not a "
        "freshly recomputed one"
    )

    while orchestrator.run_once():
        pass
    session.commit()
    
    execution = session.get(WorkflowExecution, execution_id)
    assert execution.status == "COMPLETED"

    session.close()
    connection.close()
