/* generated using openapi-typescript-codegen -- do not edit */
/* istanbul ignore file */
/* tslint:disable */
/* eslint-disable */
import type { InviteMember } from '../models/InviteMember';
import type { OrgCreate } from '../models/OrgCreate';
import type { OrgDetailResponse } from '../models/OrgDetailResponse';
import type { OrgResponse } from '../models/OrgResponse';
import type { CancelablePromise } from '../core/CancelablePromise';
import { OpenAPI } from '../core/OpenAPI';
import { request as __request } from '../core/request';
export class OrganizationsService {
    /**
     * List Organizations
     * Returns a list of organizations the caller is a member of.
     * @returns OrgResponse Successful Response
     * @throws ApiError
     */
    public static listOrganizationsOrganizationsGet(): CancelablePromise<Array<OrgResponse>> {
        return __request(OpenAPI, {
            method: 'GET',
            url: '/organizations',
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
     * Create Organization
     * Creates a new organization and assigns the caller as the owner.
     * @param requestBody
     * @returns OrgResponse Organization created
     * @throws ApiError
     */
    public static createOrganizationOrganizationsPost(
        requestBody: OrgCreate,
    ): CancelablePromise<OrgResponse> {
        return __request(OpenAPI, {
            method: 'POST',
            url: '/organizations',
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
     * Get Organization
     * Returns details for a specific organization, including member list.
     * @param orgId
     * @returns OrgDetailResponse Successful Response
     * @throws ApiError
     */
    public static getOrganizationOrganizationsOrgIdGet(
        orgId: string,
    ): CancelablePromise<OrgDetailResponse> {
        return __request(OpenAPI, {
            method: 'GET',
            url: '/organizations/{org_id}',
            path: {
                'org_id': orgId,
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
     * Invite Member
     * Invites an existing user to the organization. Caller must be owner or admin.
     * @param orgId
     * @param requestBody
     * @returns any Successful Response
     * @throws ApiError
     */
    public static inviteMemberOrganizationsOrgIdMembersPost(
        orgId: string,
        requestBody: InviteMember,
    ): CancelablePromise<any> {
        return __request(OpenAPI, {
            method: 'POST',
            url: '/organizations/{org_id}/members',
            path: {
                'org_id': orgId,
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
}
