"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { useStartWorkflow } from "@/lib/api/hooks";
import {
  Card,
  CardContent,
  CardHeader,
  CardTitle,
  CardFooter,
  CardDescription,
} from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

export default function StartWorkflowPage() {
  const [type, setType] = useState("");
  const [version, setVersion] = useState("");
  const [payloadStr, setPayloadStr] = useState("{\n  \n}");
  const [error, setError] = useState("");
  const router = useRouter();
  const startMutation = useStartWorkflow();

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    setError("");

    if (!type.trim()) {
      setError("Workflow type is required");
      return;
    }

    let parsedPayload = {};
    try {
      parsedPayload = JSON.parse(payloadStr);
    } catch (e) {
      setError("Payload must be valid JSON");
      return;
    }

    startMutation.mutate(
      {
        workflow_type: type,
        workflow_version: version.trim() || undefined,
        input: parsedPayload,
      },
      {
        onSuccess: (data) => {
          router.push(`/app/executions/${data.id}`);
        },
        onError: (err: any) => {
          setError(err.message || "Failed to start workflow");
        },
      },
    );
  };

  return (
    <div className="max-w-2xl mx-auto space-y-6">
      <h1 className="text-2xl font-bold tracking-tight">Start Workflow</h1>

      <Card>
        <form onSubmit={handleSubmit}>
          <CardHeader>
            <CardTitle>Configuration</CardTitle>
            <CardDescription>Start a new workflow execution.</CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="space-y-2">
              <label className="text-sm font-medium">Workflow Type</label>
              <Input
                placeholder="e.g. MyWorkflow"
                value={type}
                onChange={(e) => setType(e.target.value)}
              />
            </div>

            <div className="space-y-2">
              <label className="text-sm font-medium">Version (Optional)</label>
              <Input
                placeholder="e.g. 1"
                value={version}
                onChange={(e) => setVersion(e.target.value)}
              />
              <p className="text-xs text-slate-500">
                Leaves blank to use the latest version.
              </p>
            </div>

            <div className="space-y-2">
              <label className="text-sm font-medium">
                Input Payload (JSON)
              </label>
              <textarea
                className="flex min-h-[200px] w-full rounded-md border border-slate-300 bg-transparent px-3 py-2 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                value={payloadStr}
                onChange={(e) => setPayloadStr(e.target.value)}
              />
            </div>

            {error && <p className="text-sm text-red-500">{error}</p>}
          </CardContent>
          <CardFooter>
            <Button type="submit" disabled={startMutation.isPending}>
              {startMutation.isPending ? "Starting..." : "Start Workflow"}
            </Button>
          </CardFooter>
        </form>
      </Card>
    </div>
  );
}
