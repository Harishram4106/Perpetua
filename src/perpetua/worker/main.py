"""
worker/main.py — Activity worker process.

Task claim ordering and capacity gating are fully delegated to
common/scheduler.py.  This file owns only: claim commit, out-of-band
execution dispatch, heartbeat management, and the poll loop.
"""
import os
import signal
import time
import uuid
import threading
from datetime import timedelta

from sqlalchemy import select, func

from perpetua.common.db import get_session, engine as db_engine
from perpetua.common.models import Event, Task, WorkflowExecution, WorkerRegistry
from perpetua.common.notify import TaskListener
from perpetua.common.scheduler import (
    DEFAULT_MAX_LEASED_SLOTS,
    next_worker_task,
)
from perpetua.worker.activity_runtime import (
    ACTIVITY_REGISTRY,
    ExecutionMode,
    execute_inline_transactional,
    execute_leased_external,
    execute_resumable_phase1,
    execute_resumable_phase2,
)
from perpetua.worker.side_effects import run_side_effect_once

from perpetua.api.observability import setup_logging, setup_telemetry
log = setup_logging("perpetua-worker")
setup_telemetry("perpetua-worker", engine=db_engine)

POLL_INTERVAL   = float(os.environ.get("PERPETUA_WORKER_POLL_INTERVAL", "1.0"))
HEARTBEAT_INTERVAL = float(os.environ.get("PERPETUA_WORKER_HEARTBEAT_INTERVAL", "10.0"))
WORKER_ID       = f"worker:{uuid.uuid4()}"
MAX_LEASED_SLOTS = int(os.environ.get("PERPETUA_MAX_LEASED_SLOTS", DEFAULT_MAX_LEASED_SLOTS))


def _heartbeat_loop(task_id: uuid.UUID, stop_event: threading.Event) -> None:
    while not stop_event.is_set():
        if stop_event.wait(timeout=HEARTBEAT_INTERVAL):
            break
        try:
            with get_session() as session:
                task = session.get(Task, task_id)
                if task and task.status == "RUNNING" and task.claimed_by == WORKER_ID:
                    task.last_heartbeat_at = func.now()
                    task.lease_expires_at  = func.now() + timedelta(seconds=60)
                    session.commit()
        except Exception as e:
            log.warning("Heartbeat failed for task %s: %s", task_id, e)


def _global_worker_heartbeat_loop(stop_event: threading.Event) -> None:
    while not stop_event.is_set():
        if stop_event.wait(timeout=HEARTBEAT_INTERVAL):
            break
        try:
            with get_session() as session:
                worker = session.get(WorkerRegistry, WORKER_ID)
                if worker:
                    worker.last_heartbeat_at = func.now()
                    session.commit()
        except Exception as e:
            log.warning("Global worker heartbeat failed: %s", e)


def register_worker() -> None:
    with get_session() as session:
        worker = WorkerRegistry(
            worker_id=WORKER_ID,
            max_leased_slots=MAX_LEASED_SLOTS,
        )
        session.add(worker)
        session.commit()
    log.info("Registered worker %s in registry", WORKER_ID)


def _crash_before_commit_if_armed() -> None:
    if os.environ.get("PERPETUA_CRASH_BEFORE_COMMIT") != "1":
        return
    print("PERPETUA_CRASH_CHECKPOINT_REACHED", flush=True)
    time.sleep(10)


def _scheduled_activity_payload(session, execution_id, related_seq) -> dict:
    return session.execute(
        select(Event.payload)
        .where(
            Event.execution_id == execution_id,
            Event.seq == related_seq,
            Event.event_type == "ActivityScheduled",
        )
    ).scalar_one()


def run_once() -> bool:
    with get_session() as session:
        result = next_worker_task(
            session,
            worker_id=WORKER_ID,
            max_leased_slots=MAX_LEASED_SLOTS,
        )
        if result is None:
            return False

        task      = result.task
        is_phase2 = result.is_phase2
        category  = result.category

        task.attempt += 1

        execution = session.execute(
            select(WorkflowExecution)
            .where(WorkflowExecution.id == task.execution_id)
            .with_for_update()
        ).scalar_one()

        activity_payload = _scheduled_activity_payload(session, execution.id, task.related_seq)
        activity_name = activity_payload["activity"]
        activity_input = activity_payload.get("input", {})
        defn = ACTIVITY_REGISTRY.get(activity_name)
        if not defn:
            raise ValueError(f"unknown activity type: {activity_name!r}")

        if is_phase2 and defn.mode != ExecutionMode.LEASED_RESUMABLE:
            raise ValueError(
                f"Scheduler returned {activity_name!r} as phase-2 but mode is {defn.mode}. "
                "Only LEASED_RESUMABLE activities have a phase-2 reclaim path."
            )

        log.info(
            "worker %s claiming task %s [%s / %s] (attempt %d, leased_capacity=%d/%d)",
            WORKER_ID, task.id, category, activity_name,
            task.attempt, 0, MAX_LEASED_SLOTS,
        )

        task_id        = task.id
        execution_id   = execution.id
        related_seq    = task.related_seq
        execution_input = activity_input

        # ── INLINE_TRANSACTIONAL — runs inside this claim transaction ────────
        if defn.mode == ExecutionMode.INLINE_TRANSACTIONAL:
            if is_phase2:
                raise ValueError("INLINE_TRANSACTIONAL activities cannot run as phase-2")
            execute_inline_transactional(
                session=session,
                task=task,
                execution=execution,
                execution_input=execution_input,
                defn=defn,
                crash_hook=_crash_before_commit_if_armed,
            )
            return True

        # ── LEASED modes — commit the claim, then execute out-of-band ────────
        task.status          = "RUNNING"   # type: ignore
        task.claimed_by      = WORKER_ID   # type: ignore
        task.claimed_at      = func.now()  # type: ignore
        task.last_heartbeat_at = func.now()  # type: ignore
        task.lease_expires_at  = func.now() + timedelta(seconds=60)  # type: ignore

    # Heartbeat thread keeps lease alive while external work runs
    stop_event = threading.Event()
    hb_thread  = threading.Thread(
        target=_heartbeat_loop, args=(task_id, stop_event), daemon=True
    )
    hb_thread.start()
    try:
        if is_phase2:
            execute_resumable_phase2(
                task_id, execution_id, related_seq, defn, worker_id=WORKER_ID
            )
        elif defn.mode == ExecutionMode.LEASED_EXTERNAL:
            execute_leased_external(
                task_id, execution_id, related_seq, execution_input, defn,
                worker_id=WORKER_ID, crash_hook=_crash_before_commit_if_armed,
            )
        elif defn.mode == ExecutionMode.LEASED_RESUMABLE:
            execute_resumable_phase1(
                task_id, execution_id, related_seq, execution_input, defn,
                worker_id=WORKER_ID,
            )
    finally:
        stop_event.set()
        hb_thread.join(timeout=2.0)

    return True


def main() -> None:
    # Expose this process's Prometheus registry (activity counters live here).
    from prometheus_client import start_http_server
    try:
        start_http_server(int(os.environ.get("PERPETUA_WORKER_METRICS_PORT", "9101")))
    except OSError as e:
        # A metrics-port conflict must never take the process down.
        log.warning("Metrics server failed to bind (%s) — continuing without metrics endpoint", e)
    register_worker()
    stop_event = threading.Event()
    global_hb_thread = threading.Thread(
        target=_global_worker_heartbeat_loop, args=(stop_event,), daemon=True
    )
    global_hb_thread.start()

    listener = TaskListener()

    # Graceful drain: SIGTERM (k8s rollout, docker stop) finishes the current
    # task and exits cleanly instead of abandoning a lease to expire.
    shutdown = threading.Event()

    def _handle_sigterm(signum, frame):
        log.info("Worker %s received SIGTERM — draining current task then exiting", WORKER_ID)
        shutdown.set()

    signal.signal(signal.SIGTERM, _handle_sigterm)

    log.info(
        "Worker %s started — LISTEN/NOTIFY dispatch with %.1fs poll fallback, max_leased_slots=%d",
        WORKER_ID, POLL_INTERVAL, MAX_LEASED_SLOTS,
    )
    try:
        while not shutdown.is_set():
            try:
                processed_activity = run_once()
                processed_side_effect = run_side_effect_once(WORKER_ID)
                if not processed_activity and not processed_side_effect:
                    # Wake immediately on task insert; time out at the poll
                    # interval so lease-expiry work still happens on schedule.
                    listener.wait(POLL_INTERVAL)
            except Exception:
                log.exception("Worker error — will retry")
                time.sleep(POLL_INTERVAL)
        log.info("Worker %s drained — exiting cleanly", WORKER_ID)
    finally:
        stop_event.set()
        global_hb_thread.join(timeout=2.0)
        listener.close()


if __name__ == "__main__":
    main()
