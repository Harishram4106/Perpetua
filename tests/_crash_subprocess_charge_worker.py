"""
Standalone subprocess entry point for tests/test_idempotency.py.

Runs exactly one worker.main.run_once() against DATABASE_URL — this
performs ChargeActivity's step 1 (upsert the side_effects row, leave the
task RUNNING) and commits for REAL, no crash hook involved. The commit is
real and deliberate: the point being demonstrated is that the side effect
survives even though the process is about to be violently killed before it
ever gets a chance to run step 2 (recording completion).

After that one call returns (meaning its transaction already committed),
this process prints a marker and sleeps, waiting to be SIGKILLed by the
test harness. If it wakes up without being killed, it prints
"COMPLETED_WITHOUT_BEING_KILLED" instead of attempting step 2 — if the
harness sees that line, it failed to kill the process in time and the
test proves nothing about a real abrupt-death interleaving.
"""
import time

from perpetua.common.db import get_session
import perpetua.worker.main as worker

with get_session() as session:
    processed = worker.run_once()

print(f"PERPETUA_STEP1_COMMITTED processed={processed}", flush=True)
time.sleep(10)  # give the harness time to SIGKILL this process
print("COMPLETED_WITHOUT_BEING_KILLED", flush=True)
