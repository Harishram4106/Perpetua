"use client";

import Link from "next/link";
import {
  useWorkers,
  useSchedulerSummary,
  useReconciliationSummary,
  useAuditEvents,
  useExecutions,
} from "@/lib/api/hooks";
import { parseApiDate } from "@/lib/utils";
import { PageHeader } from "@/components/ui/page-header";
import { StatCard } from "@/components/ui/stat-card";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";

/** Status → reserved status color; the label is always rendered beside the bar. */
const STATUS_ORDER: [string, string][] = [
  ["RUNNING", "var(--status-running)"],
  ["COMPLETED", "var(--status-good)"],
  ["FAILED", "var(--status-critical)"],
  ["TIMED_OUT", "var(--status-serious)"],
  ["CANCELLED", "var(--status-neutral)"],
];

export default function AdminDashboard() {
  const { data: workersData } = useWorkers();
  const { data: schedulerData } = useSchedulerSummary();
  const { data: reconData } = useReconciliationSummary();
  const { data: auditData } = useAuditEvents();
  const { data: executions } = useExecutions(200);

  // /admin/workers returns a bare array; liveness is HEALTHY | STALE | DEAD.
  const workers = workersData || [];
  const activeWorkers = workers.filter((w: any) => w.liveness === "HEALTHY").length;
  const totalWorkers = workers.length;
  const unresolved = (reconData?.findings_count ?? 0) - (reconData?.auto_repairs_count ?? 0);
  const backlog = schedulerData?.task_backlog;
  const health = schedulerData?.execution_health;

  const statusCounts = STATUS_ORDER.map(([status, color]) => ({
    status,
    color,
    count: (executions ?? []).filter((e) => e.status === status).length,
  }));
  const maxCount = Math.max(1, ...statusCounts.map((s) => s.count));

  return (
    <div>
      <PageHeader title="System overview" description="Live control-plane state, refreshed every 5 seconds." />

      <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-4">
        <StatCard
          label="Workers online"
          value={`${activeWorkers} / ${totalWorkers}`}
          tone={totalWorkers > 0 && activeWorkers === 0 ? "critical" : activeWorkers < totalWorkers ? "warning" : "good"}
          hint="healthy / registered"
        />
        <StatCard
          label="Enqueued tasks"
          value={backlog ? backlog.pending_workflow_tasks + backlog.fresh_activity_tasks : 0}
          hint="waiting for a worker"
        />
        <StatCard
          label="Active leases"
          value={backlog?.currently_leased_activity_tasks ?? 0}
          hint="activity tasks currently claimed"
        />
        <StatCard
          label="Unresolved findings"
          value={unresolved}
          tone={unresolved > 0 ? "warning" : "good"}
          hint="from the last reconciliation run"
        />
      </div>

      <div className="mt-6 grid gap-4 lg:grid-cols-2">
        {/* Executions by status — bar list, status palette, direct labels */}
        <Card>
          <CardHeader className="pb-3">
            <CardTitle>Executions by status</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            {statusCounts.map(({ status, color, count }) => (
              <div key={status} className="flex items-center gap-3">
                <div className="w-28 shrink-0 text-xs font-medium text-[var(--text-2)]">{status}</div>
                <div className="h-4 flex-1 overflow-hidden rounded-sm bg-[var(--surface-2)]">
                  <div
                    className="h-full rounded-sm transition-all"
                    style={{
                      width: `${(count / maxCount) * 100}%`,
                      backgroundColor: color,
                      minWidth: count > 0 ? "4px" : "0",
                    }}
                  />
                </div>
                <div className="w-10 shrink-0 text-right font-mono text-xs tabular-nums text-[var(--text-2)]">
                  {count}
                </div>
              </div>
            ))}
            <p className="pt-1 text-[10px] text-[var(--text-3)]">
              Latest {executions?.length ?? 0} executions across all tenants.
            </p>
          </CardContent>
        </Card>

        {/* Recent audit events */}
        <Card>
          <CardHeader className="pb-3">
            <CardTitle>Recent audit events</CardTitle>
          </CardHeader>
          <CardContent>
            <div className="space-y-3">
              {auditData?.slice(0, 6).map((event: any) => (
                <div
                  key={event.id}
                  className="flex items-center justify-between border-b border-[var(--border)] pb-3 last:border-0 last:pb-0"
                >
                  <div className="min-w-0">
                    <p className="truncate text-sm font-medium">{event.action_type}</p>
                    <p className="truncate text-xs text-[var(--text-3)]">
                      {event.operator} · {parseApiDate(event.created_at).toLocaleString()}
                    </p>
                  </div>
                  {event.execution_id && (
                    <Badge variant="outline" className="ml-3 shrink-0 font-mono text-[10px]">
                      {event.execution_id.split("-")[0]}
                    </Badge>
                  )}
                </div>
              ))}
              {!auditData?.length && (
                <p className="py-4 text-center text-sm text-[var(--text-3)]">No recent audit events.</p>
              )}
            </div>
            <Link href="/admin/audit" className="mt-3 inline-block text-xs text-[var(--accent)] hover:underline">
              View full audit log
            </Link>
          </CardContent>
        </Card>
      </div>

      {/* Scheduler stats */}
      <Card className="mt-6">
        <CardHeader className="pb-3">
          <CardTitle>Scheduler</CardTitle>
        </CardHeader>
        <CardContent className="grid gap-x-8 gap-y-4 text-sm sm:grid-cols-2 lg:grid-cols-4">
          <SchedulerStat label="Running executions" value={health?.running ?? 0} />
          <SchedulerStat label="Terminal executions" value={health?.terminal ?? 0} />
          <SchedulerStat label="Retry-eligible tasks" value={backlog?.retry_eligible_activity_tasks ?? 0} />
          <SchedulerStat label="Retry-delayed tasks" value={backlog?.retry_delayed_activity_tasks ?? 0} />
          <SchedulerStat label="Expired leases (no side effect)" value={backlog?.expired_lease_no_side_effect ?? 0} />
          <SchedulerStat label="Reclaimable phase-2" value={backlog?.resumable_phase2_reclaimable ?? 0} />
          <SchedulerStat
            label="Soonest lease expiry"
            value={
              schedulerData?.soonest_lease_expiry_utc
                ? parseApiDate(schedulerData.soonest_lease_expiry_utc).toLocaleTimeString()
                : "—"
            }
          />
        </CardContent>
      </Card>
    </div>
  );
}

function SchedulerStat({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div>
      <div className="text-xs uppercase tracking-wider text-[var(--text-3)]">{label}</div>
      <div className="mt-1 font-mono tabular-nums">{value}</div>
    </div>
  );
}
