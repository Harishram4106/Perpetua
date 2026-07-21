import uuid
import pytest
from sqlalchemy import select
from fastapi.testclient import TestClient

from perpetua.api.main import app
from perpetua.common.db import get_session
from perpetua.common.models import WorkflowExecution, Event, Task, ExecutionCheckpoint
from perpetua.common.workflows import WORKFLOW_REGISTRY, WorkflowDefinition, WorkflowContext
from perpetua.common.diagnosis import HEALTH_MISSING_WORKFLOW_VERSION, HEALTH_NON_DETERMINISTIC_REPLAY
from perpetua.engine import advance_once

from tests.conftest import TEST_ADMIN_HEADERS
client = TestClient(app, headers=TEST_ADMIN_HEADERS)

def test_g22_1_1_execution_row_stores_workflow_version(db_engine):
    """G22.1.1 — Execution row stores workflow version"""
    def dummy(ctx): return "ok"
    WORKFLOW_REGISTRY.register(WorkflowDefinition("test_pin", dummy, version="3"))

    response = client.post("/workflows/start", json={"workflow_type": "test_pin", "workflow_version": "3"})
    assert response.status_code == 201
    data = response.json()
    exec_id = data["id"]
    assert data["workflow_version"] == "3"

    with get_session() as session:
        ex = session.get(WorkflowExecution, exec_id)
        assert ex.workflow_version == "3"


def test_g22_1_2_existing_execution_not_hijacked_by_newer_version(db_engine):
    """G22.1.2 — Existing execution is not hijacked by newer registry version"""
    def v1(ctx): return "v1"
    def v2(ctx): return "v2"

    WORKFLOW_REGISTRY.register(WorkflowDefinition("multi_v", v1, version="1"))
    
    # Start under v1
    response = client.post("/workflows/start", json={"workflow_type": "multi_v", "workflow_version": "1"})
    exec_id = response.json()["id"]

    # Register v2
    WORKFLOW_REGISTRY.register(WorkflowDefinition("multi_v", v2, version="2"))

    # Advance the execution
    with get_session() as session:
        assert advance_once(session, exec_id) is True
        session.commit()

    # Verify it completed with "v1"
    with get_session() as session:
        ex = session.get(WorkflowExecution, exec_id)
        assert ex.status == "COMPLETED"
        events = session.execute(select(Event).where(Event.execution_id == exec_id).order_by(Event.seq)).scalars().all()
        assert events[-1].event_type == "WorkflowCompleted"
        assert events[-1].payload["result"] == "v1"


def test_g22_1_3_registry_supports_multiple_versions(db_engine):
    """G22.1.3 — Registry supports multiple versions and rejects duplicate (name, version)"""
    def f(ctx): pass
    WORKFLOW_REGISTRY.register(WorkflowDefinition("test_reg", f, version="1"))
    WORKFLOW_REGISTRY.register(WorkflowDefinition("test_reg", f, version="2"))

    assert WORKFLOW_REGISTRY.get("test_reg", "1").version == "1"
    assert WORKFLOW_REGISTRY.get("test_reg", "2").version == "2"

    with pytest.raises(ValueError, match="already registered"):
        WORKFLOW_REGISTRY.register(WorkflowDefinition("test_reg", f, version="1"))

    assert WORKFLOW_REGISTRY.get_latest("test_reg").version == "2"


def test_g22_1_4_missing_pinned_version_surfaced_explicitly(db_engine):
    """G22.1.4 — Missing pinned version is surfaced explicitly"""
    exec_id = uuid.uuid4()
    with get_session() as session:
        execution = WorkflowExecution(
            id=exec_id, workflow_type="missing_def", workflow_version="99", status="RUNNING", current_seq=1
        )
        session.add(execution)
        session.add(Event(id=uuid.uuid4(), execution_id=exec_id, seq=1, event_type="WorkflowStarted", payload={}))
        session.add(Task(id=uuid.uuid4(), execution_id=exec_id, task_type="WORKFLOW_TASK", status="PENDING"))
        session.commit()

    with get_session() as session:
        assert advance_once(session, exec_id) is True
        session.commit()

    resp = client.get(f"/executions/{exec_id}")
    assert resp.status_code == 200
    diag = resp.json()["diagnosis"]
    assert diag["health"] == HEALTH_MISSING_WORKFLOW_VERSION
    assert diag["derived_reason"] == "MISSING_WORKFLOW_VERSION"
    assert "Missing workflow version" in resp.json()["terminal_reason"]


def test_g22_1_5_checkpoint_created_under_v1_resumes_under_v1(db_engine):
    """G22.1.5 — Checkpoint created under v1 resumes under v1 even after v2 exists"""
    def v1(ctx: WorkflowContext):
        ctx.patch("A")
        return "v1"
        
    def v2(ctx: WorkflowContext):
        ctx.patch("A")
        return "v2"

    WORKFLOW_REGISTRY.register(WorkflowDefinition("chk_test", v1, version="1"))

    exec_id = uuid.uuid4()
    with get_session() as session:
        execution = WorkflowExecution(
            id=exec_id, workflow_type="chk_test", workflow_version="1", status="RUNNING", current_seq=3
        )
        session.add(execution)
        session.add(Event(id=uuid.uuid4(), execution_id=exec_id, seq=1, event_type="WorkflowStarted", payload={}))
        session.add(Event(id=uuid.uuid4(), execution_id=exec_id, seq=2, event_type="PatchRecorded", payload={"patch_id": "A", "decision": True}))
        session.add(Event(id=uuid.uuid4(), execution_id=exec_id, seq=3, event_type="ActivityScheduled", payload={"activity": "A", "input": None}))
        session.add(Task(id=uuid.uuid4(), execution_id=exec_id, task_type="WORKFLOW_TASK", status="PENDING"))
        
        # Inject Checkpoint
        session.add(ExecutionCheckpoint(
            execution_id=exec_id,
            checkpoint_seq=2,
            state_snapshot={"execution_id": str(exec_id), "input": {}, "activities": [], "timers": [], "unconsumed_signals": [], "consumed_signals": [], "child_workflows": [], "patch_decisions": {"A": True}, "is_terminal": False, "active_wait_type": None, "active_wait_key": None, "workflow_type": "chk_test", "workflow_version": "1"}
        ))
        session.commit()

    # Now register v2 and clear v1 from cache (if any)
    WORKFLOW_REGISTRY.register(WorkflowDefinition("chk_test", v2, version="2"))
    
    with get_session() as session:
        assert advance_once(session, exec_id) is True
        session.commit()

    with get_session() as session:
        ex = session.get(WorkflowExecution, exec_id)
        assert ex.status == "COMPLETED"
        events = session.execute(select(Event).where(Event.execution_id == exec_id).order_by(Event.seq)).scalars().all()
        assert events[-1].event_type == "WorkflowCompleted"
        assert events[-1].payload["result"] == "v1"


def test_g22_1_6_activity_replay_mismatch_detected(db_engine):
    """G22.1.6 — Activity replay mismatch is detected"""
    def old_wf(ctx: WorkflowContext):
        ctx.activity("old_activity")
        return "ok"
        
    def new_wf(ctx: WorkflowContext):
        ctx.activity("new_activity")
        return "ok"

    WORKFLOW_REGISTRY.register(WorkflowDefinition("act_test", new_wf, version="1")) # Overwrite logic but same version to simulate broken code push

    exec_id = uuid.uuid4()
    with get_session() as session:
        execution = WorkflowExecution(
            id=exec_id, workflow_type="act_test", workflow_version="1", status="RUNNING", current_seq=2
        )
        session.add(execution)
        session.add(Event(id=uuid.uuid4(), execution_id=exec_id, seq=1, event_type="WorkflowStarted", payload={}))
        # History recorded 'old_activity'
        session.add(Event(id=uuid.uuid4(), execution_id=exec_id, seq=2, event_type="ActivityScheduled", payload={"activity": "old_activity", "input": None}))
        session.add(Task(id=uuid.uuid4(), execution_id=exec_id, task_type="WORKFLOW_TASK", status="PENDING"))
        session.commit()

    with get_session() as session:
        assert advance_once(session, exec_id) is True
        session.commit()

    resp = client.get(f"/executions/{exec_id}")
    assert resp.status_code == 200
    diag = resp.json()["diagnosis"]
    assert diag["health"] == HEALTH_NON_DETERMINISTIC_REPLAY
    assert diag["derived_reason"] == "NON_DETERMINISTIC_REPLAY"


def test_g22_1_7_start_api_explicit_version_and_default(db_engine):
    """G22.1.7 — Start API explicit version + default version behavior"""
    def dummy(ctx): pass
    WORKFLOW_REGISTRY.register(WorkflowDefinition("api_test", dummy, version="1"))
    WORKFLOW_REGISTRY.register(WorkflowDefinition("api_test", dummy, version="2"))

    # Explicit
    r1 = client.post("/workflows/start", json={"workflow_type": "api_test", "workflow_version": "1"})
    assert r1.status_code == 201
    assert r1.json()["workflow_version"] == "1"

    # Default
    r2 = client.post("/workflows/start", json={"workflow_type": "api_test"})
    assert r2.status_code == 201
    assert r2.json()["workflow_version"] == "2"


def test_g22_1_8_child_workflow_version_is_pinned(db_engine):
    """G22.1.8 — Child workflow version is pinned on child execution row"""
    def parent_wf(ctx: WorkflowContext):
        ctx.child_workflow("child_test", version="2")
        return "done"
        
    def child_wf(ctx): pass

    WORKFLOW_REGISTRY.register(WorkflowDefinition("parent_test", parent_wf, version="1"))
    WORKFLOW_REGISTRY.register(WorkflowDefinition("child_test", child_wf, version="2"))

    exec_id = uuid.uuid4()
    with get_session() as session:
        execution = WorkflowExecution(
            id=exec_id, workflow_type="parent_test", workflow_version="1", status="RUNNING", current_seq=1
        )
        session.add(execution)
        session.add(Event(id=uuid.uuid4(), execution_id=exec_id, seq=1, event_type="WorkflowStarted", payload={}))
        session.add(Task(id=uuid.uuid4(), execution_id=exec_id, task_type="WORKFLOW_TASK", status="PENDING"))
        session.commit()

    with get_session() as session:
        assert advance_once(session, exec_id) is True
        session.commit()

    with get_session() as session:
        events = session.execute(select(Event).where(Event.execution_id == exec_id).order_by(Event.seq)).scalars().all()
        assert events[-1].event_type == "ChildWorkflowStarted"
        child_id = events[-1].payload["child_execution_id"]
        
        child_exec = session.get(WorkflowExecution, child_id)
        assert child_exec is not None
        assert child_exec.workflow_type == "child_test"
        assert child_exec.workflow_version == "2"


def test_g22_1_9_diagnosis_distinguishes_failures(db_engine):
    """G22.1.9 — Diagnosis distinguishes replay/version failure from business failure"""
    exec_id1 = uuid.uuid4()
    exec_id2 = uuid.uuid4()
    exec_id3 = uuid.uuid4()
    
    with get_session() as session:
        # Business failure
        ex1 = WorkflowExecution(id=exec_id1, workflow_type="biz", workflow_version="1", status="FAILED", terminal_reason="Intentional fail")
        # Missing version
        ex2 = WorkflowExecution(id=exec_id2, workflow_type="biz", workflow_version="1", status="FAILED", terminal_reason="Missing workflow version")
        # Replay mismatch
        ex3 = WorkflowExecution(id=exec_id3, workflow_type="biz", workflow_version="1", status="FAILED", terminal_reason="Non-determinism")
        
        session.add_all([ex1, ex2, ex3])
        session.commit()
        
    r1 = client.get(f"/executions/{exec_id1}")
    assert r1.json()["diagnosis"]["health"] == "TERMINAL"
    
    r2 = client.get(f"/executions/{exec_id2}")
    assert r2.json()["diagnosis"]["health"] == HEALTH_MISSING_WORKFLOW_VERSION
    
    r3 = client.get(f"/executions/{exec_id3}")
    assert r3.json()["diagnosis"]["health"] == HEALTH_NON_DETERMINISTIC_REPLAY
