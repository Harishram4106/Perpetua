import { render, screen } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach } from "vitest";
import AdminExecutionsPage from "../page";
import { useExecutions } from "@/lib/api/hooks";

vi.mock("@/lib/api/hooks", () => ({
  useExecutions: vi.fn(),
}));

describe("Admin ExecutionsPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("renders data correctly using array response", () => {
    vi.mocked(useExecutions).mockReturnValue({
      data: [
        {
          id: "admin-exec-1",
          tenant_id: "tenant-xyz",
          workflow_type: "AdminTest",
          workflow_version: "2.0",
          status: "COMPLETED",
          created_at: "2023-01-01T00:00:00",
          current_seq: 10,
        },
      ],
      isLoading: false,
      error: null,
      refetch: vi.fn(),
      isFetching: false,
    } as any);

    render(<AdminExecutionsPage />);

    expect(screen.getByText("admin")).toBeInTheDocument(); // from admin-exec-1 split
    expect(screen.getByText("tenant-xyz")).toBeInTheDocument();
    expect(screen.getByText("AdminTest")).toBeInTheDocument();
    expect(screen.getByText("COMPLETED")).toBeInTheDocument();
    expect(screen.getByText("10")).toBeInTheDocument();
  });
});
