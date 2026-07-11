"use client";

import {
  useWorkers,
  useSchedulerSummary,
  useReconciliationSummary,
  useAuditEvents,
} from "@/lib/api/hooks";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";

export default function AdminDashboard() {
  const { data: workersData } = useWorkers();
  const { data: schedulerData } = useSchedulerSummary();
  const { data: reconData } = useReconciliationSummary();
  const { data: auditData } = useAuditEvents();

  const activeWorkers =
    workersData?.workers.filter((w) => w.status === "online").length || 0;
  const totalWorkers = workersData?.workers.length || 0;

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-bold tracking-tight">System Overview</h1>

      <div className="grid gap-6 md:grid-cols-2 lg:grid-cols-4">
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-sm font-medium text-slate-500">
              Workers Online
            </CardTitle>
          </CardHeader>
          <CardContent>
            <div className="text-2xl font-bold">
              {activeWorkers} / {totalWorkers}
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-sm font-medium text-slate-500">
              Enqueued Tasks
            </CardTitle>
          </CardHeader>
          <CardContent>
            <div className="text-2xl font-bold">
              {schedulerData?.enqueued_tasks || 0}
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-sm font-medium text-slate-500">
              Active Leases
            </CardTitle>
          </CardHeader>
          <CardContent>
            <div className="text-2xl font-bold">
              {schedulerData?.active_leases || 0}
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-sm font-medium text-slate-500">
              Unresolved Findings
            </CardTitle>
          </CardHeader>
          <CardContent>
            <div className="text-2xl font-bold">
              {reconData?.unresolved_findings || 0}
            </div>
          </CardContent>
        </Card>
      </div>

      <div className="grid gap-6 md:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Recent Audit Events</CardTitle>
          </CardHeader>
          <CardContent>
            <div className="space-y-4">
              {auditData?.events?.slice(0, 5).map((event) => (
                <div
                  key={event.id}
                  className="flex items-center justify-between border-b pb-2 last:border-0 last:pb-0"
                >
                  <div>
                    <p className="font-medium text-sm">{event.action_type}</p>
                    <p className="text-xs text-slate-500">
                      By {event.operator_sub} •{" "}
                      {new Date(event.timestamp + "Z").toLocaleString()}
                    </p>
                  </div>
                  {event.execution_id && (
                    <Badge variant="outline" className="text-[10px]">
                      {event.execution_id.split("-")[0]}
                    </Badge>
                  )}
                </div>
              ))}
              {!auditData?.events?.length && (
                <p className="text-sm text-slate-500">
                  No recent audit events.
                </p>
              )}
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Scheduler Stats</CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="flex justify-between items-center text-sm border-b pb-2">
              <span className="text-slate-500">Oldest Task Age (s)</span>
              <span className="font-mono">
                {schedulerData?.oldest_queued_task_age_seconds?.toFixed(2) ||
                  "0.00"}
              </span>
            </div>
            <div className="flex justify-between items-center text-sm border-b pb-2">
              <span className="text-slate-500">Expired Leases</span>
              <span className="font-mono">
                {schedulerData?.expired_leases || 0}
              </span>
            </div>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
