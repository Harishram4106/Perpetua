import { render, screen } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach } from "vitest";
import ExecutionsPage from "../page";
import { useExecutions } from "@/lib/api/hooks";

vi.mock("@/lib/api/hooks", () => ({
  useExecutions: vi.fn(),
}));

describe("Tenant ExecutionsPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("renders loading state", () => {
    vi.mocked(useExecutions).mockReturnValue({
      data: undefined,
      isLoading: true,
      error: null,
      refetch: vi.fn(),
      isFetching: false,
    } as any);

    const { container } = render(<ExecutionsPage />);
    expect(container.querySelectorAll(".skeleton").length).toBeGreaterThan(0);
  });

  it("renders error state", () => {
    vi.mocked(useExecutions).mockReturnValue({
      data: undefined,
      isLoading: false,
      error: new Error("Failed"),
      refetch: vi.fn(),
      isFetching: false,
    } as any);

    render(<ExecutionsPage />);
    expect(screen.getByText("Failed to load executions")).toBeInTheDocument();
  });

  it("renders data correctly using array response", () => {
    vi.mocked(useExecutions).mockReturnValue({
      data: [
        {
          id: "test-exec-1",
          workflow_type: "TestWorkflow",
          workflow_version: "1.0",
          status: "RUNNING",
          created_at: "2023-01-01T00:00:00",
          current_seq: 5,
        },
      ],
      isLoading: false,
      error: null,
      refetch: vi.fn(),
      isFetching: false,
    } as any);

    render(<ExecutionsPage />);

    expect(screen.getByText("test-exec-1")).toBeInTheDocument();
    expect(screen.getByText("TestWorkflow")).toBeInTheDocument();
    // "RUNNING" appears both as a filter pill and as the row's status badge.
    expect(screen.getAllByText("RUNNING").length).toBeGreaterThanOrEqual(2);
    expect(screen.getByText("5")).toBeInTheDocument();
  });
});
