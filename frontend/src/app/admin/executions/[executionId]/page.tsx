"use client";

import { parseApiDate } from "@/lib/utils";

import { use } from "react";
import { format } from "date-fns";
import {
  useExecutionDetail,
  useCancelExecution,
  useSendSignal,
  useForceExpireLease,
} from "@/lib/api/hooks";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";

export default function AdminExecutionDetailPage({
  params,
}: {
  params: Promise<{ executionId: string }>;
}) {
  const { executionId } = use(params);
  const { data: detail, isLoading, error } = useExecutionDetail(executionId);
  const cancelMutation = useCancelExecution();
  const signalMutation = useSendSignal();
  const forceExpireMutation = useForceExpireLease();

  if (isLoading) return <div className="p-8">Loading execution details...</div>;
  if (error || !detail)
    return <div className="p-8 text-red-500">Error loading execution.</div>;

  // The API returns execution fields flat at the top level, with
  // events/tasks/side_effects/timers/diagnosis alongside them.
  const execution = detail as any;
  const {
    tasks,
    side_effects,
    timers,
    latest_checkpoint_seq,
    events,
    diagnosis,
  } = detail as any;
  const isTerminal = [
    "COMPLETED",
    "FAILED",
    "TIMED_OUT",
    "TERMINATED",
    "CANCELED",
  ].includes(execution?.status || "");

  return (
    <div className="space-y-6 max-w-7xl mx-auto">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">
            Execution Deep Dive
          </h1>
          <p className="text-sm text-slate-500 font-mono">
            {execution.execution_id}
          </p>
        </div>
        <div className="flex gap-2">
          {!isTerminal && (
            <Button
              variant="destructive"
              onClick={() => cancelMutation.mutate(execution.execution_id)}
              disabled={cancelMutation.isPending}
            >
              Cancel Execution
            </Button>
          )}
        </div>
      </div>

      <div className="grid gap-6 md:grid-cols-2 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader>
            <CardTitle>Summary</CardTitle>
          </CardHeader>
          <CardContent className="space-y-4 text-sm">
            <div className="grid grid-cols-4 gap-2">
              <span className="text-slate-500">Tenant</span>
              <span className="col-span-3">
                {execution.tenant_id ? (
                  <Badge variant="outline">{execution.tenant_id}</Badge>
                ) : (
                  "System"
                )}
              </span>

              <span className="text-slate-500">Workflow</span>
              <span className="col-span-3">
                {execution.workflow_type} (v{execution.workflow_version})
              </span>

              <span className="text-slate-500">Status</span>
              <span className="col-span-3">
                <Badge>{execution.status}</Badge>
              </span>

              <span className="text-slate-500">Terminal Reason</span>
              <span className="col-span-3 text-red-500 whitespace-pre-wrap">
                {execution?.terminal_reason || "-"}
              </span>
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Health / Diagnosis</CardTitle>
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
                {diagnosis?.derived_state || "None"}
              </span>

              <span className="text-slate-500">Checkpoint</span>
              <span className="col-span-2">{latest_checkpoint_seq}</span>
            </div>

            {diagnosis?.derived_reason && (
              <div className="mt-4 p-3 bg-red-50 border border-red-200 rounded-md">
                <h4 className="font-semibold text-red-800 text-xs mb-2">
                  Diagnosis Reason
                </h4>
                <p className="text-xs text-red-700">
                  {diagnosis.derived_reason}
                </p>
              </div>
            )}
          </CardContent>
        </Card>
      </div>

      <div className="grid gap-6 md:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Tasks ({tasks?.length || 0})</CardTitle>
          </CardHeader>
          <CardContent>
            {tasks?.length > 0 ? (
              <div className="space-y-3">
                {tasks.map((t: any) => (
                  <div key={t.id} className="text-xs border p-3 rounded-md">
                    <div className="flex justify-between mb-1">
                      <span className="font-mono text-slate-700">
                        {t.id.split("-")[0]}
                      </span>
                      <Badge variant="outline">{t.status}</Badge>
                    </div>
                    <p className="text-slate-500">Type: {t.task_type}</p>
                    {t.claimed_by && (
                      <p className="text-slate-500">Worker: {t.claimed_by}</p>
                    )}

                    {t.status === "RUNNING" && t.claimed_by && (
                      <div className="mt-2">
                        <Button
                          variant="destructive"
                          size="sm"
                          className="h-6 text-[10px]"
                          onClick={() => {
                            if (
                              window.confirm(
                                "Are you sure you want to force-expire this task lease?",
                              )
                            ) {
                              // Assuming we don't have useForceExpireLease hooked up here yet, I'll add it.
                              forceExpireMutation.mutate({
                                taskId: t.id,
                                override: true,
                              });
                            }
                          }}
                        >
                          Force Expire Lease
                        </Button>
                      </div>
                    )}
                  </div>
                ))}
              </div>
            ) : (
              <p className="text-sm text-slate-500">No active tasks.</p>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Timers ({timers?.length || 0})</CardTitle>
          </CardHeader>
          <CardContent>
            {timers?.length > 0 ? (
              <div className="space-y-3">
                {timers.map((t: any) => (
                  <div key={t.id} className="text-xs border p-3 rounded-md">
                    <div className="flex justify-between mb-1">
                      <span className="font-semibold">{t.timer_id}</span>
                      <Badge variant="outline">{t.status}</Badge>
                    </div>
                    <p className="text-slate-500">
                      Fires at: {format(parseApiDate(t.fire_at), "PPpp")}
                    </p>
                  </div>
                ))}
              </div>
            ) : (
              <p className="text-sm text-slate-500">No active timers.</p>
            )}
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Raw Payload JSON</CardTitle>
        </CardHeader>
        <CardContent>
          <details className="cursor-pointer group">
            <summary className="text-sm font-medium text-slate-700 group-hover:text-blue-600">
              Click to expand raw JSON payload
            </summary>
            <pre className="mt-4 bg-slate-900 text-slate-50 p-4 rounded-md overflow-x-auto text-xs">
              {JSON.stringify(execution, null, 2)}
            </pre>
          </details>
        </CardContent>
      </Card>
    </div>
  );
}
