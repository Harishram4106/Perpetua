# Perpetua Engine - Operator Runbook

This document is intended for operators and administrators managing the Perpetua workflow engine in production environments.

## Architecture Overview

Perpetua is a durable, deterministic workflow orchestration engine backed by PostgreSQL. It relies on the database for locking, state storage, and event history, ensuring strong consistency without the need for additional message queues.

### Core Components
- **API Server (FastAPI)**: Serves client requests, accepts workflows, and handles administrative endpoints.
- **Worker**: Polls the database for runnable tasks and executes them.
- **Database (PostgreSQL 15+)**: The single source of truth.

## Operational Health & Endpoints

The API server provides built-in endpoints for operational monitoring:
- `GET /health/live`: Liveness probe for the API server.
- `GET /health/ready`: Readiness probe to verify database connectivity.
- `GET /version`: Returns the engine build and version info.

## Security & Authentication

Perpetua uses **JWT-based authentication** (HS256) to secure its endpoints.
- The server requires the environment variable `PERPETUA_JWT_SECRET` (minimum 16 characters).
- Clients must pass a JWT in the `Authorization: Bearer <token>` header.
- The JWT must contain:
  - `sub` (string): The subject/identity of the caller.
  - `tenant_id` (string): The tenant the caller belongs to (enforces isolation).
  - `role` (string): Either `user` or `admin`.

## Managing Workflows

### Tenant Isolation
Users can only list, view, and interact with workflows belonging to their own `tenant_id`. Administrators can view and act on all workflows across the system.

### Handling Stuck Workflows

Workflows can become stuck due to external factors (e.g., worker crashes, missing signals, missing child workflows).

1. **Find Stuck Workflows (Reconciliation Sweep)**
   Run a reconciliation sweep to evaluate the health of all workflows and find actionable issues:
   ```http
   POST /admin/reconciliation/run
   Authorization: Bearer <admin_jwt>
   Content-Type: application/json
   
   {
       "mode": "diagnose",
       "limit": 100
   }
   ```
   This will generate audit findings. You can also specify an `execution_id` to run reconciliation on a specific workflow.
   
2. **View Findings**
   ```http
   GET /admin/reconciliation/findings
   Authorization: Bearer <admin_jwt>
   ```

3. **Audit Trail**
   All administrative actions, including reconciliations and forced manual repairs, are durably logged to the database. You can view the audit trail via:
   ```http
   GET /admin/audit
   Authorization: Bearer <admin_jwt>
   ```

4. **Intervention**
   - **Force Expire Leases**: If a worker crashes and holds a lease indefinitely, an admin can manually expire it:
     ```http
     POST /tasks/{task_id}/force-expire-lease
     Authorization: Bearer <admin_jwt>
     ```
     This allows another worker to pick up the task.
   - **Manual Repair**: For unrecoverable scenarios, operators may need to manually interact with the database to correct corrupted state.

## Scaling the System

- **Database**: The primary bottleneck is the database. Scale PostgreSQL vertically (CPU/Memory/IOPS) and ensure high connection limits or use PgBouncer.
- **Workers**: You can run an arbitrary number of workers concurrently. They use `SELECT FOR UPDATE SKIP LOCKED` for task assignment to prevent contention.
- **API**: The API server is stateless and can be scaled horizontally behind a load balancer.

## Troubleshooting

**Symptom**: Workflows are not progressing.
- **Check**: Are workers running? `GET /health/ready` on API?
- **Action**: Look for stuck executions in `/admin/reconciliation/findings`.

**Symptom**: Frequent lock contention.
- **Check**: Look at the number of active workers vs active tasks.
- **Action**: Optimize `MAX_LEASED_SLOTS` in the worker configuration.


## Event-log retention

The event log grows without bound by design (it is the source of truth).
Terminal executions are never replayed; prune them past your audit window:

```bash
DATABASE_URL=... python scripts/prune_terminal_executions.py --days 30 --dry-run
DATABASE_URL=... python scripts/prune_terminal_executions.py --days 30
```

Batched deletes (500/txn) — safe to run while the system serves traffic.
Admin audit rows are preserved (their execution reference is nulled).
Verified live: 46,825 executions / 234,134 events pruned with the stack running.
