/* generated using openapi-typescript-codegen -- do not edit */
/* istanbul ignore file */
/* tslint:disable */
/* eslint-disable */
export type ReconciliationRunRequest = {
    mode?: ReconciliationRunRequest.mode;
    limit?: number;
    execution_id?: (string | null);
};
export namespace ReconciliationRunRequest {
    export enum mode {
        DIAGNOSE = 'diagnose',
        REPAIR = 'repair',
    }
}

