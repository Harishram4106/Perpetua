"use client";

import React, { createContext, useContext, useEffect, useState } from "react";
import { useRouter, usePathname } from "next/navigation";
import { parseJwt, JWTPayload } from "./token";

interface AuthContextType {
  token: string | null;
  payload: JWTPayload | null;
  login: (token: string) => void;
  logout: () => void;
  isAuthenticated: boolean;
  isAdmin: boolean;
}

const AuthContext = createContext<AuthContextType | undefined>(undefined);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [token, setToken] = useState<string | null>(null);
  const [payload, setPayload] = useState<JWTPayload | null>(null);
  const [isReady, setIsReady] = useState(false);
  const router = useRouter();
  const pathname = usePathname();

  useEffect(() => {
    const storedToken = localStorage.getItem("perpetua_token");
    if (storedToken) {
      const decoded = parseJwt(storedToken);
      if (decoded && (!decoded.exp || decoded.exp * 1000 > Date.now())) {
        // eslint-disable-next-line react-hooks/set-state-in-effect
        setToken(storedToken);
        // eslint-disable-next-line react-hooks/set-state-in-effect
        setPayload(decoded);
      } else {
        localStorage.removeItem("perpetua_token");
      }
    }
    setIsReady(true);
  }, []);

  useEffect(() => {
    if (!isReady) return;

    const isPublic = pathname === "/login" || pathname === "/";
    const isAdminRoute = pathname?.startsWith("/admin");

    if (!token && !isPublic) {
      router.push("/login");
    } else if (!token && pathname === "/") {
      router.push("/login");
    } else if (token && isAdminRoute && payload?.role !== "admin") {
      router.push("/app/executions");
    } else if (token && (pathname === "/login" || pathname === "/")) {
      if (payload?.role === "admin") {
        router.push("/admin/dashboard");
      } else {
        router.push("/app/executions");
      }
    }
  }, [isReady, token, pathname, payload, router]);

  const login = (newToken: string) => {
    const decoded = parseJwt(newToken);
    if (decoded) {
      localStorage.setItem("perpetua_token", newToken);
      setToken(newToken);
      setPayload(decoded);
      if (decoded.role === "admin") {
        router.push("/admin/dashboard");
      } else {
        router.push("/app/executions");
      }
    }
  };

  const logout = () => {
    localStorage.removeItem("perpetua_token");
    setToken(null);
    setPayload(null);
    router.push("/login");
  };

  if (!isReady) {
    return (
      <div className="min-h-screen flex items-center justify-center">
        Loading...
      </div>
    );
  }

  return (
    <AuthContext.Provider
      value={{
        token,
        payload,
        login,
        logout,
        isAuthenticated: !!token,
        isAdmin: payload?.role === "admin",
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const context = useContext(AuthContext);
  if (context === undefined) {
    throw new Error("useAuth must be used within an AuthProvider");
  }
  return context;
}
