"use client";

import { use } from "react";
import Link from "next/link";
import { format } from "date-fns";
import { ArrowLeft } from "lucide-react";
import {
  useExecutionDetail,
  useCancelExecution,
  useForceExpireLease,
} from "@/lib/api/hooks";
import { parseApiDate } from "@/lib/utils";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { StatusBadge } from "@/components/ui/status-badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { JsonView, JsonBlock } from "@/components/ui/json-view";
import { EventTimeline } from "@/components/ui/event-timeline";

const TERMINAL = ["COMPLETED", "FAILED", "TIMED_OUT", "TERMINATED", "CANCELED", "CANCELLED"];

export default function AdminExecutionDetailPage({
  params,
}: {
  params: Promise<{ executionId: string }>;
}) {
  const { executionId } = use(params);
  const { data: detail, isLoading, error } = useExecutionDetail(executionId);
  const cancelMutation = useCancelExecution();
  const forceExpireMutation = useForceExpireLease();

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
        <p className="text-sm text-[var(--status-critical)]">Error loading execution.</p>
        <Link href="/admin/executions" className="mt-3 inline-block text-xs text-[var(--accent)] hover:underline">
          Back to global executions
        </Link>
      </div>
    );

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
    derived_state,
    result,
  } = detail as any;
  const isTerminal = TERMINAL.includes(execution?.status || "");
  const healthy = diagnosis?.health?.includes("HEALTHY") || execution.status === "COMPLETED";

  return (
    <div className="space-y-5">
      <div>
        <Link
          href="/admin/executions"
          className="mb-3 inline-flex items-center gap-1 text-xs text-[var(--text-3)] hover:text-[var(--text-1)]"
        >
          <ArrowLeft className="h-3 w-3" />
          Global executions
        </Link>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <h1 className="font-mono text-lg font-semibold tracking-tight">
              {execution.id.split("-")[0]}…
            </h1>
            <StatusBadge status={execution.status} />
            {execution.tenant_id && (
              <span className="rounded border border-[var(--border-strong)] px-2 py-0.5 font-mono text-[10px] text-[var(--text-3)]">
                {execution.tenant_id}
              </span>
            )}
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
            <Field label="Latest checkpoint seq">
              <span className="font-mono">{latest_checkpoint_seq}</span>
            </Field>
            {execution.terminal_reason && (
              <Field label="Terminal reason">
                <span className="text-[var(--status-critical)]">{execution.terminal_reason}</span>
              </Field>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-3">
            <CardTitle>Health / diagnosis</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3 text-sm">
            <Field label="Health">
              <span
                className="inline-flex items-center gap-1.5 font-medium"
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
            {diagnosis?.derived_reason && (
              <div className="rounded-md border border-[rgba(208,59,59,0.4)] bg-[rgba(208,59,59,0.08)] p-3">
                <div className="mb-1 text-xs font-semibold text-[var(--status-critical)]">
                  Diagnosis reason
                </div>
                <p className="text-xs text-[var(--text-2)]">{diagnosis.derived_reason}</p>
              </div>
            )}
          </CardContent>
        </Card>
      </div>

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

      <div className="grid gap-4 lg:grid-cols-3">
        {/* Tasks */}
        <Card>
          <CardHeader className="pb-3">
            <CardTitle>Tasks ({tasks?.length || 0})</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            {tasks?.length > 0 ? (
              tasks.map((t: any) => (
                <div key={t.id} className="rounded-md border border-[var(--border)] bg-[var(--surface-2)] p-3 text-xs">
                  <div className="mb-1.5 flex items-center justify-between gap-2">
                    <span className="font-mono text-[var(--text-2)]">{t.id.split("-")[0]}</span>
                    <StatusBadge status={t.status} />
                  </div>
                  <p className="text-[var(--text-3)]">{t.task_type}</p>
                  {t.claimed_by && <p className="mt-0.5 font-mono text-[10px] text-[var(--text-3)]">{t.claimed_by}</p>}
                  {t.status === "RUNNING" && t.claimed_by && (
                    <Button
                      variant="destructive"
                      size="sm"
                      className="mt-2 h-6 text-[10px]"
                      onClick={() => {
                        if (window.confirm("Force-expire this task lease?")) {
                          forceExpireMutation.mutate({ taskId: t.id, override: true });
                        }
                      }}
                    >
                      Force expire lease
                    </Button>
                  )}
                </div>
              ))
            ) : (
              <p className="text-sm text-[var(--text-3)]">No active tasks.</p>
            )}
          </CardContent>
        </Card>

        {/* Timers */}
        <Card>
          <CardHeader className="pb-3">
            <CardTitle>Timers ({timers?.length || 0})</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            {timers?.length > 0 ? (
              timers.map((t: any) => (
                <div key={t.id} className="rounded-md border border-[var(--border)] bg-[var(--surface-2)] p-3 text-xs">
                  <div className="mb-1.5 flex items-center justify-between gap-2">
                    <span className="font-mono text-[var(--text-2)]">{(t.timer_id ?? t.id).toString().split("-")[0]}</span>
                    <StatusBadge status={t.status} />
                  </div>
                  <p className="tabular-nums text-[var(--text-3)]">
                    fires {format(parseApiDate(t.fire_at), "PPpp")}
                  </p>
                </div>
              ))
            ) : (
              <p className="text-sm text-[var(--text-3)]">No active timers.</p>
            )}
          </CardContent>
        </Card>

        {/* Side effects */}
        <Card>
          <CardHeader className="pb-3">
            <CardTitle>Side effects ({side_effects?.length || 0})</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            {side_effects?.length > 0 ? (
              side_effects.map((s: any) => (
                <div key={s.id} className="rounded-md border border-[var(--border)] bg-[var(--surface-2)] p-3 text-xs">
                  <div className="mb-1.5 flex items-center justify-between gap-2">
                    <span className="truncate font-mono text-[var(--text-2)]" title={s.idempotency_key}>
                      {s.target}
                    </span>
                    <StatusBadge status={s.status} />
                  </div>
                  {s.last_error && <p className="text-[var(--status-critical)]">{s.last_error}</p>}
                </div>
              ))
            ) : (
              <p className="text-sm text-[var(--text-3)]">No side effects recorded.</p>
            )}
          </CardContent>
        </Card>
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader className="pb-3">
            <CardTitle>Event history</CardTitle>
          </CardHeader>
          <CardContent>
            <EventTimeline events={events ?? []} />
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-3">
            <CardTitle>Raw execution record</CardTitle>
          </CardHeader>
          <CardContent>
            <JsonView data={execution} label="full JSON" />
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
