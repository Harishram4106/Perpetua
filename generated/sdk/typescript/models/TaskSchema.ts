/* generated using openapi-typescript-codegen -- do not edit */
/* istanbul ignore file */
/* tslint:disable */
/* eslint-disable */
export type TaskSchema = {
    id: string;
    task_type: string;
    status: string;
    attempt: number;
    related_seq: (number | null);
    claimed_by: (string | null);
    claimed_at: (string | null);
    lease_expires_at: (string | null);
    last_heartbeat_at: (string | null);
    available_at: (string | null);
    created_at: string;
};

