"use client";

import Link from "next/link";
import { formatDistanceToNowStrict, format } from "date-fns";
import { RefreshCw } from "lucide-react";
import { useExecutions } from "@/lib/api/hooks";
import { parseApiDate } from "@/lib/utils";
import { PageHeader } from "@/components/ui/page-header";
import { StatusBadge } from "@/components/ui/status-badge";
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

export default function AdminExecutionsPage() {
  const { data, isLoading, refetch, isFetching } = useExecutions(100);

  return (
    <div>
      <PageHeader
        title="Global executions"
        description="All executions across every tenant."
        actions={
          <Button variant="outline" size="sm" onClick={() => refetch()} disabled={isFetching}>
            <RefreshCw className={`mr-2 h-3.5 w-3.5 ${isFetching ? "animate-spin" : ""}`} />
            Refresh
          </Button>
        }
      />

      <div className="rounded-lg border border-[var(--border)] bg-[var(--surface)]">
        {isLoading ? (
          <div className="p-4">
            <TableSkeleton rows={6} />
          </div>
        ) : !data?.length ? (
          <EmptyState title="No executions found" />
        ) : (
          <Table>
            <TableHeader>
              <TableRow className="hover:bg-transparent">
                <TableHead>Execution</TableHead>
                <TableHead>Tenant</TableHead>
                <TableHead>Type</TableHead>
                <TableHead>Status</TableHead>
                <TableHead>Started</TableHead>
                <TableHead className="text-right">Seq</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {data.map((ex) => (
                <TableRow key={ex.id}>
                  <TableCell>
                    <Link
                      href={`/admin/executions/${ex.id}`}
                      className="font-mono text-xs text-[var(--accent-hover)] hover:underline"
                    >
                      {ex.id.split("-")[0]}
                    </Link>
                  </TableCell>
                  <TableCell>
                    {ex.tenant_id ? (
                      <Badge variant="outline" className="font-mono text-[10px]">{ex.tenant_id}</Badge>
                    ) : (
                      <span className="text-xs text-[var(--text-3)]">system</span>
                    )}
                  </TableCell>
                  <TableCell className="text-sm">
                    {ex.workflow_type}
                    <span className="ml-1.5 text-xs text-[var(--text-3)]">v{ex.workflow_version}</span>
                  </TableCell>
                  <TableCell>
                    <StatusBadge status={ex.status} />
                  </TableCell>
                  <TableCell
                    className="text-xs tabular-nums text-[var(--text-2)]"
                    title={format(parseApiDate(ex.created_at), "PPpp")}
                  >
                    {formatDistanceToNowStrict(parseApiDate(ex.created_at), { addSuffix: true })}
                  </TableCell>
                  <TableCell className="text-right font-mono text-xs text-[var(--text-3)]">
                    {ex.current_seq}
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
