"use client";

import { AppShell } from "@/components/layout/AppShell";

const navItems = [
  { title: "Executions", href: "/app/executions" },
  { title: "Start Workflow", href: "/app/start" },
];

export default function AppLayout({ children }: { children: React.ReactNode }) {
  return <AppShell navItems={navItems}>{children}</AppShell>;
}
