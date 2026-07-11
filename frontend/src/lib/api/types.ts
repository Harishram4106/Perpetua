export interface WorkflowExecution {
  id: string;
  workflow_type: string;
  workflow_version: string;
  status: string;
  terminal_reason: string | null;
  current_seq: number;
  created_at: string;
  deadline_at: string | null;
  cancel_requested_at: string | null;
  tenant_id?: string | null;
}

// Execution fields arrive flat at the top level, with related collections
// (events/tasks/side_effects/timers) and diagnosis alongside them.
export interface ExecutionDetail extends WorkflowExecution {
  input: any;
  result: any | null;
  updated_at: string;
  tasks: any[];
  side_effects: any[];
  timers: any[];
  latest_checkpoint_seq: number;
  is_replaying_from_checkpoint: boolean;
  events: any[];
  diagnosis?: any;
  derived_state?: string | null;
  patch_decisions?: Record<string, boolean>;
}

export interface StartWorkflowRequest {
  workflow_type: string;
  workflow_version?: string;
  input: any;
}

export interface WorkerInfo {
  worker_id: string;
  started_at: string;
  last_heartbeat_at: string;
  max_leased_slots: number;
  liveness: string;
}

export interface SchedulerSummary {
  task_backlog: {
    resumable_phase2_reclaimable: number;
    expired_lease_no_side_effect: number;
    pending_workflow_tasks: number;
    fresh_activity_tasks: number;
    retry_eligible_activity_tasks: number;
    retry_delayed_activity_tasks: number;
    currently_leased_activity_tasks: number;
  };
  execution_health: { total: number; running: number; cancel_requested: number; terminal: number };
  worker_pressure: any[];
  soonest_lease_expiry_utc: string | null;
  backlog_by_workflow_type: any[];
}

export interface ReconciliationSummary {
  run_id: string;
  started_at: string;
  finished_at: string | null;
  findings_count: number;
  auto_repairs_count: number;
}

export interface ReconciliationFinding {
  id: number;
  execution_id: string;
  finding_type: string;
  severity: string;
  details: string;
  repairable: boolean;
  resolved: boolean;
  resolved_at: string | null;
  created_at: string;
}
