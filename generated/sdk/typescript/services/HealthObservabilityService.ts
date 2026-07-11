/* generated using openapi-typescript-codegen -- do not edit */
/* istanbul ignore file */
/* tslint:disable */
/* eslint-disable */
import type { CancelablePromise } from '../core/CancelablePromise';
import { OpenAPI } from '../core/OpenAPI';
import { request as __request } from '../core/request';
export class HealthObservabilityService {
    /**
     * Prometheus Metrics
     * Exposes Prometheus metrics for the Perpetua API.
     * @returns any Successful Response
     * @throws ApiError
     */
    public static getMetricsMetricsGet(): CancelablePromise<any> {
        return __request(OpenAPI, {
            method: 'GET',
            url: '/metrics',
        });
    }
    /**
     * Liveness Probe
     * Check if the application is running.
     * @returns any Successful Response
     * @throws ApiError
     */
    public static livenessLiveGet(): CancelablePromise<any> {
        return __request(OpenAPI, {
            method: 'GET',
            url: '/live',
        });
    }
    /**
     * Health Check
     * Verifies database connectivity.
     * @returns any Successful Response
     * @throws ApiError
     */
    public static healthHealthGet(): CancelablePromise<any> {
        return __request(OpenAPI, {
            method: 'GET',
            url: '/health',
        });
    }
    /**
     * Readiness Probe
     * Checks if migrations are applied and DB is fully operational.
     * @returns any Successful Response
     * @throws ApiError
     */
    public static readinessReadyGet(): CancelablePromise<any> {
        return __request(OpenAPI, {
            method: 'GET',
            url: '/ready',
        });
    }
}
