# Perpetua API Documentation

Perpetua exposes a REST API for orchestrating workflows. The API is divided into **Tenant** and **Admin/Operator** surfaces.

## Authentication

All endpoints (except health probes) require a Bearer token.
Tokens are JSON Web Tokens (JWT) signed with the `PERPETUA_JWT_SECRET`.

### JWT Payload Example
```json
{
  "sub": "user-123",
  "role": "tenant", 
  "tenant_id": "tenant-a",
  "exp": 1735689600
}
```
* `role`: Must be `tenant` or `admin`.
* `tenant_id`: Used for strict data isolation. Admins may omit or ignore this.

### Request Headers
```
Authorization: Bearer <your_jwt_token>
```

---

## Tenant Endpoints

Tenant endpoints strictly isolate data based on the `tenant_id` present in the JWT.

### 1. Start Workflow
Start a new execution of a registered workflow type.

* **URL**: `/workflows/start`
* **Method**: `POST`
* **Body**:
  ```json
  {
    "workflow_type": "order_demo",
    "workflow_version": null,
    "input": {"order_id": "123"},
    "execution_id": "optional-uuid",
    "timeout_seconds": 3600
  }
  ```
* **Success Response**: `201 Created`
  ```json
  {
    "id": "123e4567-e89b-12d3-a456-426614174000",
    "workflow_version": "1.0"
  }
  ```
* **Error Responses**: 
  * `400 Bad Request` (Invalid input schema)
  * `409 Conflict` (Execution ID already exists)

### 2. List Executions
Retrieve a paginated, lightweight list of executions.

* **URL**: `/executions`
* **Method**: `GET`
* **Query Parameters**:
  * `status` (optional): Filter by status (e.g. `RUNNING`, `COMPLETED`)
  * `active_only` (optional): `true`/`false`
  * `terminal_only` (optional): `true`/`false`
  * `limit` (default 50)
  * `offset` (default 0)
* **Success Response**: `200 OK`
  ```json
  [
    {
      "id": "...",
      "workflow_type": "order_demo",
      "status": "RUNNING",
      "created_at": "2026-07-10T12:00:00Z"
    }
  ]
  ```

### 3. Get Execution Detail
Fetch full state, history, tasks, side-effects, and diagnosis for a specific execution.

* **URL**: `/executions/{execution_id}`
* **Method**: `GET`
* **Success Response**: `200 OK` (Returns full `ExecutionDetail` schema)
* **Error Responses**: `404 Not Found` (or unauthorized if wrong tenant)

### 4. Cancel Execution
Request cancellation of a running workflow.

* **URL**: `/executions/{execution_id}/cancel`
* **Method**: `POST`
* **Success Response**: `200 OK`
  ```json
  {
    "status": "CANCEL_REQUESTED",
    "action": "cancel_requested"
  }
  ```
* **Error Responses**: `409 Conflict` (Already terminal)

### 5. Send Signal
Inject a signal into a waiting execution.

* **URL**: `/executions/{execution_id}/signals`
* **Method**: `POST`
* **Body**:
  ```json
  {
    "signal_name": "approve",
    "payload": {"user": "bob"},
    "idempotency_key": "sig-123"
  }
  ```
* **Success Response**: `200 OK`
  ```json
  {"status": "ok"}
  ```

---

## Admin / Operator Endpoints

Admin endpoints require a token with `role: "admin"`. These bypass tenant isolation and provide powerful diagnostic and recovery tools.

### 1. List Stuck Executions
Find executions that the diagnosis layer has determined are stalled (e.g. dead workers, missing side effects, corrupt state).

* **URL**: `/executions/stuck`
* **Method**: `GET`
* **Query Parameters**: `limit`, `offset`
* **Success Response**: `200 OK` (Returns list of `ExecutionSummary` with `health` and `derived_state`)

### 2. Force Expire Task Lease
Force an active or dead task lease to expire, causing the scheduler to re-dispatch it.

* **URL**: `/tasks/{task_id}/force-expire-lease`
* **Method**: `POST`
* **Query Parameters**: `override` (boolean, default false. Set to true to violently expire a lease the system believes is still active).
* **Success Response**: `200 OK`
* **Error Responses**: `409 Conflict` (If active and override is false)

### 3. Run Reconciliation
Trigger a background sweep to find zombies and stuck states.

* **URL**: `/admin/reconciliation/run`
* **Method**: `POST`
* **Success Response**: `202 Accepted`
  ```json
  {
    "run_id": "...",
    "status": "started"
  }
  ```

### 4. Get Reconciliation Runs
* **URL**: `/admin/reconciliation/runs`
* **Method**: `GET`

### 5. View Audit Log
View all destructive admin operations (like lease force-expiration).

* **URL**: `/admin/audit`
* **Method**: `GET`
* **Success Response**: `200 OK`

---

## Health & Telemetry

* **URL**: `/health`
* **Method**: `GET`
* **Response**: `200 OK` `{"status": "ok"}`
