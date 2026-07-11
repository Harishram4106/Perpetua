/* generated using openapi-typescript-codegen -- do not edit */
/* istanbul ignore file */
/* tslint:disable */
/* eslint-disable */
export type LightweightExecutionSummary = {
    id: string;
    workflow_type: string;
    workflow_version: string;
    status: string;
    created_at: string;
    deadline_at?: (string | null);
    cancel_requested_at?: (string | null);
    terminal_reason?: (string | null);
    current_seq: number;
};

