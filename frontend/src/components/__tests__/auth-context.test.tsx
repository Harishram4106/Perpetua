import { render, screen, act } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { AuthProvider, useAuth } from "@/lib/auth/auth-context";
import { usePathname, useRouter } from "next/navigation";

// Mock Next.js navigation
vi.mock("next/navigation", () => ({
  usePathname: vi.fn(),
  useRouter: vi.fn(),
}));

// Test Component to consume auth context
function TestComponent() {
  const { payload } = useAuth();
  return (
    <div data-testid="payload">
      {payload ? JSON.stringify(payload) : "no payload"}
    </div>
  );
}

describe("AuthProvider Route Guard", () => {
  const mockPush = vi.fn();

  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(useRouter).mockReturnValue({ push: mockPush } as any);
    localStorage.clear();
  });

  it("allows access to public paths without token", () => {
    vi.mocked(usePathname).mockReturnValue("/login");

    render(
      <AuthProvider>
        <TestComponent />
      </AuthProvider>,
    );

    expect(screen.getByTestId("payload")).toHaveTextContent("no payload");
    expect(mockPush).not.toHaveBeenCalled();
  });

  it("redirects to login for protected path when no token exists", () => {
    vi.mocked(usePathname).mockReturnValue("/app/executions");

    render(
      <AuthProvider>
        <TestComponent />
      </AuthProvider>,
    );

    expect(mockPush).toHaveBeenCalledWith("/login");
  });

  it("allows access to protected path when valid token exists", () => {
    vi.mocked(usePathname).mockReturnValue("/app/executions");

    // Create a mock JWT (header.payload.signature)
    const mockPayload = {
      sub: "test-user",
      role: "tenant",
      iat: Math.floor(Date.now() / 1000),
      exp: Math.floor(Date.now() / 1000) + 3600,
    };
    const base64Payload = btoa(JSON.stringify(mockPayload));
    const mockJwt = `header.${base64Payload}.sig`;

    localStorage.setItem("perpetua_token", mockJwt);

    render(
      <AuthProvider>
        <TestComponent />
      </AuthProvider>,
    );

    expect(mockPush).not.toHaveBeenCalled();
    expect(screen.getByTestId("payload")).toHaveTextContent("test-user");
  });

  it("redirects to unauthorized if role does not match path", () => {
    vi.mocked(usePathname).mockReturnValue("/admin/dashboard");

    // Tenant trying to access admin
    const mockPayload = {
      sub: "test-user",
      role: "tenant",
      iat: Math.floor(Date.now() / 1000),
      exp: Math.floor(Date.now() / 1000) + 3600,
    };
    const base64Payload = btoa(JSON.stringify(mockPayload));
    const mockJwt = `header.${base64Payload}.sig`;

    localStorage.setItem("perpetua_token", mockJwt);

    render(
      <AuthProvider>
        <TestComponent />
      </AuthProvider>,
    );

    expect(mockPush).toHaveBeenCalledWith("/app/executions");
  });
});
