import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import NotebookWorkspace from "@/components/NotebookWorkspace";

const authFetchMock = vi.hoisted(() => vi.fn());
vi.mock("@/components/AppProvider", () => ({
  useAppContext: () => ({ authFetch: authFetchMock }),
}));
vi.mock("@/components/BookGradePicker", () => ({ default: () => null }));
vi.mock("@/components/AudioButton", () => ({ default: () => null }));
vi.mock("@/components/LearningBlockRenderer", () => ({ default: ({ blocks }: { blocks: { content: string }[] }) => <p>{blocks[0]?.content}</p> }));
vi.mock("@/components/DiffViewer", () => ({ default: () => null }));

function jsonResponse(data: unknown, status = 200) {
  return new Response(JSON.stringify(data), { status, headers: { "Content-Type": "application/json" } });
}

describe("NotebookWorkspace block counts", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    window.confirm = vi.fn(() => true);
  });

  it("refreshes the list count after adding and deleting a block, and can reread it", async () => {
    const user = userEvent.setup();
    let blocks: { id: number; position: number; block_type: "text_markdown"; content: string; metadata: Record<string, never> }[] = [];
    authFetchMock.mockImplementation(async (url: string, init: RequestInit = {}) => {
      const method = init.method ?? "GET";
      if (url === "/api/v1/notebooks" && method === "GET") {
        return jsonResponse({ items: [{ id: 7, title: "موقت", book_id: null, block_count: blocks.length }] });
      }
      if (url === "/api/v1/notebooks/7" && method === "GET") return jsonResponse({ id: 7, title: "موقت", book_id: null, blocks });
      if (url === "/api/v1/notebooks/7/blocks" && method === "POST") {
        blocks = [{ id: 19, position: 0, block_type: "text_markdown", content: "یادداشت تازه", metadata: {} }];
        return jsonResponse(blocks[0], 201);
      }
      if (url === "/api/v1/notebooks/7/blocks/19" && method === "DELETE") {
        blocks = [];
        return new Response(null, { status: 204 });
      }
      return jsonResponse({ detail: `مسیر مدیریت‌نشده: ${method} ${url}` }, 404);
    });

    render(<NotebookWorkspace />);
    const listButton = () => screen.getByRole("button", { name: /موقت/ });
    await waitFor(() => expect(listButton()).toHaveTextContent("(۰ بلوک)"));
    await user.click(listButton());

    await user.type(screen.getByPlaceholderText("محتوا"), "یادداشت تازه");
    await user.click(screen.getByRole("button", { name: "افزودن" }));
    await waitFor(() => expect(listButton()).toHaveTextContent("(۱ بلوک)"));
    expect(await screen.findByText("یادداشت تازه")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "حذف بلوک" }));
    await waitFor(() => expect(listButton()).toHaveTextContent("(۰ بلوک)"));
    await waitFor(() => expect(screen.getByText(/هنوز بلوکی ندارید/)).toBeInTheDocument());

    await user.click(listButton());
    await waitFor(() => expect(screen.getByText(/هنوز بلوکی ندارید/)).toBeInTheDocument());
    expect(authFetchMock).toHaveBeenCalledWith("/api/v1/notebooks/7", expect.anything());
  });
});
