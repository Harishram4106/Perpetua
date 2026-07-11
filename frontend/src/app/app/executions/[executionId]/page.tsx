"use client";

import { use } from "react";
import Link from "next/link";
import { format } from "date-fns";
import { ArrowLeft } from "lucide-react";
import { useExecutionDetail, useCancelExecution } from "@/lib/api/hooks";
import { parseApiDate } from "@/lib/utils";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { StatusBadge } from "@/components/ui/status-badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { JsonBlock } from "@/components/ui/json-view";
import { EventTimeline } from "@/components/ui/event-timeline";

const TERMINAL = ["COMPLETED", "FAILED", "TIMED_OUT", "TERMINATED", "CANCELED", "CANCELLED"];

export default function ExecutionDetailPage({
  params,
}: {
  params: Promise<{ executionId: string }>;
}) {
  const { executionId } = use(params);
  const { data: detail, isLoading, error } = useExecutionDetail(executionId);
  const cancelMutation = useCancelExecution();

  if (isLoading)
    return (
      <div className="space-y-4">
        <Skeleton className="h-8 w-96" />
        <div className="grid gap-4 md:grid-cols-2">
          <Skeleton className="h-48" />
          <Skeleton className="h-48" />
        </div>
        <Skeleton className="h-64" />
      </div>
    );
  if (error || !detail)
    return (
      <div className="rounded-lg border border-[var(--border)] bg-[var(--surface)] p-8 text-center">
        <p className="text-sm text-[var(--status-critical)]">
          Error loading execution. It may not exist or you don&apos;t have access.
        </p>
        <Link href="/app/executions" className="mt-3 inline-block text-xs text-[var(--accent)] hover:underline">
          Back to executions
        </Link>
      </div>
    );

  // The API returns execution fields flat at the top level, with
  // events/tasks/diagnosis alongside them.
  const execution = detail as any;
  const { diagnosis, derived_state, events, timers, result } = detail as any;
  const isTerminal = TERMINAL.includes(execution?.status || "");
  const healthy = diagnosis?.health?.includes("HEALTHY") || execution.status === "COMPLETED";

  return (
    <div className="space-y-5">
      <div>
        <Link
          href="/app/executions"
          className="mb-3 inline-flex items-center gap-1 text-xs text-[var(--text-3)] hover:text-[var(--text-1)]"
        >
          <ArrowLeft className="h-3 w-3" />
          Executions
        </Link>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <h1 className="font-mono text-lg font-semibold tracking-tight">
              {execution.id.split("-")[0]}…
            </h1>
            <StatusBadge status={execution.status} />
          </div>
          {!isTerminal && (
            <Button
              variant="destructive"
              size="sm"
              onClick={() => cancelMutation.mutate(execution.id)}
              disabled={cancelMutation.isPending}
            >
              {cancelMutation.isPending ? "Cancelling…" : "Cancel execution"}
            </Button>
          )}
        </div>
      </div>

      <div className="grid gap-4 lg:grid-cols-3">
        {/* Summary */}
        <Card className="lg:col-span-2">
          <CardHeader className="pb-3">
            <CardTitle>Summary</CardTitle>
          </CardHeader>
          <CardContent className="grid grid-cols-1 gap-x-8 gap-y-3 text-sm sm:grid-cols-2">
            <Field label="Execution ID">
              <span className="break-all font-mono text-xs">{execution.id}</span>
            </Field>
            <Field label="Workflow">
              {execution.workflow_type}{" "}
              <span className="text-[var(--text-3)]">v{execution.workflow_version}</span>
            </Field>
            <Field label="Created">
              <span className="tabular-nums">{format(parseApiDate(execution.created_at), "PPpp")}</span>
            </Field>
            <Field label="Current seq">
              <span className="font-mono">{execution.current_seq}</span>
            </Field>
            {execution.deadline_at && (
              <Field label="Deadline">
                <span className="tabular-nums">{format(parseApiDate(execution.deadline_at), "PPpp")}</span>
              </Field>
            )}
            {execution.terminal_reason && (
              <Field label="Terminal reason">
                <span className="text-[var(--status-critical)]">{execution.terminal_reason}</span>
              </Field>
            )}
          </CardContent>
        </Card>

        {/* Health */}
        <Card>
          <CardHeader className="pb-3">
            <CardTitle>Health</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3 text-sm">
            <Field label="Diagnosis">
              <span
                className="inline-flex items-center gap-1.5 text-sm font-medium"
                style={{ color: healthy ? "var(--status-good)" : "var(--status-serious)" }}
              >
                <span
                  aria-hidden
                  className="h-1.5 w-1.5 rounded-full"
                  style={{ backgroundColor: healthy ? "var(--status-good)" : "var(--status-serious)" }}
                />
                {diagnosis?.health || "UNKNOWN"}
              </span>
            </Field>
            <Field label="Derived state">
              <span className="text-[var(--text-2)]">{derived_state || "—"}</span>
            </Field>
            {timers?.length > 0 && (
              <Field label="Timers">
                {timers.map((t: any) => (
                  <div key={t.id} className="text-xs text-[var(--text-2)]">
                    <StatusBadge status={t.status} className="mr-2" />
                    fires {format(parseApiDate(t.fire_at), "PPpp")}
                  </div>
                ))}
              </Field>
            )}
          </CardContent>
        </Card>
      </div>

      {/* Result — first-class when terminal */}
      {result != null && (
        <Card>
          <CardHeader className="pb-3">
            <CardTitle>Result</CardTitle>
          </CardHeader>
          <CardContent>
            <JsonBlock data={result} />
          </CardContent>
        </Card>
      )}

      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader className="pb-3">
            <CardTitle>Input payload</CardTitle>
          </CardHeader>
          <CardContent>
            <JsonBlock data={execution.input} />
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-3">
            <CardTitle>Event history</CardTitle>
          </CardHeader>
          <CardContent>
            <EventTimeline events={events ?? []} />
          </CardContent>
        </Card>
      </div>
    </div>
  );
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div>
      <div className="mb-0.5 text-xs font-medium uppercase tracking-wider text-[var(--text-3)]">
        {label}
      </div>
      <div>{children}</div>
    </div>
  );
}
