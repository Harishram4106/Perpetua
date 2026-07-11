import * as React from "react";
import { cn } from "@/lib/utils";

/** Hero-number stat tile: recessive label on top, dominant value below. */
export function StatCard({
  label,
  value,
  hint,
  tone,
  className,
}: {
  label: string;
  value: React.ReactNode;
  hint?: string;
  tone?: "good" | "warning" | "critical" | "neutral";
  className?: string;
}) {
  const toneColor =
    tone === "good"
      ? "var(--status-good)"
      : tone === "warning"
        ? "var(--status-warning)"
        : tone === "critical"
          ? "var(--status-critical)"
          : undefined;
  return (
    <div
      className={cn(
        "rounded-lg border border-[var(--border)] bg-[var(--surface)] p-5",
        className,
      )}
    >
      <div className="text-xs font-semibold uppercase tracking-wider text-[var(--text-3)]">
        {label}
      </div>
      <div
        className="mt-2 text-3xl font-semibold tabular-nums tracking-tight"
        style={toneColor ? { color: toneColor } : undefined}
      >
        {value}
      </div>
      {hint && <div className="mt-1 text-xs text-[var(--text-3)]">{hint}</div>}
    </div>
  );
}
