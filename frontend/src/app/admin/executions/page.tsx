"use client";

import { parseApiDate } from "@/lib/utils";

import Link from "next/link";
import { format } from "date-fns";
import { useState } from "react";
import { useExecutions } from "@/lib/api/hooks";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { RefreshCw } from "lucide-react";

export default function AdminExecutionsPage() {
  const [limit, setLimit] = useState(100);
  const { data, isLoading, error, refetch, isFetching } = useExecutions(limit);

  if (isLoading) return <div className="p-8">Loading executions...</div>;
  if (error)
    return <div className="p-8 text-red-500">Error loading executions.</div>;

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-bold tracking-tight">Global Executions</h1>
        <Button
          variant="outline"
          size="sm"
          onClick={() => refetch()}
          disabled={isFetching}
        >
          <RefreshCw
            className={`mr-2 h-4 w-4 ${isFetching ? "animate-spin" : ""}`}
          />
          Refresh
        </Button>
      </div>

      <div className="rounded-md border bg-white">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Execution ID</TableHead>
              <TableHead>Tenant</TableHead>
              <TableHead>Type</TableHead>
              <TableHead>Status</TableHead>
              <TableHead>Created At</TableHead>
              <TableHead>Current Seq</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {!data?.length ? (
              <TableRow>
                <TableCell
                  colSpan={5}
                  className="text-center py-8 text-slate-500"
                >
                  No executions found.
                </TableCell>
              </TableRow>
            ) : (
              data.map((ex) => (
                <TableRow key={ex.id}>
                  <TableCell className="font-medium">
                    <Link
                      href={`/admin/executions/${ex.id}`}
                      className="text-blue-600 hover:underline"
                    >
                      {ex.id.split("-")[0]}
                    </Link>
                  </TableCell>
                  <TableCell>
                    {ex.tenant_id ? (
                      <Badge variant="outline">{ex.tenant_id}</Badge>
                    ) : (
                      <span className="text-slate-400">None</span>
                    )}
                  </TableCell>
                  <TableCell>
                    {ex.workflow_type}{" "}
                    <span className="text-slate-400 text-xs">
                      v{ex.workflow_version}
                    </span>
                  </TableCell>
                  <TableCell>
                    <Badge
                      variant={
                        ex.status === "COMPLETED"
                          ? "success"
                          : ex.status === "FAILED" ||
                              ex.status === "TIMED_OUT" ||
                              ex.status === "TERMINATED" ||
                              ex.status === "CANCELED"
                            ? "destructive"
                            : ex.status === "RUNNING"
                              ? "default"
                              : "secondary"
                      }
                    >
                      {ex.status}
                    </Badge>
                  </TableCell>
                  <TableCell className="text-slate-500">
                    {format(parseApiDate(ex.created_at), "PPpp")}
                  </TableCell>
                  <TableCell className="text-slate-500">
                    {ex.current_seq}
                  </TableCell>
                </TableRow>
              ))
            )}
          </TableBody>
        </Table>
      </div>
    </div>
  );
}
