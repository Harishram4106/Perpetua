"use client";

import { useState } from "react";
import { Infinity as InfinityIcon, KeyRound } from "lucide-react";
import { useAuth } from "@/lib/auth/auth-context";
import { parseJwt } from "@/lib/auth/token";
import { Button } from "@/components/ui/button";

export default function LoginPage() {
  const [tokenInput, setTokenInput] = useState("");
  const [error, setError] = useState("");
  const { login } = useAuth();

  const handleLogin = (e: React.FormEvent) => {
    e.preventDefault();
    setError("");

    if (!tokenInput.trim()) {
      setError("Please paste a JWT token.");
      return;
    }

    const payload = parseJwt(tokenInput.trim());
    if (!payload || !payload.sub || !payload.role) {
      setError("Invalid JWT token format.");
      return;
    }

    login(tokenInput.trim());
  };

  return (
    <div className="relative flex min-h-screen items-center justify-center overflow-hidden bg-[var(--bg)] px-4">
      {/* Subtle radial glow behind the card */}
      <div
        aria-hidden
        className="pointer-events-none absolute inset-0"
        style={{
          background:
            "radial-gradient(600px circle at 50% 35%, rgba(57,135,229,0.08), transparent 70%)",
        }}
      />

      <div className="relative w-full max-w-sm">
        <div className="mb-8 flex flex-col items-center gap-3">
          <span className="flex h-12 w-12 items-center justify-center rounded-xl border border-[var(--border-strong)] bg-[var(--surface-2)] text-[var(--accent)]">
            <InfinityIcon className="h-6 w-6" />
          </span>
          <div className="text-center">
            <h1 className="text-lg font-semibold tracking-tight">Perpetua</h1>
            <p className="text-sm text-[var(--text-3)]">
              Durable workflow execution console
            </p>
          </div>
        </div>

        <form
          onSubmit={handleLogin}
          className="rounded-lg border border-[var(--border)] bg-[var(--surface)] p-6"
        >
          <label className="mb-2 flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-[var(--text-3)]">
            <KeyRound className="h-3.5 w-3.5" />
            Access token
          </label>
          <textarea
            value={tokenInput}
            onChange={(e) => setTokenInput(e.target.value)}
            placeholder="Paste your JWT…"
            rows={4}
            spellCheck={false}
            className="w-full resize-none rounded-md border border-[var(--border-strong)] bg-[var(--bg)] p-3 font-mono text-xs leading-relaxed text-[var(--text-1)] placeholder:text-[var(--text-3)] focus-visible:border-[var(--accent)] focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-[var(--accent)]"
          />
          {error && (
            <p className="mt-2 text-xs text-[var(--status-critical)]">{error}</p>
          )}
          <Button type="submit" className="mt-4 w-full">
            Sign in
          </Button>
          <p className="mt-4 text-center text-xs leading-relaxed text-[var(--text-3)]">
            Tokens are signed with the deployment&apos;s{" "}
            <code className="font-mono">PERPETUA_JWT_SECRET</code>.
          </p>
        </form>
      </div>
    </div>
  );
}
