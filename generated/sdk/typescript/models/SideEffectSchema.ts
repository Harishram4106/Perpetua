/* generated using openapi-typescript-codegen -- do not edit */
/* istanbul ignore file */
/* tslint:disable */
/* eslint-disable */
export type SideEffectSchema = {
    id: string;
    idempotency_key: string;
    status: string;
    target: string;
    payload: Record<string, any>;
    result: (Record<string, any> | null);
    attempt: number;
    last_error: (string | null);
    lease_expires_at: (string | null);
    created_at: string;
};

