/* generated using openapi-typescript-codegen -- do not edit */
/* istanbul ignore file */
/* tslint:disable */
/* eslint-disable */
/**
 * Derived operational diagnosis for an execution.
 */
export type DiagnosisSchema = {
    health: string;
    derived_state: string;
    derived_reason: string;
    admin_actions: Array<string>;
    affected_task_id?: (string | null);
    severity?: string;
    repairability?: string;
};

