import * as React from "react";
import { cn } from "@/lib/utils";

/**
 * Execution/task status → color + label. Color never carries meaning alone:
 * the status text is always rendered next to the dot.
 */
const STATUS_STYLES: Record<string, { color: string; pulse?: boolean }> = {
  RUNNING: { color: "var(--status-running)", pulse: true },
  PENDING: { color: "var(--status-warning)" },
  CREATED: { color: "var(--status-warning)" },
  LEASED: { color: "var(--status-warning)", pulse: true },
  COMPLETED: { color: "var(--status-good)" },
  DONE: { color: "var(--status-good)" },
  HEALTHY: { color: "var(--status-good)" },
  FAILED: { color: "var(--status-critical)" },
  DEAD: { color: "var(--status-critical)" },
  TIMED_OUT: { color: "var(--status-serious)" },
  STALE: { color: "var(--status-serious)" },
  CANCEL_REQUESTED: { color: "var(--status-serious)", pulse: true },
  CANCELLED: { color: "var(--status-neutral)" },
  CANCELED: { color: "var(--status-neutral)" },
  TERMINATED: { color: "var(--status-neutral)" },
};

export function StatusBadge({
  status,
  className,
}: {
  status: string | null | undefined;
  className?: string;
}) {
  const s = (status || "UNKNOWN").toUpperCase();
  const style = STATUS_STYLES[s] ?? { color: "var(--status-neutral)" };
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 rounded-full border border-[var(--border-strong)] bg-[var(--surface-2)] px-2.5 py-0.5 text-xs font-medium text-[var(--text-1)]",
        className,
      )}
    >
      <span
        aria-hidden
        className={cn("h-1.5 w-1.5 shrink-0 rounded-full", style.pulse && "status-dot-pulse")}
        style={{ backgroundColor: style.color }}
      />
      {s}
    </span>
  );
}
