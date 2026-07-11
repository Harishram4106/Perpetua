import { describe, it, expect, beforeEach, vi } from "vitest";
import { api } from "../client";

describe("apiClient", () => {
  beforeEach(() => {
    localStorage.clear();
    vi.restoreAllMocks();

    // Mock fetch globally
    global.fetch = vi.fn().mockResolvedValue({
      ok: true,
      json: () => Promise.resolve({ data: "test" }),
    });
  });

  it("injects Authorization header when token exists in localStorage", async () => {
    localStorage.setItem("perpetua_token", "test-token-123");

    await api.get("/test");

    expect(global.fetch).toHaveBeenCalledWith(
      "http://127.0.0.1:8000/test",
      expect.objectContaining({
        method: "GET",
        headers: expect.any(Headers),
      }),
    );

    const callArgs = vi.mocked(global.fetch).mock.calls[0];
    const headers = callArgs[1]?.headers as Headers;
    expect(headers.get("Authorization")).toBe("Bearer test-token-123");
  });

  it("does not inject Authorization header when no token exists", async () => {
    await api.get("/test");

    expect(global.fetch).toHaveBeenCalledWith(
      "http://127.0.0.1:8000/test",
      expect.objectContaining({
        method: "GET",
        headers: expect.any(Headers),
      }),
    );

    const callArgs = vi.mocked(global.fetch).mock.calls[0];
    const headers = callArgs[1]?.headers as Headers;
    expect(headers.has("Authorization")).toBe(false);
  });

  it("throws error when response is not ok", async () => {
    global.fetch = vi.fn().mockResolvedValue({
      ok: false,
      status: 401,
      text: () => Promise.resolve("Unauthorized"),
    });

    await expect(api.get("/test")).rejects.toThrow(
      "API Error 401: Unauthorized",
    );
  });
});
