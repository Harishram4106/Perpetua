/* generated using openapi-typescript-codegen -- do not edit */
/* istanbul ignore file */
/* tslint:disable */
/* eslint-disable */
import type { AdminAuditEventSchema } from '../models/AdminAuditEventSchema';
import type { ExecutionSummary } from '../models/ExecutionSummary';
import type { ReconciliationRunRequest } from '../models/ReconciliationRunRequest';
import type { CancelablePromise } from '../core/CancelablePromise';
import { OpenAPI } from '../core/OpenAPI';
import { request as __request } from '../core/request';
export class DefaultService {
    /**
     * List Stuck Executions
     * Return executions whose health is STUCK or ACTION_REQUIRED.
     * @param limit Max rows to return
     * @param offset Pagination offset
     * @returns ExecutionSummary Successful Response
     * @throws ApiError
     */
    public static listStuckExecutionsExecutionsStuckGet(
        limit: number = 50,
        offset?: number,
    ): CancelablePromise<Array<ExecutionSummary>> {
        return __request(OpenAPI, {
            method: 'GET',
            url: '/executions/stuck',
            query: {
                'limit': limit,
                'offset': offset,
            },
            errors: {
                422: `Validation Error`,
            },
        });
    }
    /**
     * Force Expire Lease
     * Admin action: Force-expire the lease on a task.
     *
     * PHASE 6 TIGHTENED SEMANTICS:
     * ────────────────────────────
     * The action is gated by the execution's current diagnosis.
     *
     * Allowed without override:
     * - Execution diagnosis is ACTION_REQUIRED   (lease expired, no side effect)
     * - Execution diagnosis is RESUMABLE_RECLAIMABLE (lease expired, side effect present)
     *
     * Requires ?override=true:
     * - Execution diagnosis is WAITING_ON_LEASE (lease is still valid)
     *
     * Always rejected:
     * - Execution is terminal
     * - Task is not in RUNNING status
     * - Task has no claimed_by
     * @param taskId
     * @param override If true, force-expire even an active (non-expired) lease. This is a dangerous operation and is separately audited.
     * @returns any Successful Response
     * @throws ApiError
     */
    public static forceExpireLeaseTasksTaskIdForceExpireLeasePost(
        taskId: string,
        override: boolean = false,
    ): CancelablePromise<any> {
        return __request(OpenAPI, {
            method: 'POST',
            url: '/tasks/{task_id}/force-expire-lease',
            path: {
                'task_id': taskId,
            },
            query: {
                'override': override,
            },
            errors: {
                422: `Validation Error`,
            },
        });
    }
    /**
     * List Audit Events
     * Return admin audit events, optionally filtered by execution.
     * @param executionId
     * @param limit
     * @returns AdminAuditEventSchema Successful Response
     * @throws ApiError
     */
    public static listAuditEventsAdminAuditGet(
        executionId?: (string | null),
        limit: number = 50,
    ): CancelablePromise<Array<AdminAuditEventSchema>> {
        return __request(OpenAPI, {
            method: 'GET',
            url: '/admin/audit',
            query: {
                'execution_id': executionId,
                'limit': limit,
            },
            errors: {
                422: `Validation Error`,
            },
        });
    }
    /**
     * Scheduler Summary
     * Fleet-level scheduler backlog summary.
     * @returns any Successful Response
     * @throws ApiError
     */
    public static schedulerSummaryAdminSchedulerSummaryGet(): CancelablePromise<any> {
        return __request(OpenAPI, {
            method: 'GET',
            url: '/admin/scheduler/summary',
        });
    }
    /**
     * List Workers
     * Return all registered workers with derived liveness state.
     * @returns any Successful Response
     * @throws ApiError
     */
    public static listWorkersAdminWorkersGet(): CancelablePromise<any> {
        return __request(OpenAPI, {
            method: 'GET',
            url: '/admin/workers',
        });
    }
    /**
     * Reconciliation Summary
     * Return the most recent reconciliation run.
     * @returns any Successful Response
     * @throws ApiError
     */
    public static reconciliationSummaryAdminReconciliationSummaryGet(): CancelablePromise<any> {
        return __request(OpenAPI, {
            method: 'GET',
            url: '/admin/reconciliation/summary',
        });
    }
    /**
     * List Reconciliation Findings
     * Return recent reconciliation findings.
     * @param limit
     * @returns any Successful Response
     * @throws ApiError
     */
    public static listReconciliationFindingsAdminReconciliationFindingsGet(
        limit: number = 100,
    ): CancelablePromise<any> {
        return __request(OpenAPI, {
            method: 'GET',
            url: '/admin/reconciliation/findings',
            query: {
                'limit': limit,
            },
            errors: {
                422: `Validation Error`,
            },
        });
    }
    /**
     * Run Reconciliation
     * @param requestBody
     * @returns any Successful Response
     * @throws ApiError
     */
    public static runReconciliationAdminReconciliationRunPost(
        requestBody?: ReconciliationRunRequest,
    ): CancelablePromise<any> {
        return __request(OpenAPI, {
            method: 'POST',
            url: '/admin/reconciliation/run',
            body: requestBody,
            mediaType: 'application/json',
            errors: {
                422: `Validation Error`,
            },
        });
    }
    /**
     * Health Live
     * Liveness probe: returns 200 if the server is running.
     * @returns any Successful Response
     * @throws ApiError
     */
    public static healthLiveHealthLiveGet(): CancelablePromise<any> {
        return __request(OpenAPI, {
            method: 'GET',
            url: '/health/live',
        });
    }
    /**
     * Health Ready
     * Readiness probe: returns 200 if the server is ready to accept traffic and DB is connected.
     * @returns any Successful Response
     * @throws ApiError
     */
    public static healthReadyHealthReadyGet(): CancelablePromise<any> {
        return __request(OpenAPI, {
            method: 'GET',
            url: '/health/ready',
        });
    }
    /**
     * Version Info
     * Return build / version info.
     * @returns any Successful Response
     * @throws ApiError
     */
    public static versionInfoVersionGet(): CancelablePromise<any> {
        return __request(OpenAPI, {
            method: 'GET',
            url: '/version',
        });
    }
}
