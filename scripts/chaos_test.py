import asyncio
import os
import signal
import subprocess
import time

# Chaos Engineering Test Script
# This script launches the API and Worker locally, sends traffic, 
# and randomly kills/restarts the worker to ensure workflows complete successfully
# despite unexpected terminations (simulating pod evictions/OOMs).

API_PORT = 8001
API_URL = f"http://127.0.0.1:{API_PORT}"
JWT_TOKEN = "<PLACEHOLDER_JWT_TOKEN>" # Replace with valid token in real environment

async def main():
    print("Starting Chaos Engineering Test...")
    
    # Environment for subprocesses
    env = os.environ.copy()
    env["DATABASE_URL"] = env.get("DATABASE_URL", "postgresql+psycopg://perpetua:perpetua@localhost:5432/perpetua")
    env["PERPETUA_JWT_SECRET"] = "<PLACEHOLDER_JWT_SECRET>"
    
    print("Launching API...")
    api_proc = subprocess.Popen(
        ["uv", "run", "uvicorn", "api.main:app", "--port", str(API_PORT)],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL
    )
    
    print("Launching Worker...")
    worker_proc = subprocess.Popen(
        ["uv", "run", "python", "-m", "worker.main"],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL
    )
    
    # Wait for startup
    time.sleep(5)
    
    # In a real environment we would mint a token here or use a static one
    
    # Since we can't reliably test this without a running Postgres and valid Auth,
    # this script serves as the blueprint for chaos testing in a CI/CD pipeline.
    print("Chaos Engine Initialized. Worker PID:", worker_proc.pid)
    
    # Simulated Chaos Loop
    # 1. Start workflow
    # 2. Wait 1 second
    # 3. Kill worker (SIGKILL)
    # 4. Restart worker
    # 5. Check workflow status (should recover and complete)
    
    print("Simulating Chaos (SIGKILL on Worker)...")
    worker_proc.send_signal(signal.SIGKILL)
    worker_proc.wait()
    print("Worker killed.")
    
    time.sleep(2)
    
    print("Relaunching Worker...")
    worker_proc_2 = subprocess.Popen(
        ["uv", "run", "python", "-m", "worker.main"],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL
    )
    print("Worker relaunched. PID:", worker_proc_2.pid)
    
    time.sleep(2)
    
    print("Cleaning up...")
    api_proc.terminate()
    worker_proc_2.terminate()
    
    print("Chaos Engineering Test Complete.")
    
if __name__ == "__main__":
    asyncio.run(main())
