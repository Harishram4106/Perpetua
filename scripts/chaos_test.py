"""
Chaos test: SIGKILL the worker and orchestrator mid-flight, assert no
workflow is lost.

Launches an isolated API (port 8001), one orchestrator, and one worker
against DATABASE_URL, then starts workflows continuously while killing
-9 the worker (twice) and the orchestrator (once) in the middle of the
run and relaunching them. At the end, every started workflow must reach
COMPLETED — a workflow stranded RUNNING or FAILED by a kill is a bug.

Usage:
    DATABASE_URL=postgresql+psycopg://perpetua@localhost/perpetua \
    PERPETUA_JWT_SECRET=<secret> python scripts/chaos_test.py

Exit code 0 = survived chaos; 1 = lost work.
"""
import json
import os
import signal
import subprocess
import sys
import time
import urllib.request

API_PORT = 8001
API_URL = f"http://127.0.0.1:{API_PORT}"
N_WORKFLOWS = 30
COMPLETION_DEADLINE_SEC = 60

SECRET = os.environ.get("PERPETUA_JWT_SECRET")
if not SECRET:
    print("PERPETUA_JWT_SECRET must be set", file=sys.stderr)
    sys.exit(2)

import jwt  # PyJWT, already a project dependency

TOKEN = jwt.encode({"sub": "chaos", "role": "admin", "tenant_id": None}, SECRET, algorithm="HS256")


def api(method: str, path: str, body: dict | None = None) -> dict:
    req = urllib.request.Request(
        f"{API_URL}{path}",
        method=method,
        headers={"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"},
        data=json.dumps(body).encode() if body is not None else None,
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.load(resp)


def spawn(args: list[str]) -> subprocess.Popen:
    return subprocess.Popen(
        args, env=os.environ.copy(),
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )


def main() -> int:
    py = sys.executable
    procs: dict[str, subprocess.Popen] = {}
    print("chaos: launching API, orchestrator, worker…")
    procs["api"] = spawn([py, "-m", "uvicorn", "api.main:app", "--port", str(API_PORT)])
    procs["orchestrator"] = spawn([py, "-m", "orchestrator.main"])
    procs["worker"] = spawn([py, "-m", "worker.main"])

    try:
        # Wait for API readiness
        for _ in range(30):
            try:
                api("GET", "/ready")
                break
            except Exception:
                time.sleep(1)
        else:
            print("chaos: API never became ready", file=sys.stderr)
            return 2

        started: list[str] = []
        kill_points = {10: "worker", 15: "orchestrator", 20: "worker"}

        for i in range(N_WORKFLOWS):
            ex = api("POST", "/workflows/start", {"workflow_type": "order_demo", "input": {"n": i}})
            started.append(ex["id"])

            if i in kill_points:
                victim = kill_points[i]
                print(f"chaos: SIGKILL {victim} (pid {procs[victim].pid}) after workflow {i}")
                procs[victim].send_signal(signal.SIGKILL)
                procs[victim].wait()
                time.sleep(1.0)  # leave a window where the process is simply gone
                module = "worker.main" if victim == "worker" else "orchestrator.main"
                procs[victim] = spawn([py, "-m", module])
                print(f"chaos: relaunched {victim} (pid {procs[victim].pid})")

            time.sleep(0.2)

        print(f"chaos: {len(started)} workflows started across 3 kills — waiting for completion…")
        deadline = time.monotonic() + COMPLETION_DEADLINE_SEC
        pending = set(started)
        while pending and time.monotonic() < deadline:
            for ex_id in list(pending):
                status = api("GET", f"/executions/{ex_id}")["status"]
                if status == "COMPLETED":
                    pending.discard(ex_id)
                elif status in ("FAILED", "TIMED_OUT", "TERMINATED"):
                    print(f"chaos: FAIL — {ex_id} ended {status}", file=sys.stderr)
                    return 1
            if pending:
                time.sleep(1)

        if pending:
            print(f"chaos: FAIL — {len(pending)} workflows never completed: "
                  f"{sorted(pending)[:5]}…", file=sys.stderr)
            return 1

        print(f"chaos: PASS — all {N_WORKFLOWS} workflows COMPLETED despite "
              f"2 worker kills and 1 orchestrator kill.")
        return 0
    finally:
        for p in procs.values():
            try:
                p.terminate()
            except Exception:
                pass


if __name__ == "__main__":
    sys.exit(main())
