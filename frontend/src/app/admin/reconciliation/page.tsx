"use client";

import { Play, RefreshCw, Wrench } from "lucide-react";
import {
  useReconciliationSummary,
  useReconciliationFindings,
  useRunReconciliation,
} from "@/lib/api/hooks";
import { parseApiDate } from "@/lib/utils";
import { PageHeader } from "@/components/ui/page-header";
import { StatCard } from "@/components/ui/stat-card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { TableSkeleton } from "@/components/ui/skeleton";
import { EmptyState } from "@/components/ui/empty-state";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";

export default function ReconciliationPage() {
  const { data: summary, refetch: refetchSummary } = useReconciliationSummary();
  const { data: findingsData, refetch: refetchFindings, isLoading } = useReconciliationFindings();
  const runMutation = useRunReconciliation();

  const handleRefresh = () => {
    refetchSummary();
    refetchFindings();
  };

  return (
    <div>
      <PageHeader
        title="Reconciliation"
        description="Detects and repairs drift between the event log and derived state."
        actions={
          <>
            <Button variant="outline" size="sm" onClick={handleRefresh}>
              <RefreshCw className="mr-2 h-3.5 w-3.5" />
              Refresh
            </Button>
            <Button size="sm" onClick={() => runMutation.mutate()} disabled={runMutation.isPending}>
              <Play className={`mr-2 h-3.5 w-3.5 ${runMutation.isPending ? "animate-pulse" : ""}`} />
              {runMutation.isPending ? "Running…" : "Run now"}
            </Button>
          </>
        }
      />

      <div className="grid gap-4 md:grid-cols-3">
        <StatCard
          label="Total findings"
          value={summary?.findings_count ?? 0}
          tone={(summary?.findings_count ?? 0) > 0 ? "warning" : "good"}
          hint="in the last run"
        />
        <StatCard label="Auto-repaired" value={summary?.auto_repairs_count ?? 0} hint="fixed without an operator" />
        <StatCard
          label="Last run"
          value={
            summary?.started_at ? (
              <span className="text-xl">{parseApiDate(summary.started_at).toLocaleString()}</span>
            ) : (
              "—"
            )
          }
        />
      </div>

      <div className="mt-6 rounded-lg border border-[var(--border)] bg-[var(--surface)]">
        {isLoading ? (
          <div className="p-4">
            <TableSkeleton rows={4} />
          </div>
        ) : !findingsData?.length ? (
          <EmptyState
            title="No reconciliation findings"
            hint="The event log and derived state agree."
            icon={<Wrench className="h-5 w-5" />}
          />
        ) : (
          <Table>
            <TableHeader>
              <TableRow className="hover:bg-transparent">
                <TableHead>Execution</TableHead>
                <TableHead>Type</TableHead>
                <TableHead>Severity</TableHead>
                <TableHead>Details</TableHead>
                <TableHead>Status</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {findingsData.map((f: any) => (
                <TableRow key={f.id}>
                  <TableCell className="font-mono text-xs text-[var(--text-2)]">
                    {f.execution_id?.split("-")[0] ?? "—"}
                  </TableCell>
                  <TableCell className="text-sm">{f.finding_type}</TableCell>
                  <TableCell>
                    <Badge variant={f.severity === "critical" ? "destructive" : "secondary"}>
                      {f.severity}
                    </Badge>
                  </TableCell>
                  <TableCell className="max-w-md truncate text-xs text-[var(--text-2)]" title={f.details}>
                    {f.details}
                  </TableCell>
                  <TableCell>
                    {f.resolved ? (
                      <Badge variant="success">resolved</Badge>
                    ) : (
                      <Badge variant="outline">open</Badge>
                    )}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </div>
    </div>
  );
}
