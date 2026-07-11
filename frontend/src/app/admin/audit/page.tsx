"use client";

import { parseApiDate } from "@/lib/utils";

import { useAuditEvents } from "@/lib/api/hooks";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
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

export default function AuditPage() {
  const { data, isLoading, refetch, isFetching } = useAuditEvents();

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-bold tracking-tight">Audit Log</h1>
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

      <Card>
        <CardHeader>
          <CardTitle>System Events</CardTitle>
        </CardHeader>
        <CardContent>
          {isLoading ? (
            <div className="py-8 text-center text-slate-500">
              Loading audit events...
            </div>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Timestamp</TableHead>
                  <TableHead>Action</TableHead>
                  <TableHead>Operator</TableHead>
                  <TableHead>Execution ID</TableHead>
                  <TableHead>Details</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {!data?.length ? (
                  <TableRow>
                    <TableCell
                      colSpan={5}
                      className="text-center py-8 text-slate-500"
                    >
                      No audit events found.
                    </TableCell>
                  </TableRow>
                ) : (
                  data.map((e) => (
                    <TableRow key={e.id}>
                      <TableCell className="text-xs text-slate-500">
                        {parseApiDate(e.created_at).toLocaleString()}
                      </TableCell>
                      <TableCell className="font-medium">
                        {e.action_type}
                      </TableCell>
                      <TableCell>{e.operator}</TableCell>
                      <TableCell className="font-mono text-xs text-slate-500">
                        {e.execution_id ? e.execution_id.split("-")[0] : "-"}
                      </TableCell>
                      <TableCell>
                        <details className="cursor-pointer group">
                          <summary className="text-xs text-slate-500 hover:text-slate-900">
                            View details
                          </summary>
                          <pre className="mt-2 text-[10px] bg-slate-100 p-2 rounded max-w-sm overflow-x-auto">
                            {JSON.stringify(e.details, null, 2)}
                          </pre>
                        </details>
                      </TableCell>
                    </TableRow>
                  ))
                )}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
