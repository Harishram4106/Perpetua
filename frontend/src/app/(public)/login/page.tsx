"use client";

import { useState } from "react";
import { useAuth } from "@/lib/auth/auth-context";
import { parseJwt } from "@/lib/auth/token";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
  CardFooter,
} from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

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

    const payload = parseJwt(tokenInput);
    if (!payload || !payload.sub || !payload.role) {
      setError("Invalid JWT token format.");
      return;
    }

    login(tokenInput);
  };

  return (
    <div className="min-h-screen flex items-center justify-center bg-slate-50">
      <Card className="w-[400px]">
        <CardHeader>
          <CardTitle>Welcome to Perpetua</CardTitle>
          <CardDescription>
            Enter your JWT token to access the console.
          </CardDescription>
        </CardHeader>
        <form onSubmit={handleLogin}>
          <CardContent>
            <div className="flex flex-col space-y-4">
              <Input
                placeholder="eyJh..."
                value={tokenInput}
                onChange={(e) => setTokenInput(e.target.value)}
              />
              {error && <p className="text-sm text-red-500">{error}</p>}
            </div>
          </CardContent>
          <CardFooter>
            <Button type="submit" className="w-full">
              Sign In
            </Button>
          </CardFooter>
        </form>
      </Card>
    </div>
  );
}
