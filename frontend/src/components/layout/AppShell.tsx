import * as React from "react";
import Link from "next/link";
import { useAuth } from "@/lib/auth/auth-context";
import { Button } from "@/components/ui/button";

interface NavItem {
  title: string;
  href: string;
}

export function AppShell({
  children,
  navItems,
}: {
  children: React.ReactNode;
  navItems: NavItem[];
}) {
  const { logout, payload, isAdmin } = useAuth();

  return (
    <div className="flex min-h-screen flex-col bg-slate-50">
      <header className="sticky top-0 z-10 flex h-16 items-center gap-4 border-b bg-white px-6">
        <div className="flex flex-1 items-center gap-6">
          <div className="font-bold text-lg">
            Perpetua {isAdmin ? "Admin" : "Console"}
          </div>
          <nav className="flex items-center gap-4">
            {navItems.map((item) => (
              <Link
                key={item.href}
                href={item.href}
                className="text-sm font-medium text-slate-600 hover:text-slate-900"
              >
                {item.title}
              </Link>
            ))}
          </nav>
        </div>
        <div className="flex items-center gap-4">
          <div className="text-sm text-slate-500">
            {payload?.sub} ({payload?.tenant_id || "System"})
          </div>
          {isAdmin && !window.location.pathname.startsWith("/admin") && (
            <Link href="/admin/dashboard">
              <Button variant="outline" size="sm">
                Admin
              </Button>
            </Link>
          )}
          {!isAdmin && window.location.pathname.startsWith("/admin") && (
            <Link href="/app/executions">
              <Button variant="outline" size="sm">
                User Console
              </Button>
            </Link>
          )}
          {isAdmin && window.location.pathname.startsWith("/admin") && (
            <Link href="/app/executions">
              <Button variant="outline" size="sm">
                Tenant View
              </Button>
            </Link>
          )}
          <Button variant="ghost" size="sm" onClick={logout}>
            Logout
          </Button>
        </div>
      </header>
      <main className="flex-1 p-6">{children}</main>
    </div>
  );
}
