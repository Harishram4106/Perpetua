/* generated using openapi-typescript-codegen -- do not edit */
/* istanbul ignore file */
/* tslint:disable */
/* eslint-disable */
import type { ExecutionDetail } from '../models/ExecutionDetail';
import type { LightweightExecutionSummary } from '../models/LightweightExecutionSummary';
import type { SignalRequest } from '../models/SignalRequest';
import type { StartWorkflowRequest } from '../models/StartWorkflowRequest';
import type { StartWorkflowResponse } from '../models/StartWorkflowResponse';
import type { CancelablePromise } from '../core/CancelablePromise';
import { OpenAPI } from '../core/OpenAPI';
import { request as __request } from '../core/request';
export class WorkflowsService {
    /**
     * Start Workflow Execution
     * Initiates a new durable workflow execution. Validates input schema against the requested workflow version.
     * @param requestBody
     * @returns StartWorkflowResponse Workflow execution created
     * @throws ApiError
     */
    public static startWorkflowWorkflowsStartPost(
        requestBody: StartWorkflowRequest,
    ): CancelablePromise<StartWorkflowResponse> {
        return __request(OpenAPI, {
            method: 'POST',
            url: '/workflows/start',
            body: requestBody,
            mediaType: 'application/json',
            errors: {
                400: `Bad Request`,
                401: `Unauthorized`,
                403: `Forbidden`,
                404: `Not Found`,
                409: `Conflict`,
                422: `Validation Error`,
                429: `Too Many Requests`,
            },
        });
    }
    /**
     * Cancel Execution
     * Signals the engine to gracefully cancel a running workflow execution. Idempotent if already cancelled.
     * @param executionId
     * @returns any Successful Response
     * @throws ApiError
     */
    public static cancelExecutionExecutionsExecutionIdCancelPost(
        executionId: string,
    ): CancelablePromise<any> {
        return __request(OpenAPI, {
            method: 'POST',
            url: '/executions/{execution_id}/cancel',
            path: {
                'execution_id': executionId,
            },
            errors: {
                400: `Bad Request`,
                401: `Unauthorized`,
                403: `Forbidden`,
                404: `Not Found`,
                409: `Conflict`,
                422: `Validation Error`,
                429: `Too Many Requests`,
            },
        });
    }
    /**
     * Send Signal
     * Delivers an asynchronous signal to a running workflow execution.
     * @param executionId
     * @param requestBody
     * @returns any Successful Response
     * @throws ApiError
     */
    public static sendSignalExecutionsExecutionIdSignalsPost(
        executionId: string,
        requestBody: SignalRequest,
    ): CancelablePromise<any> {
        return __request(OpenAPI, {
            method: 'POST',
            url: '/executions/{execution_id}/signals',
            path: {
                'execution_id': executionId,
            },
            body: requestBody,
            mediaType: 'application/json',
            errors: {
                400: `Bad Request`,
                401: `Unauthorized`,
                403: `Forbidden`,
                404: `Not Found`,
                409: `Conflict`,
                422: `Validation Error`,
                429: `Too Many Requests`,
            },
        });
    }
    /**
     * List Executions
     * Returns a lightweight list of workflow executions. Only admins can see all executions; tenants see their own.
     * @param status Filter by exact execution status
     * @param health Filter by derived health bucket
     * @param activeOnly Only non-terminal executions
     * @param terminalOnly Only terminal executions
     * @param limit Max rows to return
     * @param offset Pagination offset
     * @returns LightweightExecutionSummary Successful Response
     * @throws ApiError
     */
    public static listExecutionsExecutionsGet(
        status?: (string | null),
        health?: (string | null),
        activeOnly: boolean = false,
        terminalOnly: boolean = false,
        limit: number = 50,
        offset?: number,
    ): CancelablePromise<Array<LightweightExecutionSummary>> {
        return __request(OpenAPI, {
            method: 'GET',
            url: '/executions',
            query: {
                'status': status,
                'health': health,
                'active_only': activeOnly,
                'terminal_only': terminalOnly,
                'limit': limit,
                'offset': offset,
            },
            errors: {
                400: `Bad Request`,
                401: `Unauthorized`,
                403: `Forbidden`,
                404: `Not Found`,
                409: `Conflict`,
                422: `Validation Error`,
                429: `Too Many Requests`,
            },
        });
    }
    /**
     * Get Execution Detail
     * Retrieves full historical details and state of a single workflow execution.
     * @param executionId
     * @returns ExecutionDetail Successful Response
     * @throws ApiError
     */
    public static getExecutionExecutionsExecutionIdGet(
        executionId: string,
    ): CancelablePromise<ExecutionDetail> {
        return __request(OpenAPI, {
            method: 'GET',
            url: '/executions/{execution_id}',
            path: {
                'execution_id': executionId,
            },
            errors: {
                400: `Bad Request`,
                401: `Unauthorized`,
                403: `Forbidden`,
                404: `Not Found`,
                409: `Conflict`,
                422: `Validation Error`,
                429: `Too Many Requests`,
            },
        });
    }
}
