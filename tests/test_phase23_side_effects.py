import pytest
import uuid

from fastapi.testclient import TestClient

from sqlalchemy import select
from sqlalchemy.orm import Session

from perpetua.common.models import SideEffect
from perpetua.common.workflows import WORKFLOW_REGISTRY, WorkflowDefinition
from perpetua.engine import advance_once
from perpetua.worker.side_effects import SIDE_EFFECT_REGISTRY, run_side_effect_once
from perpetua.api.main import app

from tests.conftest import TEST_ADMIN_HEADERS
client = TestClient(app, headers=TEST_ADMIN_HEADERS)

call_count = 0
last_payload = None

def dummy_side_effect(payload: dict):
    global call_count, last_payload
    call_count += 1
    last_payload = payload
    if payload.get("fail_times", 0) >= call_count:
        raise ValueError("Simulated failure")

def workflow_with_side_effect(ctx):
    from datetime import datetime
    ctx.side_effect("dummy_target", {"msg": "hello", "fail_times": 1})
    ctx.sleep_until(datetime.fromisoformat(ctx.input["fire_at"]))
    return "DONE"

@pytest.fixture(autouse=True)
def setup_teardown():
    global call_count, last_payload
    call_count = 0
    last_payload = None
    
    SIDE_EFFECT_REGISTRY["dummy_target"] = dummy_side_effect
    if ("workflow_with_side_effect", "1") not in WORKFLOW_REGISTRY._workflows:
        WORKFLOW_REGISTRY.register(WorkflowDefinition(
            name="workflow_with_side_effect", 
            version="1", 
            fn=workflow_with_side_effect
        ))
    yield
    # Only remove what we registered — don't blast global registries
    SIDE_EFFECT_REGISTRY.pop("dummy_target", None)
    WORKFLOW_REGISTRY._workflows.pop(("workflow_with_side_effect", "1"), None)

def test_side_effect_lifecycle_and_retry(db_session: Session):
    from datetime import datetime, timedelta, timezone
    
    fire_at = (datetime.now(timezone.utc) + timedelta(seconds=1)).isoformat()
    # 1. Start workflow
    resp = client.post("/workflows/start", json={
        "workflow_type": "workflow_with_side_effect",
        "input": {"fire_at": fire_at}
    })
    assert resp.status_code == 201
    execution_id = resp.json()["id"]

    # 2. Advance orchestrator to run the side effect command
    assert advance_once(db_session, uuid.UUID(execution_id))
    db_session.commit()
    
    # 3. Check SideEffect outbox row is created
    se_row = db_session.execute(select(SideEffect).where(SideEffect.target == "dummy_target")).scalar_one_or_none()
    assert se_row is not None
    assert se_row.status == "PENDING"
    assert se_row.attempt == 0
    
    # 4. Run side effect worker. It should fail once.
    assert run_side_effect_once("test_worker")
    db_session.refresh(se_row)
    assert se_row.status == "FAILED_RETRYABLE"
    assert se_row.attempt == 1
    assert "Simulated failure" in se_row.last_error
    
    # Reset lease_expires_at for fast test
    se_row.lease_expires_at = datetime.now(timezone.utc) - timedelta(seconds=10)
    db_session.commit()
    
    # 5. Run side effect worker again. It should succeed this time.
    assert run_side_effect_once("test_worker")
    db_session.refresh(se_row)
    assert se_row.status == "SUCCEEDED"
    assert se_row.attempt == 2
    assert se_row.last_error is None
    
    assert call_count == 2
    assert last_payload == {"msg": "hello", "fail_times": 1}
    
    # 6. Replay test - Advance once again should not re-insert the side effect!
    assert advance_once(db_session, uuid.UUID(execution_id)) # Advances to sleep
    db_session.commit()
    
    se_count = db_session.execute(select(SideEffect).where(SideEffect.target == "dummy_target")).scalars().all()
    assert len(se_count) == 1 # Still just one intent row, it didn't duplicate
    
    assert call_count == 2 # side effect wasn't run again during replay


# ── Pure-unit tests for detect_side_effect_drift ─────────────────────────────

def _make_se_snapshot(idempotency_key: str, status: str = "PENDING"):
    """Build a minimal SideEffectSnapshot for drift tests."""
    from perpetua.common.diagnosis import SideEffectSnapshot
    from datetime import datetime, timezone
    return SideEffectSnapshot(
        id=uuid.uuid4(),
        idempotency_key=idempotency_key,
        status=status,
        target="t",
        payload={},
        result=None,
        attempt=0,
        last_error=None,
        lease_expires_at=None,
        created_at=datetime.now(timezone.utc),
    )


def test_drift_detection_no_drift():
    """When outbox rows match events exactly there should be no drift."""
    from perpetua.common.diagnosis import detect_side_effect_drift
    exec_id = str(uuid.uuid4())
    se1 = _make_se_snapshot(f"{exec_id}:3")
    se2 = _make_se_snapshot(f"{exec_id}:7")
    event_keys = [f"{exec_id}:3", f"{exec_id}:7"]
    report = detect_side_effect_drift([se1, se2], event_keys)
    assert not report.has_drift
    assert report.orphaned_keys == []
    assert report.missing_rows == []


def test_drift_detection_with_drift():
    """Detects both orphaned rows and missing rows correctly."""
    from perpetua.common.diagnosis import detect_side_effect_drift
    exec_id = str(uuid.uuid4())
    # Row exists but no matching event (orphaned)
    se_orphan = _make_se_snapshot(f"{exec_id}:5")
    # Event exists but no row (missing)
    event_keys = [f"{exec_id}:9"]
    report = detect_side_effect_drift([se_orphan], event_keys)
    assert report.has_drift
    assert f"{exec_id}:5" in report.orphaned_keys
    assert f"{exec_id}:9" in report.missing_rows
