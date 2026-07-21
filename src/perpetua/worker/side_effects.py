import logging
from datetime import timedelta
from typing import Callable, Dict, Any

from sqlalchemy import select, or_, func

from perpetua.common.db import get_session
from perpetua.common.models import SideEffect, WorkflowExecution

log = logging.getLogger(__name__)

# Registry mapping target name to execution function
SIDE_EFFECT_REGISTRY: Dict[str, Callable[[Any], None]] = {}

def register_side_effect(target: str, fn: Callable[[Any], None]) -> None:
    SIDE_EFFECT_REGISTRY[target] = fn

def run_side_effect_once(worker_id: str) -> bool:
    """
    Claim and execute one pending or reclaimable side-effect row.

    Invariants enforced:
    - Only one worker can hold the claim at a time (SKIP LOCKED + lease).
    - `claimed_by` records lease ownership; a late/stale completion checks it
      before writing outcome and no-ops if the lease was reclaimed.
    - Unknown target → FAILED_TERMINAL immediately (not retried).
    - max_attempts read from the row; not hard-coded.
    - Terminal-workflow guard: if the execution is COMPLETED/FAILED/CANCELLED/
      TIMED_OUT at the time of outcome write, the row is marked CANCELLED and
      no workflow event is appended (the workflow is already done).
    """
    # ── Phase 1: claim ────────────────────────────────────────────────────────
    with get_session() as session:
        side_effect = session.execute(
            select(SideEffect)
            .where(
                or_(
                    SideEffect.status == "PENDING",
                    (SideEffect.status == "FAILED_RETRYABLE") & (SideEffect.lease_expires_at <= func.now()),
                    (SideEffect.status == "RUNNING") & (SideEffect.lease_expires_at <= func.now()),
                )
            )
            .order_by(SideEffect.created_at.asc())
            .with_for_update(skip_locked=True)
            .limit(1)
        ).scalar_one_or_none()

        if not side_effect:
            return False

        # Claim: record ownership before we release the lock.
        side_effect.status = "RUNNING"
        side_effect.attempt += 1
        side_effect.claimed_by = worker_id
        side_effect.lease_expires_at = func.now() + timedelta(seconds=60)
        session.commit()

        # Capture immutable execution metadata outside the transaction.
        se_id = side_effect.id
        target = side_effect.target
        payload = side_effect.payload
        attempt = side_effect.attempt
        max_attempts = side_effect.max_attempts
        execution_id = side_effect.execution_id

    # ── Phase 2: execute (outside any DB lock) ────────────────────────────────
    unknown_target = target not in SIDE_EFFECT_REGISTRY
    if unknown_target:
        success = False
        error_msg = f"Unknown side effect target: {target!r} — no handler registered"
        terminal_error = True  # Never retry an unknown target
    else:
        terminal_error = False
        try:
            SIDE_EFFECT_REGISTRY[target](payload)
            success = True
            error_msg = None
        except Exception as e:
            success = False
            error_msg = str(e)
            log.warning("SideEffect %s target %s attempt %d failed: %s", se_id, target, attempt, e)

    # ── Phase 3: write outcome ────────────────────────────────────────────────
    with get_session() as session:
        side_effect = session.get(SideEffect, se_id)
        if not side_effect:
            # Row was deleted by reconciliation or another process — nothing to do.
            log.warning("SideEffect %s disappeared before outcome could be written", se_id)
            return True

        # Staleness guard: if another worker reclaimed this row while we were
        # executing, our completion is stale and must be discarded.
        if side_effect.claimed_by != worker_id:
            log.warning(
                "SideEffect %s stale completion suppressed: row claimed_by=%r, our worker_id=%r",
                se_id, side_effect.claimed_by, worker_id,
            )
            return True

        # Terminal-workflow guard: if the parent execution is already done,
        # mark this row CANCELLED and stop — don't try to talk to a dead workflow.
        TERMINAL_STATUSES = {"COMPLETED", "FAILED", "TIMED_OUT", "CANCELLED"}
        if execution_id is not None:
            execution = session.get(WorkflowExecution, execution_id)
            if execution and execution.status in TERMINAL_STATUSES:
                log.info(
                    "SideEffect %s: execution %s is terminal (%s); cancelling side effect row",
                    se_id, execution_id, execution.status,
                )
                side_effect.status = "CANCELLED"
                side_effect.last_error = f"Execution terminated ({execution.status}) before side effect completed"
                side_effect.lease_expires_at = None
                session.commit()
                return True

        if success:
            side_effect.status = "SUCCEEDED"
            side_effect.last_error = None
            side_effect.lease_expires_at = None
        else:
            if terminal_error or attempt >= max_attempts:
                side_effect.status = "FAILED_TERMINAL"
                side_effect.last_error = error_msg
                side_effect.lease_expires_at = None
            else:
                side_effect.status = "FAILED_RETRYABLE"
                side_effect.last_error = error_msg
                # Exponential backoff: 5s, 10s, 20s, ...
                backoff_seconds = 5 * (2 ** (attempt - 1))
                side_effect.lease_expires_at = func.now() + timedelta(seconds=backoff_seconds)

        session.commit()

    return True
