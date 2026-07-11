import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "./client";
import {
  WorkflowExecution,
  ExecutionDetail,
  StartWorkflowRequest,
  SchedulerSummary,
  ReconciliationSummary,
  ReconciliationFinding,
  WorkerInfo,
} from "./types";

export function useExecutions(limit = 50) {
  return useQuery<WorkflowExecution[]>({
    queryKey: ["executions", limit],
    queryFn: () => api.get(`/executions?limit=${limit}`),
    refetchInterval: 5000,
  });
}

export function useExecutionDetail(executionId: string) {
  return useQuery<ExecutionDetail>({
    queryKey: ["execution", executionId],
    queryFn: () => api.get(`/executions/${executionId}`),
    refetchInterval: 3000,
  });
}

export function useStartWorkflow() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (req: StartWorkflowRequest) =>
      api.post("/workflows/start", req),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["executions"] });
    },
  });
}

export function useCancelExecution() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (executionId: string) =>
      api.post(`/executions/${executionId}/cancel`),
    onSuccess: (_, executionId) => {
      queryClient.invalidateQueries({ queryKey: ["execution", executionId] });
      queryClient.invalidateQueries({ queryKey: ["executions"] });
    },
  });
}

export function useSendSignal() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      executionId,
      signalName,
      payload,
    }: {
      executionId: string;
      signalName: string;
      payload: any;
    }) =>
      api.post(`/executions/${executionId}/signals`, {
        signal_name: signalName,
        payload,
      }),
    onSuccess: (_, { executionId }) => {
      queryClient.invalidateQueries({ queryKey: ["execution", executionId] });
    },
  });
}

// Admin Hooks
export function useSchedulerSummary() {
  return useQuery<SchedulerSummary>({
    queryKey: ["scheduler-summary"],
    queryFn: () => api.get("/admin/scheduler/summary"),
    refetchInterval: 5000,
  });
}

export function useWorkers() {
  return useQuery<WorkerInfo[]>({
    queryKey: ["workers"],
    queryFn: () => api.get("/admin/workers"),
    refetchInterval: 5000,
  });
}

export function useReconciliationSummary() {
  return useQuery<ReconciliationSummary>({
    queryKey: ["reconciliation-summary"],
    queryFn: () => api.get("/admin/reconciliation/summary"),
    refetchInterval: 5000,
  });
}

export function useReconciliationFindings() {
  return useQuery<ReconciliationFinding[]>({
    queryKey: ["reconciliation-findings"],
    queryFn: () => api.get("/admin/reconciliation/findings"),
    refetchInterval: 5000,
  });
}

export function useRunReconciliation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => api.post("/admin/reconciliation/run"),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["reconciliation-summary"] });
      queryClient.invalidateQueries({ queryKey: ["reconciliation-findings"] });
    },
  });
}

export function useAuditEvents() {
  return useQuery<any[]>({
    queryKey: ["audit"],
    queryFn: () => api.get("/admin/audit"),
    refetchInterval: 5000,
  });
}

export function useForceExpireLease() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      taskId,
      override,
    }: {
      taskId: string;
      override?: boolean;
    }) =>
      api.post(
        `/tasks/${taskId}/force-expire-lease${override ? "?override=true" : ""}`,
      ),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["execution"] });
    },
  });
}
