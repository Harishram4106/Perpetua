# Architecture

Perpetua's architecture consists of four major components:

1. **API Server**: Fast API service serving REST endpoints for clients and the Operator Console.
2. **Orchestrator**: A background process responsible for lifecycle sweeps (handling timeouts, cancellations, advancing workflows to their next step).
3. **Worker**: A background process responsible for claiming and executing Activity tasks.
4. **PostgreSQL Database**: The durable event-store and state database.

## Workflow Lifecycle

1. Client starts workflow via `/workflows/start`.
2. API writes `WorkflowExecution` and `WorkflowStarted` event, plus a `WORKFLOW_TASK`.
3. Orchestrator polls `WORKFLOW_TASK`, evaluates workflow logic (generator function).
4. If logic yields an Activity, Orchestrator writes `ActivityScheduled` event and creates an `ACTIVITY_TASK`.
5. Worker polls `ACTIVITY_TASK`, executes the activity.
6. Worker writes `ActivityCompleted` event and enqueues a new `WORKFLOW_TASK`.
7. Orchestrator resumes the workflow.
