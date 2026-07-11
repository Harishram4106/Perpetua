"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { PlayCircle } from "lucide-react";
import { useStartWorkflow } from "@/lib/api/hooks";
import { PageHeader } from "@/components/ui/page-header";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

export default function StartWorkflowPage() {
  const [type, setType] = useState("");
  const [version, setVersion] = useState("");
  const [payloadStr, setPayloadStr] = useState("{\n  \n}");
  const [error, setError] = useState("");
  const router = useRouter();
  const startMutation = useStartWorkflow();

  const payloadValid = (() => {
    try {
      JSON.parse(payloadStr);
      return true;
    } catch {
      return false;
    }
  })();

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
    } catch {
      setError("Payload must be valid JSON");
      return;
    }

    startMutation.mutate(
      {
        workflow_type: type.trim(),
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
    <div className="max-w-2xl">
      <PageHeader
        title="Start workflow"
        description="Create a new durable execution. You'll be taken to its live detail view."
      />

      <Card>
        <form onSubmit={handleSubmit}>
          <CardContent className="space-y-5 pt-6">
            <div className="grid gap-5 sm:grid-cols-[1fr_140px]">
              <div className="space-y-1.5">
                <label className="text-xs font-semibold uppercase tracking-wider text-[var(--text-3)]">
                  Workflow type
                </label>
                <Input
                  placeholder="e.g. order_demo"
                  value={type}
                  onChange={(e) => setType(e.target.value)}
                  className="font-mono"
                />
              </div>
              <div className="space-y-1.5">
                <label className="text-xs font-semibold uppercase tracking-wider text-[var(--text-3)]">
                  Version
                </label>
                <Input
                  placeholder="latest"
                  value={version}
                  onChange={(e) => setVersion(e.target.value)}
                  className="font-mono"
                />
              </div>
            </div>

            <div className="space-y-1.5">
              <div className="flex items-center justify-between">
                <label className="text-xs font-semibold uppercase tracking-wider text-[var(--text-3)]">
                  Input payload (JSON)
                </label>
                <span
                  className="text-xs"
                  style={{
                    color: payloadValid ? "var(--status-good)" : "var(--status-critical)",
                  }}
                >
                  {payloadValid ? "valid" : "invalid JSON"}
                </span>
              </div>
              <textarea
                value={payloadStr}
                onChange={(e) => setPayloadStr(e.target.value)}
                rows={10}
                spellCheck={false}
                className="w-full resize-y rounded-md border border-[var(--border-strong)] bg-[var(--bg)] p-3 font-mono text-xs leading-relaxed text-[var(--text-1)] placeholder:text-[var(--text-3)] focus-visible:border-[var(--accent)] focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-[var(--accent)]"
              />
            </div>

            {error && <p className="text-xs text-[var(--status-critical)]">{error}</p>}

            <Button type="submit" disabled={startMutation.isPending}>
              <PlayCircle className="mr-2 h-4 w-4" />
              {startMutation.isPending ? "Starting…" : "Start workflow"}
            </Button>
          </CardContent>
        </form>
      </Card>
    </div>
  );
}
