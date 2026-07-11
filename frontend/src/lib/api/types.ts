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
}

export interface ExecutionDetail {
  execution: WorkflowExecution;
  health: {
    state: string;
    is_terminal: boolean;
    active_wait: string | null;
  };
  tasks: any[];
  side_effects: any[];
  timers: any[];
  latest_checkpoint_seq: number;
  events?: any[];
  diagnosis?: any;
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
  enqueued_tasks: number;
  active_leases: number;
  expired_leases: number;
  oldest_queued_task_age_seconds: number;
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
