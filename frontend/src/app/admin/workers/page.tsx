"use client";

import { parseApiDate } from "@/lib/utils";

import { useWorkers } from "@/lib/api/hooks";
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

export default function WorkersPage() {
  const { data, isLoading, refetch, isFetching } = useWorkers();

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-bold tracking-tight">Workers</h1>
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
          <CardTitle>Active Workers</CardTitle>
        </CardHeader>
        <CardContent>
          {isLoading ? (
            <div className="py-8 text-center text-slate-500">
              Loading workers...
            </div>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Worker ID</TableHead>
                  <TableHead>Status</TableHead>
                  <TableHead>Capacity Slots</TableHead>
                  <TableHead>Last Heartbeat</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {!data?.length ? (
                  <TableRow>
                    <TableCell
                      colSpan={4}
                      className="text-center py-8 text-slate-500"
                    >
                      No workers found.
                    </TableCell>
                  </TableRow>
                ) : (
                  data.map((w) => (
                    <TableRow key={w.worker_id}>
                      <TableCell className="font-mono text-xs">
                        {w.worker_id}
                      </TableCell>
                      <TableCell>
                        <Badge
                          variant={
                            w.liveness === "HEALTHY" ? "success" : "destructive"
                          }
                        >
                          {w.liveness}
                        </Badge>
                      </TableCell>
                      <TableCell>{w.max_leased_slots}</TableCell>
                      <TableCell className="text-xs text-slate-500">
                        {parseApiDate(w.last_heartbeat_at).toLocaleString()}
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
