import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import AdminBookUploadCard from "@/components/admin/AdminBookUploadCard";
import AdminBookReviewSection from "@/components/admin/AdminBookReviewSection";
import AdminKbPanel from "@/components/AdminKbPanel";
import { detectClientFileFormat, type BookStatus } from "@/components/admin/adminTypes";
import type { AdminBooksState } from "@/components/admin/useAdminBooksState";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function makeBaseState(overrides: Partial<AdminBooksState> = {}): AdminBooksState {
  const book: BookStatus = {
    id: 11,
    title: "فیزیک دوازدهم",
    grade_number: 12,
    total_pdf_pages: 1,
    status: "created",
    catalog_status: "pending_review",
    is_published: false,
    pages: { needs_review: 1 },
  };
  return {
    submit: vi.fn((e) => e.preventDefault()),
    title: "فیزیک دوازدهم",
    setTitle: vi.fn(),
    grade: 12,
    setGrade: vi.fn(),
    branchCode: "theoretical",
    setBranchCode: vi.fn(),
    branchOptions: [{ code: "theoretical", title: "نظری", min_grade: 10, max_grade: 12 }],
    fieldOptions: [{ code: "math_physics", title: "ریاضی‌فیزیک", branch_code: "theoretical", branch_title: "نظری" }],
    subjectOptions: [],
    subjectCode: "",
    setSubjectCode: vi.fn(),
    selectedFieldCodes: ["math_physics"],
    setSelectedFieldCodes: vi.fn(),
    academicYearCode: "",
    setAcademicYearCode: vi.fn(),
    editionLabel: "",
    setEditionLabel: vi.fn(),
    printYear: "",
    setPrintYear: vi.fn(),
    publisher: "",
    setPublisher: vi.fn(),
    isGeneralBook: false,
    setIsGeneralBook: vi.fn(),
    catalogJson: "{}",
    setCatalogJson: vi.fn(),
    catalogSubmitting: false,
    handleImportCurriculumCatalog: vi.fn(),
    importUrl: "https://example.edu/ch1.html",
    setImportUrl: vi.fn(),
    urlImporting: false,
    handleImportFromUrl: vi.fn(),
    file: null,
    setFile: vi.fn(),
    selectedFileFormat: "docx",
    isPdfUpload: false,
    startPage: 1,
    setStartPage: vi.fn(),
    endPage: 2,
    setEndPage: vi.fn(),
    submitting: false,
    error: "",
    setError: vi.fn(),
    uploadMessage: "",
    setUploadMessage: vi.fn(),
    book,
    books: [book],
    pages: [
      {
        pdf_page_index: 1,
        printed_page_number: 8,
        chapter_number: 1,
        chapter_title: "حرکت",
        status: "needs_review",
        warnings: [],
        markdown_content: "رابطه $F = ma$",
        visual_elements: [],
        extraction_model: "structured-docx",
        edited_by_human: false,
        error_message: null,
        image_url: null,
      },
    ],
    pagesLoading: false,
    selectedIdx: 1,
    selectedPage: {
      pdf_page_index: 1,
      printed_page_number: 8,
      chapter_number: 1,
      chapter_title: "حرکت",
      status: "needs_review",
      warnings: [],
      markdown_content: "رابطه $F = ma$",
      visual_elements: [],
      extraction_model: "structured-docx",
      edited_by_human: false,
      error_message: null,
      image_url: null,
    },
    selectPageForEdit: vi.fn(),
    refreshBookPages: vi.fn(),
    pageImageSrc: null,
    imageError: false,
    setImageError: vi.fn(),
    editPrintedPage: "8",
    setEditPrintedPage: vi.fn(),
    editChapterNumber: "1",
    setEditChapterNumber: vi.fn(),
    editChapterTitle: "حرکت",
    setEditChapterTitle: vi.fn(),
    editMarkdown: "رابطه $F = ma$",
    setEditMarkdown: vi.fn(),
    savingPage: false,
    saveMessage: "",
    setSaveMessage: vi.fn(),
    saveError: "",
    setSaveError: vi.fn(),
    handleSavePage: vi.fn((e) => e.preventDefault()),
    handleFlagPage: vi.fn(),
    pageFlagReason: "",
    setPageFlagReason: vi.fn(),
    pageFlagUnpublish: true,
    setPageFlagUnpublish: vi.fn(),
    showReviewDiff: false,
    setShowReviewDiff: vi.fn(),
    diffBaseline: "saved",
    setDiffBaseline: vi.fn(),
    diffMarkersEnabled: false,
    hasOriginalSnapshot: false,
    effectiveDiffBaseline: "saved",
    diffBeforeMarkdown: "",
    liveMarkdownDiff: { rows: [], addedCount: 0, removedCount: 0, hasChanges: false },
    previewOpen: false,
    setPreviewOpen: vi.fn(),
    previewStatus: "all",
    setPreviewStatus: vi.fn(),
    previewVersion: 1,
    previewHtml: "",
    processedPages: 1,
    pageArtifacts: {
      book_id: 11,
      page_index: 1,
      summary: { formulas: 1, tables: 1, charts: 1 },
      formulas: [
        {
          id: 1,
          book_id: 11,
          pdf_page_index: 1,
          sequence_index: 1,
          latex: "F = m a",
          raw_text: "$F = m a$",
          is_display: true,
          label: null,
          variables: ["F", "m", "a"],
          bbox: { x: 0.1, y: 0.2, w: 0.5, h: 0.08 },
          confidence: 1,
          source_kind: "markdown_latex",
          needs_review: true,
        },
      ],
      tables: [
        {
          id: 2,
          book_id: 11,
          pdf_page_index: 1,
          sequence_index: 1,
          caption: "جدول ۱",
          headers: ["زمان", "مکان"],
          rows: [["0", "4"]],
          row_count: 1,
          col_count: 2,
          bbox: { x: 0.1, y: 0.35, w: 0.7, h: 0.2 },
          confidence: 1,
          source_kind: "markdown_table",
          needs_review: true,
        },
      ],
      charts: [
        {
          id: 3,
          book_id: 11,
          pdf_page_index: 1,
          sequence_index: 1,
          chart_type: "chart",
          title: "نمودار سرعت-زمان",
          x_axis_label: "زمان",
          y_axis_label: "سرعت",
          series: [],
          description_fa: "تغییرات سرعت بر حسب زمان",
          bbox: { x: 0.15, y: 0.6, w: 0.5, h: 0.25 },
          confidence: 1,
          source_kind: "visual_element",
          needs_review: true,
        },
      ],
    },
    artifactsLoading: false,
    artifactsExtracting: false,
    artifactsError: "",
    artifactsMessage: "",
    loadBookArtifacts: vi.fn(),
    handleExtractBookArtifacts: vi.fn(),
    ...overrides,
  } as unknown as AdminBooksState;
}

describe("Phase 5 Multimodal Ingestion & Structured Extraction UI", () => {
  it("detects Office & ZIP formats client-side", () => {
    expect(detectClientFileFormat(new File(["x"], "lesson.docx"))).toBe("docx");
    expect(detectClientFileFormat(new File(["x"], "slides.pptx"))).toBe("pptx");
    expect(detectClientFileFormat(new File(["x"], "sheet.xlsx"))).toBe("xlsx");
    expect(detectClientFileFormat(new File(["x"], "bundle.zip"))).toBe("zip");
    expect(detectClientFileFormat(new File(["x"], "bad.rtf"))).toBe("unknown");
  });

  it("renders extended accept list & SSRF-protected URL import trigger in AdminBookUploadCard", async () => {
    const user = userEvent.setup();
    const handleImportFromUrl = vi.fn();
    render(<AdminBookUploadCard state={makeBaseState({ handleImportFromUrl })} />);

    const fileInput = document.querySelector('input[type="file"]') as HTMLInputElement;
    expect(fileInput.accept).toContain(".docx");
    expect(fileInput.accept).toContain(".pptx");
    expect(fileInput.accept).toContain(".xlsx");
    expect(fileInput.accept).toContain(".zip");

    await user.click(screen.getByText(/دریافت کتاب از نشانی اینترنتی/));
    await user.click(screen.getByRole("button", { name: /دریافت و ثبت در صف QA/ }));
    expect(handleImportFromUrl).toHaveBeenCalledTimes(1);
  });

  it("displays extracted formulas, tables, charts with normalized bbox & re-extract button", async () => {
    const user = userEvent.setup();
    const handleExtractBookArtifacts = vi.fn();
    render(<AdminBookReviewSection state={makeBaseState({ handleExtractBookArtifacts })} />);

    expect(screen.getByText("F = m a")).toBeInTheDocument();
    expect(screen.getByText("زمان")).toBeInTheDocument();
    expect(screen.getByText("نمودار سرعت-زمان")).toBeInTheDocument();
    expect(screen.getByText(/x:10% y:20% w:50% h:8%/)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /استخراج مجدد/ }));
    expect(handleExtractBookArtifacts).toHaveBeenCalledWith(11, 1);
  });

  it("triggers on-demand artifact extraction & PDF isolation status in AdminKbPanel without extra mount fetches", async () => {
    const user = userEvent.setup();
    const calls: string[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init: RequestInit = {}) => {
        const key = `${init.method ?? "GET"} ${url.split("?")[0]}`;
        calls.push(key);
        if (key === "GET /api/v1/admin/books") {
          return new Response(
            JSON.stringify([{ id: 7, title: "فیزیک", grade_number: 12, major_code: "math_physics", total_pdf_pages: 2, status: "created" }]),
            { status: 200, headers: { "Content-Type": "application/json" } }
          );
        }
        if (key === "GET /api/v1/admin/kb/jobs") {
          return new Response(JSON.stringify({ jobs: [] }), { status: 200, headers: { "Content-Type": "application/json" } });
        }
        if (key === "GET /api/v1/admin/kb/books/7/figures") {
          return new Response(JSON.stringify({ figures: [] }), { status: 200, headers: { "Content-Type": "application/json" } });
        }
        if (key === "POST /api/v1/admin/kb/books/7/artifacts/extract") {
          return new Response(
            JSON.stringify({ pages_scanned: 2, formulas_count: 3, tables_count: 1, charts_count: 2, pdf_bbox_pages_matched: 2 }),
            { status: 200, headers: { "Content-Type": "application/json" } }
          );
        }
        if (key === "GET /api/v1/admin/kb/pdf-isolation/status") {
          return new Response(
            JSON.stringify({ enabled: true, worker_script_exists: true, timeout_seconds: 45, max_memory_mb: 768, max_cpu_seconds: 30 }),
            { status: 200, headers: { "Content-Type": "application/json" } }
          );
        }
        return new Response("{}", { status: 404 });
      })
    );

    render(<AdminKbPanel authHeaders={{}} onUnauthorized={vi.fn()} />);
    await waitFor(() => expect(screen.getByRole("button", { name: /استخراج فرمول/ })).toBeInTheDocument());
    expect(calls).not.toContain("GET /api/v1/admin/kb/pdf-isolation/status");

    await user.click(screen.getByRole("button", { name: /استخراج فرمول/ }));
    await waitFor(() => expect(screen.getByText(/فرمول: 3/)).toBeInTheDocument());

    await user.click(screen.getByRole("button", { name: /بررسی وضعیت ایزوله‌سازی PDF/ }));
    await waitFor(() => expect(screen.getByText(/768 MB/)).toBeInTheDocument());
  });
});
