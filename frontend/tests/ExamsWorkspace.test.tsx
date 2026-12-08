import { afterEach, describe, expect, it, vi } from "vitest";
import { render, waitFor } from "@testing-library/react";
import ExamsWorkspace from "@/components/ExamsWorkspace";

const mockUseAppContext = vi.fn();
const mockApiGet = vi.fn();

vi.mock("@/components/AppProvider", () => ({
  useAppContext: () => mockUseAppContext(),
  buildUserAuthHeaders: (token: string | null) => token ? { Authorization: `Bearer ${token}` } : {},
}));

vi.mock("@/lib/apiClient", () => ({
  api: { get: (...args: unknown[]) => mockApiGet(...args) },
  ApiError: class ApiError extends Error {
    kind: string;
    constructor(message: string, kind = "http") { super(message); this.kind = kind; }
  },
}));

afterEach(() => {
  vi.clearAllMocks();
});

describe("ExamsWorkspace textbook loading", () => {
  it("uses the signed-in academic profile to request the correct curriculum books", async () => {
    const authFetch = vi.fn(async () => new Response(JSON.stringify({
      profile: {
        exists: true,
        grade_number: 12,
        branch_code: "theoretical",
        field_code: "math_physics",
        academic_year_code: "1405-1406",
      },
    }), { status: 200, headers: { "Content-Type": "application/json" } }));
    mockUseAppContext.mockReturnValue({
      user: { id: "student-1", role: "student" },
      token: "session-token",
      authFetch,
      openLoginModal: vi.fn(),
    });
    mockApiGet.mockImplementation(async (url: string) => {
      if (url.startsWith("/api/v1/curriculum/books?")) return [];
      if (url.startsWith("/api/v1/exams?")) return [];
      throw new Error(`Unexpected API request: ${url}`);
    });

    render(<ExamsWorkspace />);

    await waitFor(() => expect(mockApiGet).toHaveBeenCalledWith(
      "/api/v1/curriculum/books?grade_number=12&branch_code=theoretical&field_code=math_physics&academic_year_code=1405-1406",
      { headers: { Authorization: "Bearer session-token" } }
    ));
    expect(authFetch).toHaveBeenCalledWith("/api/v1/account/academic-profile");
    expect(mockApiGet).not.toHaveBeenCalledWith("/api/v1/books", expect.anything());
  });

  it("does not request books when the academic profile is incomplete", async () => {
    const authFetch = vi.fn(async () => new Response(JSON.stringify({
      profile: { exists: false, grade_number: null },
    }), { status: 200, headers: { "Content-Type": "application/json" } }));
    mockUseAppContext.mockReturnValue({
      user: { id: "student-1", role: "student" },
      token: "session-token",
      authFetch,
      openLoginModal: vi.fn(),
    });
    mockApiGet.mockResolvedValue([]);

    render(<ExamsWorkspace />);

    await waitFor(() => expect(mockApiGet).toHaveBeenCalledWith(
      "/api/v1/exams?limit=30",
      { headers: { Authorization: "Bearer session-token" } }
    ));
    expect(mockApiGet).not.toHaveBeenCalledWith(expect.stringContaining("/curriculum/books"), expect.anything());
  });
});
