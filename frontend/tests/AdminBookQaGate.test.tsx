import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import AdminBookQaQueueCard from "@/components/admin/AdminBookQaQueueCard";
import AdminBookStatusCard from "@/components/admin/AdminBookStatusCard";
import type { AdminBooksState } from "@/components/admin/useAdminBooksState";
import type { BookStatus } from "@/components/admin/adminTypes";

function makeState(overrides: Partial<AdminBooksState> = {}): AdminBooksState {
  const defaultBook: BookStatus = {
    id: 42,
    title: "فیزیک دوازدهم ریاضی",
    grade_number: 12,
    total_pdf_pages: 2,
    status: "created",
    catalog_status: "pending_review",
    is_published: false,
    qa_ready_to_approve: false,
    visual_pages_count: 1,
    pages: { done: 1, needs_review: 1 },
  };
  return {
    books: [defaultBook],
    book: defaultBook,
    setBook: vi.fn(),
    setPages: vi.fn(),
    setPagesLoading: vi.fn(),
    processedPages: 2,
    progress: 100,
    previewOpen: false,
    setPreviewOpen: vi.fn(),
    setPreviewStatus: vi.fn(),
    setPreviewVersion: vi.fn(),
    openBookMetaEditor: vi.fn(),
    editingBookMeta: false,
    setEditingBookMeta: vi.fn(),
    editBookTitle: "",
    setEditBookTitle: vi.fn(),
    editBookGrade: 12,
    setEditBookGrade: vi.fn(),
    editBookMajor: "",
    setEditBookMajor: vi.fn(),
    handleSaveBookMeta: vi.fn(),
    handleReindexBook: vi.fn(),
    handleReprocessBook: vi.fn(),
    handleDeleteBook: vi.fn(),
    bookActionBusy: null,
    bookActionMessage: "",
    setBookActionMessage: vi.fn(),
    bookActionError: "",
    setBookActionError: vi.fn(),
    deleteBookConfirm: "none",
    setDeleteBookConfirm: vi.fn(),
    deleteConflictDetail: "",
    setDeleteConflictDetail: vi.fn(),
    selectPageForEdit: vi.fn(),
    uploadMessage: "",
    setUploadMessage: vi.fn(),
    setSaveMessage: vi.fn(),
    fieldOptions: [],
    qaScope: "pending",
    setQaScope: vi.fn(),
    qaQueue: {
      scope: "pending",
      policy: "human_qa_required",
      published_catalog_statuses: ["approved", "demo"],
      summary: { total: 2, pending: 1, ready_to_approve: 1, rejected: 0, approved: 1, ingesting: 0, failed: 0 },
      items: [
        defaultBook,
        {
          id: 43,
          title: "حسابان دوازدهم",
          grade_number: 12,
          total_pdf_pages: 1,
          status: "created",
          catalog_status: "pending_review",
          is_published: false,
          qa_ready_to_approve: true,
          visual_pages_count: 0,
          pages: { done: 1 },
        },
      ],
    },
    qaQueueLoading: false,
    qaHistory: [
      {
        id: 1,
        book_id: 42,
        pdf_page_index: 1,
        decision: "page_approved",
        previous_status: "needs_review",
        new_status: "done",
        previous_catalog_status: "pending_review",
        new_catalog_status: "pending_review",
        note: "فرمول بررسی شد",
        reviewer_actor: "admin-console",
        reviewer_user_id: null,
        pages_done_count: 1,
        pages_needs_review_count: 1,
        pages_failed_count: 0,
        created_at: "2026-12-06T12:00:00Z",
      },
    ],
    qaHistoryLoading: false,
    qaNote: "",
    setQaNote: vi.fn(),
    pageFlagReason: "",
    setPageFlagReason: vi.fn(),
    pageFlagUnpublish: true,
    setPageFlagUnpublish: vi.fn(),
    refreshQaQueue: vi.fn(async () => undefined),
    refreshQaHistory: vi.fn(async () => undefined),
    handleQaDecision: vi.fn(async () => undefined),
    handleFlagPage: vi.fn(async () => undefined),
    selectBookForQa: vi.fn(),
    ...overrides,
  } as unknown as AdminBooksState;
}

afterEach(() => {
  cleanup();
});

describe("Human QA Publishing Gate Admin UI", () => {
  it("disables publish when pages still need review, shows honest status chip, and allows reject", async () => {
    const user = userEvent.setup();
    const handleQaDecision = vi.fn(async () => undefined);
    const state = makeState({ handleQaDecision });

    render(<AdminBookStatusCard state={state} />);

    expect(screen.getByText("در انتظار تأیید QA")).toBeInTheDocument();
    expect(screen.queryByText("ناموفق")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /تأیید و انتشار برای دانش‌آموزان/ })).toBeDisabled();
    expect(screen.getByText(/پیش از انتشار باید/)).toBeInTheDocument();
    expect(screen.getByText(/تأیید صفحه/)).toBeInTheDocument();
    expect(screen.getByText(/فرمول بررسی شد/)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /رد در QA/ }));
    expect(handleQaDecision).toHaveBeenCalledWith(42, "reject");
  });

  it("enables publish when all pages are done and offers unpull once published", async () => {
    const user = userEvent.setup();
    const handleQaDecision = vi.fn(async () => undefined);
    const readyBook: BookStatus = {
      id: 43,
      title: "حسابان دوازدهم",
      grade_number: 12,
      total_pdf_pages: 2,
      status: "created",
      catalog_status: "pending_review",
      is_published: false,
      qa_ready_to_approve: true,
      pages: { done: 2 },
    };

    const { rerender } = render(
      <AdminBookStatusCard state={makeState({ book: readyBook, books: [readyBook], handleQaDecision })} />
    );

    const approveBtn = screen.getByRole("button", { name: /تأیید و انتشار برای دانش‌آموزان/ });
    expect(approveBtn).toBeEnabled();
    await user.click(approveBtn);
    expect(handleQaDecision).toHaveBeenCalledWith(43, "approve");

    const liveBook: BookStatus = {
      ...readyBook,
      status: "ready",
      catalog_status: "approved",
      is_published: true,
      qa_reviewed_by: "admin-console",
    };
    rerender(
      <AdminBookStatusCard state={makeState({ book: liveBook, books: [liveBook], handleQaDecision })} />
    );
    expect(screen.getByText("منتشرشده (تأیید QA)")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /لغو انتشار/ }));
    expect(handleQaDecision).toHaveBeenCalledWith(43, "unpull");
  });

  it("renders QA queue buckets, switches filter scope, and triggers quick approve only for ready books", async () => {
    const user = userEvent.setup();
    const setQaScope = vi.fn();
    const selectBookForQa = vi.fn();
    const handleQaDecision = vi.fn(async () => undefined);
    const state = makeState({ setQaScope, selectBookForQa, handleQaDecision });

    render(<AdminBookQaQueueCard state={state} />);

    // Only book #43 is qa_ready_to_approve, so exactly 1 quick-approve button renders
    const quickApproveButtons = screen.getAllByRole("button", { name: "تأیید و انتشار" });
    expect(quickApproveButtons).toHaveLength(1);
    await user.click(quickApproveButtons[0]);
    expect(handleQaDecision).toHaveBeenCalledWith(43, "approve");

    await user.click(screen.getByRole("button", { name: /ردشده/ }));
    expect(setQaScope).toHaveBeenCalledWith("rejected");

    await user.click(screen.getByRole("button", { name: "بررسی و بازبینی" }));
    expect(selectBookForQa).toHaveBeenCalledWith(43);
  });
});
