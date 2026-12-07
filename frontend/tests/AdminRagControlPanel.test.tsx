import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import AdminRagControlPanel from "@/components/AdminRagControlPanel";
import { sourceChip, sourceDetail } from "@/lib/sourceSummary";

const mockOverview = {
  summary: {
    total_books: 2,
    chunked_books: 1,
    official_books: 1,
    supplement_books: 1,
    parent_chunks: 4,
    child_chunks: 12,
    bbox_linked_chunks: 3,
    benchmark_cases: 1,
  },
  chunk_types: { text: 6, formula: 2, table: 2, exercise: 2 },
  config: {
    chunk_max_chars: 900,
    chunk_overlap_chars: 120,
    reranker_mode: "lexical_cross",
    reranker_model: "BAAI/bge-reranker-v2-m3",
    reranker_http_configured: false,
    official_weight: 1.0,
    supplement_weight: 0.72,
    embedding_model: "BAAI/bge-m3",
    embedding_dimension: 1024,
    vector_backend: "qdrant",
  },
  books: [
    {
      id: 10,
      title: "فیزیک یازدهم رسمی",
      grade_number: 11,
      status: "ready",
      catalog_status: "approved",
      source_type: "official",
      source_label_fa: "منبع رسمی درسی",
      pages_count: 3,
      parent_chunks: 4,
      child_chunks: 12,
      is_chunked: true,
    },
    {
      id: 11,
      title: "جزوه کمک‌درسی فیزیک",
      grade_number: 11,
      status: "ready",
      catalog_status: "approved",
      source_type: "supplement",
      source_label_fa: "منبع کمک‌درسی",
      pages_count: 1,
      parent_chunks: 0,
      child_chunks: 0,
      is_chunked: false,
    },
  ],
};

const mockBenchmarks = {
  items: [
    {
      id: 50,
      book_id: 10,
      book_title: "فیزیک یازدهم رسمی",
      question: "فرمول قانون اهم چیست؟",
      expected_page_indices: [2],
      expected_keywords: ["قانون اهم"],
      notes: "فصل ۲",
      is_active: true,
    },
  ],
};

describe("AdminRagControlPanel (Phase 6 — T6.4)", () => {
  const fetchMock = vi.fn();

  beforeEach(() => {
    fetchMock.mockReset();
    vi.stubGlobal("fetch", fetchMock);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  function installDefaultRoutes() {
    fetchMock.mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const method = (init?.method ?? "GET").toUpperCase();

      if (url === "/api/v1/auth/csrf") {
        return new Response(JSON.stringify({ csrf_token: "tok" }), { status: 200 });
      }
      if (url === "/api/v1/admin/rag/overview" && method === "GET") {
        return new Response(JSON.stringify(mockOverview), { status: 200 });
      }
      if (url === "/api/v1/admin/rag/benchmarks" && method === "GET") {
        return new Response(JSON.stringify(mockBenchmarks), { status: 200 });
      }
      if (url === "/api/v1/admin/rag/playground" && method === "POST") {
        return new Response(
          JSON.stringify({
            query: "فرمول قانون اهم",
            book_ids: [10],
            top_k: 5,
            total_candidates: 2,
            coverage: {
              mode: "chunk",
              chunked_book_ids: [10],
              page_fallback_book_ids: [],
              fallback_to_pages: false,
            },
            reranker: {
              requested_mode: "lexical_cross",
              mode_used: "lexical_cross",
              fallback_used: false,
              fallback_reason: null,
              latency_ms: 4,
              rank_changes: 2,
            },
            source_distribution: { official: 1, supplement: 1 },
            before_rerank: [
              {
                id: "chunk:1",
                chunk_id: 1,
                book_id: 10,
                book_title: "فیزیک یازدهم رسمی",
                grade_number: 11,
                pdf_page_index: 1,
                printed_page_number: 10,
                chapter_number: 1,
                chapter_title: "مقدمه",
                chunk_type: "text",
                heading_path: "مقدمه",
                content_markdown: "تاریخچه علم و دانشمند اهم",
                parent_excerpt: null,
                bbox: null,
                source_type: "official",
                source_label_fa: "منبع رسمی درسی",
                granularity: "chunk",
                score: 0.72,
                rank: 1,
              },
            ],
            after_rerank: [
              {
                id: "chunk:2",
                chunk_id: 2,
                book_id: 10,
                book_title: "فیزیک یازدهم رسمی",
                grade_number: 11,
                pdf_page_index: 2,
                printed_page_number: 24,
                chapter_number: 2,
                chapter_title: "جریان",
                chunk_type: "formula",
                heading_path: "فصل ۲ > قانون اهم",
                content_markdown: "$$V = R \\cdot I$$",
                parent_excerpt: "متن کامل بخش والد قانون اهم",
                bbox: { x: 0.15, y: 0.3, w: 0.35, h: 0.08 },
                source_type: "official",
                source_label_fa: "منبع رسمی درسی",
                granularity: "chunk",
                score: 1.45,
                rerank_score: 1.45,
                rank_before: 2,
                rank_after: 1,
                rank_delta: 1,
              },
            ],
            total_latency_ms: 6,
          }),
          { status: 200 }
        );
      }
      if (url === "/api/v1/admin/rag/books/10/chunks/rebuild" && method === "POST") {
        return new Response(
          JSON.stringify({
            book_id: 10,
            pages_processed: 3,
            parent_chunks: 4,
            child_chunks: 12,
            total_chunks: 16,
            bbox_linked_chunks: 3,
          }),
          { status: 200 }
        );
      }
      if (url === "/api/v1/admin/books/10" && method === "PATCH") {
        return new Response(JSON.stringify({ book: { id: 10, source_type: "supplement" } }), {
          status: 200,
        });
      }
      if (url === "/api/v1/admin/rag/benchmarks/run" && method === "POST") {
        return new Response(
          JSON.stringify({
            evaluated_cases: 1,
            top_k: 5,
            reranker_mode: "lexical_cross",
            baseline: { precision_at_k: 0.5, recall_at_k: 1.0, hit_rate_at_k: 1.0, mrr: 0.5 },
            reranked: { precision_at_k: 0.5, recall_at_k: 1.0, hit_rate_at_k: 1.0, mrr: 1.0 },
            delta: { precision_at_k: 0.0, recall_at_k: 0.0, hit_rate_at_k: 0.0, mrr: 0.5 },
            cases: [
              {
                case_id: 50,
                book_id: 10,
                book_title: "فیزیک یازدهم رسمی",
                question: "فرمول قانون اهم چیست؟",
                expected_pages: [2],
                baseline_pages: [1, 2],
                reranked_pages: [2, 1],
                baseline: { precision_at_k: 0.5, recall_at_k: 1.0, hit: 1.0, rr: 0.5 },
                reranked: { precision_at_k: 0.5, recall_at_k: 1.0, hit: 1.0, rr: 1.0 },
                delta_rr: 0.5,
              },
            ],
            ran_at: "2026-12-06T19:30:00Z",
          }),
          { status: 200 }
        );
      }
      return new Response(JSON.stringify({ detail: `unhandled ${method} ${url}` }), { status: 404 });
    });
  }

  it("loads real overview metrics and compares before/after rerank in Playground", async () => {
    installDefaultRoutes();
    render(<AdminRagControlPanel authHeaders={{ Authorization: "Bearer test" }} />);

    await waitFor(() => {
      expect(screen.getByText("1 / 2")).toBeTruthy();
      expect(screen.getByText("4 / 12")).toBeTruthy();
    });

    const input = screen.getByPlaceholderText(/فرمول قانون اهم/);
    fireEvent.change(input, { target: { value: "فرمول قانون اهم" } });
    fireEvent.click(screen.getByRole("button", { name: /اجرای مقایسه قبل و بعد Rerank/ }));

    await waitFor(() => {
      expect(screen.getByText("+1")).toBeTruthy();
      expect(screen.getByText(/bbox: 0\.15,0\.30/)).toBeTruthy();
      expect(screen.getByText(/متن کامل بخش والد قانون اهم/)).toBeTruthy();
    });
  });

  it("rebuilds chunks and updates book source_type in Chunks sub-tab", async () => {
    installDefaultRoutes();
    render(<AdminRagControlPanel authHeaders={{ Authorization: "Bearer test" }} />);
    await waitFor(() => expect(screen.getByText("1 / 2")).toBeTruthy());

    fireEvent.click(screen.getByRole("button", { name: /چانک‌ها و نوع منبع کتاب‌ها/ }));
    const rebuildButtons = await screen.findAllByRole("button", { name: /ساخت \/ بازسازی چانک/ });
    fireEvent.click(rebuildButtons[0]);

    await waitFor(() => {
      expect(screen.getByText(/4 والد، 12 فرزند \(3 لینک bbox\)/)).toBeTruthy();
    });

    const sourceSelect = screen.getByLabelText("نوع منبع فیزیک یازدهم رسمی");
    fireEvent.change(sourceSelect, { target: { value: "supplement" } });

    await waitFor(() => {
      expect(screen.getByText(/منبع کمک‌درسی.*تغییر یافت/)).toBeTruthy();
    });
  });

  it("runs Golden Benchmark and displays real Precision@k & MRR deltas", async () => {
    installDefaultRoutes();
    render(<AdminRagControlPanel authHeaders={{ Authorization: "Bearer test" }} />);
    await waitFor(() => expect(screen.getByText("1 / 2")).toBeTruthy());

    fireEvent.click(screen.getByRole("button", { name: /آزمون طلایی/ }));
    const runBtn = await screen.findByRole("button", { name: /اجرای آزمون طلایی/ });
    fireEvent.click(runBtn);

    await waitFor(() => {
      expect(screen.getByText(/نتیجهٔ واقعی آزمون طلایی/)).toBeTruthy();
      expect(screen.getByText("+50.0%")).toBeTruthy();
    });
  });

  it("labels supplementary sources distinctly in student citation chips (T6.3)", () => {
    const suppChip = sourceChip(
      {
        book_id: 11,
        book_title: "جزوه فیزیک",
        printed_page_number: 8,
        source_type: "supplement",
      },
      "fa"
    );
    const offChip = sourceChip(
      {
        book_id: 10,
        book_title: "فیزیک ۲",
        printed_page_number: 8,
        source_type: "official",
      },
      "fa"
    );
    expect(suppChip.label).toContain("کمک‌درسی");
    expect(sourceDetail({ book_title: "جزوه فیزیک", source_type: "supplement" }, "fa")).toContain(
      "منبع کمک‌درسی"
    );
    expect(offChip.label).not.toContain("کمک‌درسی");
  });
});
