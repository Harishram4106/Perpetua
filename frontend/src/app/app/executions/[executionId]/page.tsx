"use client";

import { parseApiDate } from "@/lib/utils";

import { use } from "react";
import { format } from "date-fns";
import { useExecutionDetail, useCancelExecution } from "@/lib/api/hooks";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";

export default function ExecutionDetailPage({
  params,
}: {
  params: Promise<{ executionId: string }>;
}) {
  const { executionId } = use(params);
  const { data: detail, isLoading, error } = useExecutionDetail(executionId);
  const cancelMutation = useCancelExecution();

  if (isLoading) return <div className="p-8">Loading execution details...</div>;
  if (error || !detail)
    return (
      <div className="p-8 text-red-500">
        Error loading execution. It may not exist or you don't have access.
      </div>
    );

  // The API returns execution fields flat at the top level, with
  // events/tasks/diagnosis alongside them.
  const execution = detail as any;
  const { diagnosis, derived_state } = detail as any;
  const isTerminal = [
    "COMPLETED",
    "FAILED",
    "TIMED_OUT",
    "TERMINATED",
    "CANCELED",
  ].includes(execution?.status || "");

  return (
    <div className="space-y-6 max-w-5xl">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-bold tracking-tight">
          Execution {execution.id.split("-")[0]}...
        </h1>
        {!isTerminal && (
          <Button
            variant="destructive"
            onClick={() => cancelMutation.mutate(execution.id)}
            disabled={cancelMutation.isPending}
          >
            {cancelMutation.isPending ? "Canceling..." : "Cancel Execution"}
          </Button>
        )}
      </div>

      <div className="grid gap-6 md:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Summary</CardTitle>
          </CardHeader>
          <CardContent className="space-y-4 text-sm">
            <div className="grid grid-cols-3 gap-2">
              <span className="text-slate-500">Execution ID</span>
              <span className="col-span-2 font-mono">{execution.id}</span>

              <span className="text-slate-500">Workflow</span>
              <span className="col-span-2">
                {execution.workflow_type} (v{execution.workflow_version})
              </span>

              <span className="text-slate-500">Status</span>
              <span className="col-span-2">
                <Badge>{execution.status}</Badge>
              </span>

              <span className="text-slate-500">Created At</span>
              <span className="col-span-2">
                {format(parseApiDate(execution.created_at), "PPpp")}
              </span>

              {execution.deadline_at && (
                <>
                  <span className="text-slate-500">Deadline</span>
                  <span className="col-span-2">
                    {format(parseApiDate(execution.deadline_at), "PPpp")}
                  </span>
                </>
              )}

              {execution.terminal_reason && (
                <>
                  <span className="text-slate-500 text-red-600 font-medium mt-2">
                    Terminal Reason
                  </span>
                  <span className="col-span-2 text-red-600 mt-2 whitespace-pre-wrap">
                    {execution.terminal_reason}
                  </span>
                </>
              )}
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>State & Health</CardTitle>
          </CardHeader>
          <CardContent className="space-y-4 text-sm">
            <div className="grid grid-cols-3 gap-2">
              <span className="text-slate-500">Health</span>
              <span className="col-span-2">
                <Badge
                  variant={
                    diagnosis?.health?.includes("HEALTHY")
                      ? "success"
                      : "destructive"
                  }
                >
                  {diagnosis?.health || "UNKNOWN"}
                </Badge>
              </span>

              <span className="text-slate-500">Derived State</span>
              <span className="col-span-2">
                {derived_state || "None"}
              </span>
            </div>
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Input Payload</CardTitle>
        </CardHeader>
        <CardContent>
          <pre className="bg-slate-900 text-slate-50 p-4 rounded-md overflow-x-auto text-xs">
            {JSON.stringify(execution.input, null, 2)}
          </pre>
        </CardContent>
      </Card>
    </div>
  );
}
