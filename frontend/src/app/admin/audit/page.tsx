"use client";

import { format } from "date-fns";
import { RefreshCw, ScrollText } from "lucide-react";
import { useAuditEvents } from "@/lib/api/hooks";
import { parseApiDate } from "@/lib/utils";
import { PageHeader } from "@/components/ui/page-header";
import { Button } from "@/components/ui/button";
import { JsonView } from "@/components/ui/json-view";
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

export default function AuditPage() {
  const { data, isLoading, refetch, isFetching } = useAuditEvents();

  return (
    <div>
      <PageHeader
        title="Audit log"
        description="Every privileged operator action, immutably recorded."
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
          <EmptyState
            title="No audit events"
            hint="Admin actions will be recorded here."
            icon={<ScrollText className="h-5 w-5" />}
          />
        ) : (
          <Table>
            <TableHeader>
              <TableRow className="hover:bg-transparent">
                <TableHead>Timestamp</TableHead>
                <TableHead>Action</TableHead>
                <TableHead>Operator</TableHead>
                <TableHead>Execution</TableHead>
                <TableHead>Details</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {data.map((e) => (
                <TableRow key={e.id}>
                  <TableCell className="whitespace-nowrap text-xs tabular-nums text-[var(--text-2)]">
                    {format(parseApiDate(e.created_at), "MMM d, HH:mm:ss")}
                  </TableCell>
                  <TableCell className="text-sm font-medium">{e.action_type}</TableCell>
                  <TableCell className="font-mono text-xs text-[var(--text-2)]">
                    {e.operator?.split("-")[0] ?? "—"}
                  </TableCell>
                  <TableCell className="font-mono text-xs text-[var(--text-3)]">
                    {e.execution_id ? e.execution_id.split("-")[0] : "—"}
                  </TableCell>
                  <TableCell>
                    <JsonView data={e.details} label="details" />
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
