"""
Wall-clock timer verification.

Every other timer test fast-forwards `fire_at` in the database. This test
proves durable sleep against *real* elapsed time: the timer must not fire
early, and must fire on its own once the wall clock passes fire_at,
without anyone touching the timer row.
"""
import time
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from perpetua.common.db import get_session
from perpetua.common.models import WorkflowExecution, Timer
from perpetua.common.workflows import WORKFLOW_REGISTRY, WorkflowDefinition
from perpetua.orchestrator.main import run_once, sweep_timers


def _wall_clock_sleep_workflow(ctx):
    # fire_at comes from input so replay is deterministic.
    ctx.sleep_until(datetime.fromisoformat(ctx.input["fire_at"]))
    return {"slept": True}


def _register():
    key = ("wall_clock_sleep_demo", "1")
    if key not in WORKFLOW_REGISTRY._workflows:
        WORKFLOW_REGISTRY.register(
            WorkflowDefinition(name="wall_clock_sleep_demo", fn=_wall_clock_sleep_workflow)
        )


def test_wall_clock_timer_fires_without_fast_forward(db_session):
    _register()
    fire_at = datetime.now(timezone.utc) + timedelta(seconds=2)

    from fastapi.testclient import TestClient
    from perpetua.api.main import app
    from tests.conftest import TEST_ADMIN_HEADERS

    client = TestClient(app, headers=TEST_ADMIN_HEADERS)
    resp = client.post("/workflows/start", json={
        "workflow_type": "wall_clock_sleep_demo",
        "workflow_version": "1",
        "input": {"fire_at": fire_at.isoformat()},
    })
    assert resp.status_code == 201, resp.text
    execution_id = uuid.UUID(resp.json()["id"])

    # Advance to the durable-sleep suspension point.
    assert run_once() is True

    with get_session() as session:
        timer = session.execute(
            select(Timer).where(Timer.execution_id == execution_id)
        ).scalar_one()
        assert timer.status == "PENDING"

    # The timer must NOT fire before its wall-clock time.
    assert sweep_timers() is False
    with get_session() as session:
        ex = session.get(WorkflowExecution, execution_id)
        assert ex.status == "RUNNING"

    # Wait out the real interval — no DB fast-forward.
    time.sleep(2.5)

    # Now the sweep must fire it and the workflow must run to completion.
    assert sweep_timers() is True
    for _ in range(10):
        if not run_once():
            break

    with get_session() as session:
        ex = session.get(WorkflowExecution, execution_id)
        assert ex.status == "COMPLETED"
        timer = session.execute(
            select(Timer).where(Timer.execution_id == execution_id)
        ).scalar_one()
        assert timer.status == "FIRED"
