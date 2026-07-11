"use client";

import { parseApiDate } from "@/lib/utils";

import {
  useReconciliationSummary,
  useReconciliationFindings,
  useRunReconciliation,
} from "@/lib/api/hooks";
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
import { RefreshCw, Play } from "lucide-react";

export default function ReconciliationPage() {
  const { data: summary, refetch: refetchSummary } = useReconciliationSummary();
  const {
    data: findingsData,
    refetch: refetchFindings,
    isLoading,
  } = useReconciliationFindings();
  const runMutation = useRunReconciliation();

  const handleRefresh = () => {
    refetchSummary();
    refetchFindings();
  };

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-bold tracking-tight">Reconciliation</h1>
        <div className="flex gap-2">
          <Button variant="outline" size="sm" onClick={handleRefresh}>
            <RefreshCw className="mr-2 h-4 w-4" />
            Refresh
          </Button>
          <Button
            size="sm"
            onClick={() => runMutation.mutate()}
            disabled={runMutation.isPending}
          >
            <Play
              className={`mr-2 h-4 w-4 ${runMutation.isPending ? "animate-pulse" : ""}`}
            />
            Run Now
          </Button>
        </div>
      </div>

      <div className="grid gap-6 md:grid-cols-3">
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-sm font-medium text-slate-500">
              Total Findings
            </CardTitle>
          </CardHeader>
          <CardContent>
            <div className="text-2xl font-bold">
              {summary?.findings_count || 0}
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-sm font-medium text-slate-500">
              Auto-Repaired
            </CardTitle>
          </CardHeader>
          <CardContent>
            <div className="text-2xl font-bold text-green-600">
              {summary?.auto_repairs_count || 0}
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-sm font-medium text-slate-500">
              Last Run
            </CardTitle>
          </CardHeader>
          <CardContent>
            <div className="text-sm font-medium pt-1">
              {summary?.started_at
                ? parseApiDate(summary.started_at).toLocaleString()
                : "Never"}
            </div>
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Findings</CardTitle>
        </CardHeader>
        <CardContent>
          {isLoading ? (
            <div className="py-8 text-center text-slate-500">
              Loading findings...
            </div>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Execution</TableHead>
                  <TableHead>Type</TableHead>
                  <TableHead>Severity</TableHead>
                  <TableHead>Details</TableHead>
                  <TableHead>Status</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {!findingsData?.length ? (
                  <TableRow>
                    <TableCell
                      colSpan={5}
                      className="text-center py-8 text-slate-500"
                    >
                      No reconciliation findings.
                    </TableCell>
                  </TableRow>
                ) : (
                  findingsData.map((f) => (
                    <TableRow key={f.id}>
                      <TableCell className="font-mono text-xs">
                        {f.execution_id.split("-")[0]}
                      </TableCell>
                      <TableCell>{f.finding_type}</TableCell>
                      <TableCell>
                        <Badge
                          variant={
                            f.severity === "critical"
                              ? "destructive"
                              : "secondary"
                          }
                        >
                          {f.severity}
                        </Badge>
                      </TableCell>
                      <TableCell className="text-xs text-slate-600 max-w-xs truncate">
                        {f.details}
                      </TableCell>
                      <TableCell>
                        {f.resolved ? (
                          <Badge variant="success">Resolved</Badge>
                        ) : (
                          <Badge variant="outline">Open</Badge>
                        )}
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
