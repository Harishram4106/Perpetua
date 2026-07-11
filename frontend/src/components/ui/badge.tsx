import * as React from "react";
import { cn } from "@/lib/utils";

export interface BadgeProps extends React.HTMLAttributes<HTMLDivElement> {
  variant?: "default" | "secondary" | "destructive" | "outline" | "success";
}

function Badge({ className, variant = "default", ...props }: BadgeProps) {
  return (
    <div
      className={cn(
        "inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-medium",
        {
          "border-transparent bg-[var(--accent-muted)] text-[var(--accent-hover)]":
            variant === "default",
          "border-transparent bg-[var(--surface-3)] text-[var(--text-2)]":
            variant === "secondary",
          "border-transparent bg-[rgba(208,59,59,0.15)] text-[#ef8a8a]":
            variant === "destructive",
          "border-[var(--border-strong)] text-[var(--text-2)]":
            variant === "outline",
          "border-transparent bg-[rgba(12,163,12,0.15)] text-[#4fc44f]":
            variant === "success",
        },
        className,
      )}
      {...props}
    />
  );
}

export { Badge };
