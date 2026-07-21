"""
LISTEN/NOTIFY task dispatch.

Migration f31a0000000c installs a trigger that emits
pg_notify('perpetua_tasks', task_type) on every tasks-row insert.
Workers and the orchestrator block on this channel (common/notify.py)
instead of sleeping a full poll interval.
"""
import time
import uuid

from perpetua.common.db import get_session
from perpetua.common.models import WorkflowExecution, Task
from perpetua.common.notify import TaskListener


def _insert_task(execution_id):
    with get_session() as session:
        session.add(Task(
            id=uuid.uuid4(),
            execution_id=execution_id,
            task_type="WORKFLOW_TASK",
            status="PENDING",
        ))


def _make_execution() -> uuid.UUID:
    execution_id = uuid.uuid4()
    with get_session() as session:
        session.add(WorkflowExecution(
            id=execution_id,
            workflow_type="order_demo",
            workflow_version="1",
            status="RUNNING",
            input={},
            current_seq=1,
        ))
    return execution_id


def test_task_insert_wakes_listener_immediately(db_session):
    execution_id = _make_execution()
    listener = TaskListener()
    try:
        # Prime the LISTEN subscription and drain anything pending.
        listener.wait(0.05)

        _insert_task(execution_id)

        start = time.monotonic()
        woken = listener.wait(5.0)
        elapsed = time.monotonic() - start

        assert woken is True
        # The point of the mechanism: wake in milliseconds, not a poll interval.
        assert elapsed < 0.5, f"listener took {elapsed:.3f}s to wake"
    finally:
        listener.close()


def test_listener_times_out_when_no_tasks_arrive(db_session):
    listener = TaskListener()
    try:
        listener.wait(0.05)  # drain
        start = time.monotonic()
        woken = listener.wait(0.3)
        elapsed = time.monotonic() - start
        assert woken is False
        assert elapsed >= 0.28
    finally:
        listener.close()


def test_notification_burst_is_drained_to_one_wakeup(db_session):
    execution_id = _make_execution()
    listener = TaskListener()
    try:
        listener.wait(0.05)  # drain

        for _ in range(10):
            _insert_task(execution_id)

        assert listener.wait(5.0) is True
        # The burst was drained: with no further inserts the next wait
        # times out instead of spinning through nine stale notifications.
        assert listener.wait(0.3) is False
    finally:
        listener.close()
