"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import { formatDistanceToNowStrict, format } from "date-fns";
import { RefreshCw, Search } from "lucide-react";
import { useExecutions } from "@/lib/api/hooks";
import { parseApiDate } from "@/lib/utils";
import { PageHeader } from "@/components/ui/page-header";
import { StatusBadge } from "@/components/ui/status-badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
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

const STATUS_FILTERS = ["ALL", "RUNNING", "COMPLETED", "FAILED", "CANCELLED", "TIMED_OUT"];

export default function ExecutionsPage() {
  const { data, isLoading, error, refetch, isFetching } = useExecutions(100);
  const [statusFilter, setStatusFilter] = useState("ALL");
  const [search, setSearch] = useState("");

  const filtered = useMemo(() => {
    let rows = data ?? [];
    if (statusFilter !== "ALL") rows = rows.filter((e) => e.status === statusFilter);
    if (search.trim()) {
      const q = search.trim().toLowerCase();
      rows = rows.filter(
        (e) => e.id.toLowerCase().includes(q) || e.workflow_type.toLowerCase().includes(q),
      );
    }
    return rows;
  }, [data, statusFilter, search]);

  return (
    <div>
      <PageHeader
        title="Executions"
        description="Workflow executions in your organization, newest first."
        actions={
          <Button variant="outline" size="sm" onClick={() => refetch()} disabled={isFetching}>
            <RefreshCw className={`mr-2 h-3.5 w-3.5 ${isFetching ? "animate-spin" : ""}`} />
            Refresh
          </Button>
        }
      />

      {/* Filter row */}
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <div className="flex items-center gap-1 rounded-md border border-[var(--border)] bg-[var(--surface)] p-1">
          {STATUS_FILTERS.map((s) => (
            <button
              key={s}
              onClick={() => setStatusFilter(s)}
              className={`rounded px-2.5 py-1 text-xs font-medium transition-colors ${
                statusFilter === s
                  ? "bg-[var(--surface-3)] text-[var(--text-1)]"
                  : "text-[var(--text-3)] hover:text-[var(--text-1)]"
              }`}
            >
              {s === "ALL" ? "All" : s}
            </button>
          ))}
        </div>
        <div className="relative w-64">
          <Search className="absolute left-2.5 top-2.5 h-4 w-4 text-[var(--text-3)]" />
          <Input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Filter by id or type…"
            className="pl-8"
          />
        </div>
      </div>

      <div className="rounded-lg border border-[var(--border)] bg-[var(--surface)]">
        {isLoading ? (
          <div className="p-4">
            <TableSkeleton rows={6} />
          </div>
        ) : error ? (
          <EmptyState title="Failed to load executions" hint={String(error)} />
        ) : !filtered.length ? (
          <EmptyState
            title="No executions found"
            hint={
              data?.length
                ? "No executions match the current filters."
                : "Start a workflow to see it appear here."
            }
          />
        ) : (
          <Table>
            <TableHeader>
              <TableRow className="hover:bg-transparent">
                <TableHead>Execution</TableHead>
                <TableHead>Type</TableHead>
                <TableHead>Status</TableHead>
                <TableHead>Started</TableHead>
                <TableHead className="text-right">Seq</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {filtered.map((ex) => (
                <TableRow key={ex.id}>
                  <TableCell>
                    <Link
                      href={`/app/executions/${ex.id}`}
                      className="font-mono text-xs text-[var(--accent-hover)] hover:underline"
                    >
                      {ex.id}
                    </Link>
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
