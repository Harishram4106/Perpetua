/* generated using openapi-typescript-codegen -- do not edit */
/* istanbul ignore file */
/* tslint:disable */
/* eslint-disable */
import type { APIKeyCreate } from '../models/APIKeyCreate';
import type { APIKeyCreateResponse } from '../models/APIKeyCreateResponse';
import type { APIKeyResponse } from '../models/APIKeyResponse';
import type { CancelablePromise } from '../core/CancelablePromise';
import { OpenAPI } from '../core/OpenAPI';
import { request as __request } from '../core/request';
export class ApiKeysService {
    /**
     * Create API Key
     * Creates a new API key for a tenant organization. Returns the secret key only once.
     * @param requestBody
     * @returns APIKeyCreateResponse API Key created
     * @throws ApiError
     */
    public static createApiKeyApiKeysPost(
        requestBody: APIKeyCreate,
    ): CancelablePromise<APIKeyCreateResponse> {
        return __request(OpenAPI, {
            method: 'POST',
            url: '/api-keys',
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
     * List API Keys
     * Returns a list of all active API keys for the specified organization.
     * @param organizationId
     * @returns APIKeyResponse Successful Response
     * @throws ApiError
     */
    public static listApiKeysApiKeysOrganizationIdGet(
        organizationId: string,
    ): CancelablePromise<Array<APIKeyResponse>> {
        return __request(OpenAPI, {
            method: 'GET',
            url: '/api-keys/{organization_id}',
            path: {
                'organization_id': organizationId,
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
     * Revoke API Key
     * Revokes and deletes an API key. Rejects subsequent requests made with it.
     * @param organizationId
     * @param keyId
     * @returns any Successful Response
     * @throws ApiError
     */
    public static revokeApiKeyApiKeysOrganizationIdKeyIdDelete(
        organizationId: string,
        keyId: string,
    ): CancelablePromise<any> {
        return __request(OpenAPI, {
            method: 'DELETE',
            url: '/api-keys/{organization_id}/{key_id}',
            path: {
                'organization_id': organizationId,
                'key_id': keyId,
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
