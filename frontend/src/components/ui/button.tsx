import * as React from "react";
import { cn } from "@/lib/utils";

export interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?:
    "default" | "destructive" | "outline" | "secondary" | "ghost" | "link";
  size?: "default" | "sm" | "lg" | "icon";
}

const Button = React.forwardRef<HTMLButtonElement, ButtonProps>(
  ({ className, variant = "default", size = "default", ...props }, ref) => {
    return (
      <button
        ref={ref}
        className={cn(
          "inline-flex items-center justify-center whitespace-nowrap rounded-md text-sm font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent)] focus-visible:ring-offset-2 focus-visible:ring-offset-[var(--bg)] disabled:pointer-events-none disabled:opacity-50",
          {
            "bg-[var(--accent)] text-white hover:bg-[var(--accent-hover)]":
              variant === "default",
            "bg-[var(--status-critical)] text-white hover:brightness-110":
              variant === "destructive",
            "border border-[var(--border-strong)] bg-transparent text-[var(--text-1)] hover:bg-[var(--surface-2)]":
              variant === "outline",
            "bg-[var(--surface-3)] text-[var(--text-1)] hover:bg-[var(--border-strong)]":
              variant === "secondary",
            "text-[var(--text-2)] hover:bg-[var(--surface-2)] hover:text-[var(--text-1)]":
              variant === "ghost",
            "text-[var(--accent)] underline-offset-4 hover:underline":
              variant === "link",
            "h-9 px-4 py-2": size === "default",
            "h-8 rounded-md px-3 text-xs": size === "sm",
            "h-10 rounded-md px-8": size === "lg",
            "h-9 w-9": size === "icon",
          },
          className,
        )}
        {...props}
      />
    );
  },
);
Button.displayName = "Button";

export { Button };
