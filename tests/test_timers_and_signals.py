from fastapi.testclient import TestClient
import uuid
from sqlalchemy import select

from perpetua.api.main import app
from perpetua.common.db import get_session
from perpetua.common.models import WorkflowExecution, Timer, Event
from perpetua.orchestrator.main import run_once, sweep_timers
from perpetua.common.diagnosis import HEALTH_WAITING_ON_TIMER, HEALTH_WAITING_ON_SIGNAL

from tests.conftest import TEST_ADMIN_HEADERS
client = TestClient(app, headers=TEST_ADMIN_HEADERS)

def test_timer_and_signal_durable_waiting():
    # 1. Start execution
    resp = client.post("/workflows/start", json={
        "workflow_type": "timer_signal_demo",
        "workflow_version": "1",
        "input": {}
    })
    assert resp.status_code == 201
    execution_id = resp.json()["id"]
    
    # Run orchestrator to advance to timer state
    assert run_once() is True
    
    # 2. Assert state is WAITING_ON_TIMER
    ex_resp = client.get(f"/executions/{execution_id}")
    assert ex_resp.status_code == 200
    assert ex_resp.json()["diagnosis"]["health"] == HEALTH_WAITING_ON_TIMER
    
    # 3. Simulate time passing and timer sweep
    with get_session() as session:
        # Fast-forward the timer manually to avoid actual waiting
        timer = session.execute(
            select(Timer).where(Timer.execution_id == uuid.UUID(execution_id))
        ).scalar_one()
        # Set fire_at to past — get_session() will commit on exit
        import datetime
        timer.fire_at = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(minutes=1)
        # No explicit commit needed — get_session() commits on clean exit
        
    assert sweep_timers() is True
    
    # Timer fired, now run orchestrator to evaluate workflow
    assert run_once() is True
    
    # 4. Assert it scheduled the math activity
    # Run the orchestrator to assign and run the mock activity
    with get_session() as session:
        ex = session.get(WorkflowExecution, execution_id)
        print("Execution Status:", ex.status, "Reason:", ex.terminal_reason)
        events = session.execute(select(Event).where(Event.execution_id == execution_id).order_by(Event.seq)).scalars().all()
        for e in events:
            print(e.seq, e.event_type, e.payload)
            
    from perpetua.worker.main import run_once as worker_run_once
    assert worker_run_once() is True
    
    # Run orchestrator to handle activity completion
    assert run_once() is True
    
    # 5. Assert state is WAITING_ON_SIGNAL
    ex_resp = client.get(f"/executions/{execution_id}")
    assert ex_resp.status_code == 200
    assert ex_resp.json()["diagnosis"]["health"] == HEALTH_WAITING_ON_SIGNAL
    
    # 6. Send signal
    sig_resp = client.post(f"/executions/{execution_id}/signals", json={
        "signal_name": "approval",
        "payload": {"approved_by": "test_admin"}
    })
    assert sig_resp.status_code == 200
    
    # 7. Run orchestrator to process ConsumeSignal and CompleteWorkflow
    assert run_once() is True
    assert run_once() is True
    
    # 8. Assert workflow completed
    ex_resp = client.get(f"/executions/{execution_id}")
    assert ex_resp.status_code == 200
    assert ex_resp.json()["status"] == "COMPLETED"
    
    # Check the result contains our signal payload and activity result
    events = ex_resp.json()["events"]
    complete_event = next(e for e in events if e["event_type"] == "WorkflowCompleted")
    print("\nCOMPLETE EVENT DUMP:", complete_event)
    assert complete_event["payload"]["result"]["approval_info"]["approved_by"] == "test_admin"
    assert complete_event["payload"]["result"]["echo_result"] == {"echo": {"msg": "hello"}}


def test_sweep_timers_skips_cancelled_executions():
    """
    Regression test for A1: sweep_timers() must NOT fire timers for cancelled/timed-out executions.
    Previously, a PENDING timer on a cancelled execution would be fired and a new WORKFLOW_TASK
    would be created for the terminal execution, violating the invariant layer and crashing the
    orchestrator sweep loop.
    """
    import datetime
    from perpetua.common.models import Task

    # Create a cancelled execution with a pending timer
    execution_id = uuid.uuid4()
    with get_session() as session:
        execution = WorkflowExecution(
            id=execution_id,
            workflow_type="order_demo",
            status="CANCELLED",
            input={},
            current_seq=1,
            terminal_reason="User cancelled",
        )
        session.add(execution)

        event = Event(
            id=uuid.uuid4(),
            execution_id=execution_id,
            seq=1,
            event_type="WorkflowStarted",
            payload={}
        )
        session.add(event)
        session.flush()  # Flush execution so timer FK is satisfied

        # Add a timer that is already due (past fire_at)
        timer = Timer(
            id=uuid.uuid4(),
            execution_id=execution_id,
            fire_at=datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(minutes=1),
            status="PENDING",
        )
        session.add(timer)
        timer_id = timer.id

    # sweep_timers() should NOT fire the timer since execution is CANCELLED
    did_fire = sweep_timers()
    assert did_fire is False, "sweep_timers() must not fire timers for cancelled executions"

    # Verify timer is still PENDING (not fired)
    with get_session() as session:
        t = session.get(Timer, timer_id)
        assert t.status == "PENDING", "Timer should remain PENDING for cancelled execution"

        # Verify no new WORKFLOW_TASK was created
        task_count = session.execute(
            select(Task).where(Task.execution_id == execution_id)
        ).scalars().all()
        assert all(t.task_type != "WORKFLOW_TASK" for t in task_count), \
            "No WORKFLOW_TASK should be created for a cancelled execution"


def test_signal_wait_detection_with_late_arriving_signal():
    """
    Regression test for A3: _is_waiting_for_signal() must return True even when a SignalReceived
    event (arriving out-of-band while the workflow is suspended) is the most recent event.
    The old last-event approach would return False in this scenario, causing false STUCK diagnosis.
    """

    # Set up an execution that is in signal-wait state
    with get_session() as session:
        execution_id = uuid.uuid4()
        execution = WorkflowExecution(
            id=execution_id,
            workflow_type="order_demo",
            status="RUNNING",
            input={},
            current_seq=3,
        )
        session.add(execution)

        # Event log: WorkflowStarted -> SignalWaitStarted -> SignalReceived (new signal arrived)
        for seq, event_type, payload in [
            (1, "WorkflowStarted", {}),
            (2, "SignalWaitStarted", {"signal_name": "approval"}),
            # A SignalReceived arrives out of band WHILE already waiting — this is the last event
            (3, "SignalReceived", {"signal_name": "approval", "payload": {"approved": True}}),
        ]:
            session.add(Event(
                id=uuid.uuid4(),
                execution_id=execution_id,
                seq=seq,
                event_type=event_type,
                payload=payload,
            ))

    # Get execution detail — diagnosis should be WAITING_ON_SIGNAL not STUCK
    resp = client.get(f"/executions/{execution_id}")
    assert resp.status_code == 200
    detail = resp.json()
    # The execution should NOT be diagnosed as STUCK just because SignalReceived is the last event
    assert detail["diagnosis"]["health"] == "WAITING_ON_SIGNAL", (
        f"Expected WAITING_ON_SIGNAL but got {detail['diagnosis']['health']}. "
        "The _is_waiting_for_signal() function must scan semantically, not just check the last event."
    )
