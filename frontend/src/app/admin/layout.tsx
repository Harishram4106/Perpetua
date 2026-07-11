"use client";

import { AppShell } from "@/components/layout/AppShell";

const navItems = [
  { title: "Dashboard", href: "/admin/dashboard" },
  { title: "Executions", href: "/admin/executions" },
  { title: "Reconciliation", href: "/admin/reconciliation" },
  { title: "Workers", href: "/admin/workers" },
  { title: "Audit", href: "/admin/audit" },
];

export default function AdminLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return <AppShell navItems={navItems}>{children}</AppShell>;
}
