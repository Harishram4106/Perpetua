const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000";

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function fetchWithAuth(path: string, options: RequestInit = {}) {
  const token = localStorage.getItem("perpetua_token");

  const headers = new Headers(options.headers || {});
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }

  if (
    !headers.has("Content-Type") &&
    options.method &&
    options.method !== "GET"
  ) {
    headers.set("Content-Type", "application/json");
  }

  const response = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers,
  });

  if (!response.ok) {
    const errorText = await response.text();
    throw new ApiError(response.status, `API Error ${response.status}: ${errorText}`);
  }

  return response.json();
}

export const api = {
  get: (path: string) => fetchWithAuth(path, { method: "GET" }),
  post: (path: string, body?: any) =>
    fetchWithAuth(path, {
      method: "POST",
      body: body ? JSON.stringify(body) : undefined,
    }),
};
