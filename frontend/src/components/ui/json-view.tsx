"use client";

import * as React from "react";
import { cn } from "@/lib/utils";
import { ChevronRight } from "lucide-react";

/** Collapsible monospace JSON block. */
export function JsonView({
  data,
  label = "JSON",
  defaultOpen = false,
  className,
}: {
  data: unknown;
  label?: string;
  defaultOpen?: boolean;
  className?: string;
}) {
  const text = JSON.stringify(data, null, 2);
  const isEmpty = text === "{}" || text === "null" || text === "[]";
  if (isEmpty) {
    return <span className="text-xs text-[var(--text-3)]">—</span>;
  }
  return (
    <details className={cn("group", className)} open={defaultOpen}>
      <summary className="flex cursor-pointer select-none items-center gap-1 text-xs text-[var(--text-2)] hover:text-[var(--text-1)]">
        <ChevronRight className="h-3 w-3 transition-transform group-open:rotate-90" />
        {label}
      </summary>
      <pre className="mt-2 max-h-72 overflow-auto rounded-md border border-[var(--border)] bg-[var(--bg)] p-3 font-mono text-xs leading-relaxed text-[var(--text-2)]">
        {text}
      </pre>
    </details>
  );
}

/** Always-open JSON block for primary payloads. */
export function JsonBlock({ data, className }: { data: unknown; className?: string }) {
  return (
    <pre
      className={cn(
        "overflow-auto rounded-md border border-[var(--border)] bg-[var(--bg)] p-4 font-mono text-xs leading-relaxed text-[var(--text-2)]",
        className,
      )}
    >
      {JSON.stringify(data, null, 2)}
    </pre>
  );
}
