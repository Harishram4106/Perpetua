/* generated using openapi-typescript-codegen -- do not edit */
/* istanbul ignore file */
/* tslint:disable */
/* eslint-disable */
import type { CheckoutRequest } from '../models/CheckoutRequest';
import type { CancelablePromise } from '../core/CancelablePromise';
import { OpenAPI } from '../core/OpenAPI';
import { request as __request } from '../core/request';
export class BillingService {
    /**
     * Create Checkout Session
     * Create a Stripe Checkout session to upgrade the tenant's plan.
     * @param requestBody
     * @returns any Successful Response
     * @throws ApiError
     */
    public static createCheckoutSessionBillingCheckoutPost(
        requestBody: CheckoutRequest,
    ): CancelablePromise<any> {
        return __request(OpenAPI, {
            method: 'POST',
            url: '/billing/checkout',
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
     * Get Billing Dashboard
     * Fetch current billing and quota usage for the tenant.
     * @returns any Successful Response
     * @throws ApiError
     */
    public static getBillingDashboardBillingDashboardGet(): CancelablePromise<any> {
        return __request(OpenAPI, {
            method: 'GET',
            url: '/billing/dashboard',
            errors: {
                400: `Bad Request`,
                401: `Unauthorized`,
                403: `Forbidden`,
                404: `Not Found`,
                409: `Conflict`,
                429: `Too Many Requests`,
            },
        });
    }
    /**
     * Stripe Webhook
     * Handle async Stripe webhook events for checkout and subscription updates.
     * @returns any Successful Response
     * @throws ApiError
     */
    public static stripeWebhookBillingWebhookPost(): CancelablePromise<any> {
        return __request(OpenAPI, {
            method: 'POST',
            url: '/billing/webhook',
            errors: {
                400: `Bad Request`,
                401: `Unauthorized`,
                403: `Forbidden`,
                404: `Not Found`,
                409: `Conflict`,
                429: `Too Many Requests`,
            },
        });
    }
}
