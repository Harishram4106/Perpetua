"""
Standalone subprocess entry point for tests/test_crash_recovery.py.

Runs exactly one worker.main.run_once() against DATABASE_URL, with the
PERPETUA_CRASH_BEFORE_COMMIT hook active. This is not a pytest test — it is
invoked as a child process specifically so it can be SIGKILLed from
outside without taking down the test runner. A real external kill is the
only faithful way to test what happens when a process dies mid-transaction;
an in-process os._exit() or mocked exception cannot reproduce that.

Prints "COMPLETED_NORMALLY" if it reaches the end without being killed —
if the harness sees that line, the crash hook did not fire, and the test
proves nothing about the intended kill window.
"""
from perpetua.common.db import get_session
import perpetua.worker.main as worker

with get_session() as session:
    worker.run_once()

print("COMPLETED_NORMALLY", flush=True)
