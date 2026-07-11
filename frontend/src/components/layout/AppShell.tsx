"use client";

import * as React from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  Activity,
  ArrowLeftRight,
  Cpu,
  Infinity as InfinityIcon,
  LayoutDashboard,
  ListTree,
  LogOut,
  PlayCircle,
  ScrollText,
  Wrench,
} from "lucide-react";
import { useAuth } from "@/lib/auth/auth-context";
import { cn } from "@/lib/utils";

interface NavItem {
  title: string;
  href: string;
}

const NAV_ICONS: Record<string, React.ReactNode> = {
  "/app/executions": <ListTree className="h-4 w-4" />,
  "/app/start": <PlayCircle className="h-4 w-4" />,
  "/admin/dashboard": <LayoutDashboard className="h-4 w-4" />,
  "/admin/executions": <ListTree className="h-4 w-4" />,
  "/admin/reconciliation": <Wrench className="h-4 w-4" />,
  "/admin/workers": <Cpu className="h-4 w-4" />,
  "/admin/audit": <ScrollText className="h-4 w-4" />,
};

export function AppShell({
  children,
  navItems,
}: {
  children: React.ReactNode;
  navItems: NavItem[];
}) {
  const { logout, payload, isAdmin } = useAuth();
  const pathname = usePathname() ?? "";
  const inAdmin = pathname.startsWith("/admin");

  return (
    <div className="flex min-h-screen bg-[var(--bg)]">
      {/* ── Sidebar ────────────────────────────────────────────────── */}
      <aside className="fixed inset-y-0 left-0 z-20 flex w-56 flex-col border-r border-[var(--border)] bg-[var(--surface)]">
        <div className="flex h-14 items-center gap-2.5 border-b border-[var(--border)] px-4">
          <span className="flex h-7 w-7 items-center justify-center rounded-md bg-[var(--accent-muted)] text-[var(--accent)]">
            <InfinityIcon className="h-4 w-4" />
          </span>
          <div className="leading-tight">
            <div className="text-sm font-semibold tracking-tight">Perpetua</div>
            <div className="text-[10px] font-medium uppercase tracking-wider text-[var(--text-3)]">
              {inAdmin ? "Admin" : "Console"}
            </div>
          </div>
        </div>

        <nav className="flex-1 space-y-0.5 overflow-y-auto p-2">
          {navItems.map((item) => {
            const active =
              pathname === item.href || pathname.startsWith(item.href + "/");
            return (
              <Link
                key={item.href}
                href={item.href}
                className={cn(
                  "flex items-center gap-2.5 rounded-md px-3 py-2 text-sm font-medium transition-colors",
                  active
                    ? "bg-[var(--accent-muted)] text-[var(--accent-hover)]"
                    : "text-[var(--text-2)] hover:bg-[var(--surface-2)] hover:text-[var(--text-1)]",
                )}
              >
                {NAV_ICONS[item.href] ?? <Activity className="h-4 w-4" />}
                {item.title}
              </Link>
            );
          })}
        </nav>

        <div className="space-y-1 border-t border-[var(--border)] p-2">
          {isAdmin && (
            <Link
              href={inAdmin ? "/app/executions" : "/admin/dashboard"}
              className="flex items-center gap-2.5 rounded-md px-3 py-2 text-sm font-medium text-[var(--text-2)] transition-colors hover:bg-[var(--surface-2)] hover:text-[var(--text-1)]"
            >
              <ArrowLeftRight className="h-4 w-4" />
              {inAdmin ? "Tenant view" : "Admin console"}
            </Link>
          )}
          <button
            onClick={logout}
            className="flex w-full items-center gap-2.5 rounded-md px-3 py-2 text-sm font-medium text-[var(--text-2)] transition-colors hover:bg-[var(--surface-2)] hover:text-[var(--text-1)]"
          >
            <LogOut className="h-4 w-4" />
            Logout
          </button>
          <div className="px-3 pb-1 pt-2">
            <div className="truncate font-mono text-[10px] text-[var(--text-3)]" title={payload?.sub}>
              {payload?.sub}
            </div>
            <div className="text-[10px] text-[var(--text-3)]">
              {payload?.tenant_id || "system"}
            </div>
          </div>
        </div>
      </aside>

      {/* ── Main ───────────────────────────────────────────────────── */}
      <main className="ml-56 min-h-screen flex-1 px-8 py-6">{children}</main>
    </div>
  );
}
