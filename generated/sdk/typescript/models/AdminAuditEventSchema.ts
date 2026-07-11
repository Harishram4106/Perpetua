/* generated using openapi-typescript-codegen -- do not edit */
/* istanbul ignore file */
/* tslint:disable */
/* eslint-disable */
export type AdminAuditEventSchema = {
    id: string;
    execution_id: (string | null);
    task_id: (string | null);
    action_type: string;
    operator: (string | null);
    details: Record<string, any>;
    created_at: string;
};

