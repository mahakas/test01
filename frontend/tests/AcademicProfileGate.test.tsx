import { render, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import AcademicProfileGate from "@/components/AcademicProfileGate";

const appState = vi.hoisted(() => ({ authFetch: vi.fn() }));
vi.mock("@/components/AppProvider", () => ({
  useAppContext: () => ({ authFetch: appState.authFetch, preferences: { general: { language: "fa" } } }),
}));
vi.mock("@/components/AcademicProfilePicker", () => ({ default: () => null }));

function response(body: unknown) {
  return { ok: true, json: () => Promise.resolve(body) };
}

describe("AcademicProfileGate", () => {
  it("hydrates landing selectors from an existing grade, branch, and field profile", async () => {
    appState.authFetch = vi.fn().mockResolvedValue(response({
      profile: {
        exists: true,
        grade_number: 12,
        branch_code: "theoretical",
        field_code: "math_physics",
      },
    }));
    const onLoaded = vi.fn();
    render(<AcademicProfileGate onLoaded={onLoaded} />);
    await waitFor(() => expect(onLoaded).toHaveBeenCalledWith({
      gradeNumber: 12,
      branchCode: "theoretical",
      fieldCode: "math_physics",
    }));
  });
});
