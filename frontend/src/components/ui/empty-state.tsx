import * as React from "react";
import { Inbox } from "lucide-react";

export function EmptyState({
  title,
  hint,
  icon,
}: {
  title: string;
  hint?: string;
  icon?: React.ReactNode;
}) {
  return (
    <div className="flex flex-col items-center justify-center gap-2 py-12 text-center">
      <div className="rounded-full border border-[var(--border)] bg-[var(--surface-2)] p-3 text-[var(--text-3)]">
        {icon ?? <Inbox className="h-5 w-5" />}
      </div>
      <div className="text-sm font-medium text-[var(--text-2)]">{title}</div>
      {hint && <div className="max-w-sm text-xs text-[var(--text-3)]">{hint}</div>}
    </div>
  );
}
