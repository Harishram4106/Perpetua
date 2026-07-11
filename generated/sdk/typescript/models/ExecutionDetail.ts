/* generated using openapi-typescript-codegen -- do not edit */
/* istanbul ignore file */
/* tslint:disable */
/* eslint-disable */
import type { DiagnosisSchema } from './DiagnosisSchema';
import type { EventSchema } from './EventSchema';
import type { SideEffectSchema } from './SideEffectSchema';
import type { TaskSchema } from './TaskSchema';
import type { TimerSchema } from './TimerSchema';
export type ExecutionDetail = {
    id: string;
    workflow_type: string;
    workflow_version: string;
    status: string;
    input: Record<string, any>;
    current_seq: number;
    created_at: string;
    updated_at: string;
    deadline_at?: (string | null);
    cancel_requested_at?: (string | null);
    terminal_reason?: (string | null);
    events: Array<EventSchema>;
    tasks: Array<TaskSchema>;
    side_effects: Array<SideEffectSchema>;
    timers?: Array<TimerSchema>;
    derived_state?: (string | null);
    diagnosis?: (DiagnosisSchema | null);
    patch_decisions?: Record<string, boolean>;
    latest_checkpoint_seq?: number;
    is_replaying_from_checkpoint?: boolean;
};

