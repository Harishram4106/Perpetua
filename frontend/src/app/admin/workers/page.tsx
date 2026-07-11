"use client";

import { formatDistanceToNowStrict, format } from "date-fns";
import { RefreshCw, Cpu } from "lucide-react";
import { useWorkers } from "@/lib/api/hooks";
import { parseApiDate } from "@/lib/utils";
import { PageHeader } from "@/components/ui/page-header";
import { StatusBadge } from "@/components/ui/status-badge";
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

export default function WorkersPage() {
  const { data, isLoading, refetch, isFetching } = useWorkers();

  return (
    <div>
      <PageHeader
        title="Workers"
        description="Registered activity workers and their heartbeat liveness."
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
            <TableSkeleton rows={4} />
          </div>
        ) : !data?.length ? (
          <EmptyState
            title="No workers registered"
            hint="Start a worker process to see it here."
            icon={<Cpu className="h-5 w-5" />}
          />
        ) : (
          <Table>
            <TableHeader>
              <TableRow className="hover:bg-transparent">
                <TableHead>Worker</TableHead>
                <TableHead>Liveness</TableHead>
                <TableHead className="text-right">Capacity slots</TableHead>
                <TableHead>Last heartbeat</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {data.map((w) => (
                <TableRow key={w.worker_id}>
                  <TableCell className="font-mono text-xs">{w.worker_id}</TableCell>
                  <TableCell>
                    <StatusBadge status={w.liveness} />
                  </TableCell>
                  <TableCell className="text-right font-mono text-xs">{w.max_leased_slots}</TableCell>
                  <TableCell
                    className="text-xs tabular-nums text-[var(--text-2)]"
                    title={format(parseApiDate(w.last_heartbeat_at), "PPpp")}
                  >
                    {formatDistanceToNowStrict(parseApiDate(w.last_heartbeat_at), { addSuffix: true })}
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
