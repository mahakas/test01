"use client";

import { useCallback, useEffect, useState } from "react";
import {
  ArrowDown,
  ArrowUp,
  BookOpen,
  FlaskConical,
  Layers,
  Minus,
  Play,
  Plus,
  RefreshCw,
  Search,
  Sparkles,
  Trash2,
} from "lucide-react";
import { detailToMessage, ensureCsrfToken } from "@/lib/apiClient";

type Props = {
  authHeaders: Record<string, string>;
  onUnauthorized?: () => void;
};

type RerankerMode = "off" | "lexical_cross" | "llm" | "http";
type SubTab = "playground" | "chunks" | "benchmarks";

type BookRagSummary = {
  id: number;
  title: string;
  grade_number: number | null;
  status: string;
  catalog_status: string;
  source_type: "official" | "supplement";
  source_label_fa: string;
  pages_count: number;
  parent_chunks: number;
  child_chunks: number;
  is_chunked: boolean;
};

type RagOverview = {
  summary: {
    total_books: number;
    chunked_books: number;
    official_books: number;
    supplement_books: number;
    parent_chunks: number;
    child_chunks: number;
    bbox_linked_chunks: number;
    benchmark_cases: number;
  };
  chunk_types: Record<string, number>;
  config: {
    chunk_max_chars: number;
    chunk_overlap_chars: number;
    reranker_mode: string;
    reranker_model: string;
    reranker_http_configured: boolean;
    official_weight: number;
    supplement_weight: number;
    embedding_model: string;
    embedding_dimension: number;
    vector_backend: string;
  };
  books: BookRagSummary[];
};

type ChunkItem = {
  id: number;
  book_id: number;
  parent_chunk_id: number | null;
  pdf_page_index: number;
  printed_page_number: number | null;
  chapter_number: number | null;
  chapter_title: string | null;
  chunk_level: "parent" | "child";
  chunk_type: string;
  chunk_index: number;
  heading_path: string | null;
  content_markdown: string;
  token_estimate: number;
  bbox: { x?: number; y?: number; w?: number; h?: number } | null;
  source_type: string;
};

type PlaygroundHit = {
  id: string;
  chunk_id: number | null;
  book_id: number;
  book_title: string;
  grade_number: number | null;
  pdf_page_index: number;
  printed_page_number: number | null;
  chapter_number: number | null;
  chapter_title: string | null;
  chunk_type: string;
  heading_path: string | null;
  content_markdown: string;
  parent_excerpt: string | null;
  bbox: { x?: number; y?: number; w?: number; h?: number } | null;
  source_type: "official" | "supplement";
  source_label_fa: string;
  source_weight?: number;
  granularity: string;
  score: number;
  rank?: number;
  rank_before?: number;
  rank_after?: number;
  rank_delta?: number;
  rerank_score?: number;
};

type PlaygroundResult = {
  query: string;
  book_ids: number[];
  top_k: number;
  total_candidates: number;
  coverage: {
    mode: string;
    chunked_book_ids: number[];
    page_fallback_book_ids: number[];
    fallback_to_pages: boolean;
  };
  reranker: {
    requested_mode: string;
    mode_used: string;
    fallback_used: boolean;
    fallback_reason: string | null;
    latency_ms: number;
    rank_changes: number;
  };
  source_distribution: { official: number; supplement: number };
  before_rerank: PlaygroundHit[];
  after_rerank: PlaygroundHit[];
  total_latency_ms: number;
};

type BenchmarkCase = {
  id: number;
  book_id: number;
  book_title: string | null;
  question: string;
  expected_page_indices: number[];
  expected_keywords: string[];
  notes: string | null;
  is_active: boolean;
};

type MetricBlock = {
  precision_at_k: number;
  recall_at_k: number;
  hit_rate_at_k: number;
  mrr: number;
};

type BenchmarkRunResult = {
  evaluated_cases: number;
  top_k: number;
  reranker_mode: string;
  baseline: MetricBlock;
  reranked: MetricBlock;
  delta: MetricBlock;
  cases: Array<{
    case_id: number;
    book_id: number;
    book_title: string;
    question: string;
    expected_pages: number[];
    baseline_pages: number[];
    reranked_pages: number[];
    baseline: { precision_at_k: number; recall_at_k: number; hit: number; rr: number };
    reranked: { precision_at_k: number; recall_at_k: number; hit: number; rr: number };
    delta_rr: number;
  }>;
  ran_at: string;
};

const CHUNK_TYPE_FA: Record<string, string> = {
  section: "بخش والد",
  text: "متن",
  formula: "فرمول",
  table: "جدول",
  exercise: "تمرین / مثال",
  figure: "شکل / نمودار",
  page: "صفحه کامل",
};

const RERANKER_MODE_FA: Record<RerankerMode, string> = {
  off: "خاموش (فقط پایه)",
  lexical_cross: "Cross-Score فارسی/LaTeX (داخلی)",
  llm: "LLM Reranker (مسیر rag_reranker)",
  http: "HTTP Cross-Encoder (bge-reranker-v2-m3)",
};

function fmtPct(v: number): string {
  return `${(v * 100).toFixed(1)}%`;
}

function fmtDelta(v: number): string {
  const pct = (v * 100).toFixed(1);
  if (v > 0) return `+${pct}%`;
  return `${pct}%`;
}

function parseIntCsv(raw: string): number[] {
  return Array.from(
    new Set(
      raw
        .replace(/[۰-۹]/g, (d) => String("۰۱۲۳۴۵۶۷۸۹".indexOf(d)))
        .split(/[,،\s]+/)
        .map((s) => Number.parseInt(s.trim(), 10))
        .filter((n) => Number.isFinite(n) && n >= 1)
    )
  ).sort((a, b) => a - b);
}

export default function AdminRagControlPanel({ authHeaders, onUnauthorized }: Props) {
  const [subTab, setSubTab] = useState<SubTab>("playground");
  const [overview, setOverview] = useState<RagOverview | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Playground state
  const [selectedBookIds, setSelectedBookIds] = useState<number[]>([]);
  const [queryText, setQueryText] = useState("");
  const [topK, setTopK] = useState(5);
  const [rerankerMode, setRerankerMode] = useState<RerankerMode>("lexical_cross");
  const [officialWeight, setOfficialWeight] = useState("1.0");
  const [supplementWeight, setSupplementWeight] = useState("0.72");
  const [includeUnapproved, setIncludeUnapproved] = useState(true);
  const [pgRunning, setPgRunning] = useState(false);
  const [pgResult, setPgResult] = useState<PlaygroundResult | null>(null);

  // Chunk management state
  const [rebuildingBookId, setRebuildingBookId] = useState<number | null>(null);
  const [updatingSourceBookId, setUpdatingSourceBookId] = useState<number | null>(null);
  const [inspectBookId, setInspectBookId] = useState<number | null>(null);
  const [chunkTypeFilter, setChunkTypeFilter] = useState<string>("");
  const [chunkLevelFilter, setChunkLevelFilter] = useState<string>("");
  const [chunksLoading, setChunksLoading] = useState(false);
  const [chunks, setChunks] = useState<ChunkItem[]>([]);
  const [chunksTotal, setChunksTotal] = useState(0);

  // Benchmark state
  const [benchmarks, setBenchmarks] = useState<BenchmarkCase[]>([]);
  const [benchBookId, setBenchBookId] = useState<string>("");
  const [benchQuestion, setBenchQuestion] = useState("");
  const [benchPages, setBenchPages] = useState("");
  const [benchKeywords, setBenchKeywords] = useState("");
  const [benchNotes, setBenchNotes] = useState("");
  const [benchSaving, setBenchSaving] = useState(false);
  const [benchRunning, setBenchRunning] = useState(false);
  const [benchResult, setBenchResult] = useState<BenchmarkRunResult | null>(null);

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [ovRes, bmRes] = await Promise.all([
        fetch("/api/v1/admin/rag/overview", { headers: authHeaders }),
        fetch("/api/v1/admin/rag/benchmarks", { headers: authHeaders }),
      ]);
      if (ovRes.status === 401 || ovRes.status === 403 || bmRes.status === 401 || bmRes.status === 403) {
        onUnauthorized?.();
        return;
      }
      if (!ovRes.ok) {
        const errBody = await ovRes.json().catch(() => null);
        throw new Error(detailToMessage(errBody?.detail, "بارگذاری نمای کلی RAG ناموفق بود."));
      }
      const ovData = (await ovRes.json()) as RagOverview;
      setOverview(ovData);
      setOfficialWeight(String(ovData.config.official_weight));
      setSupplementWeight(String(ovData.config.supplement_weight));
      setSelectedBookIds((prev) => {
        if (prev.length > 0) return prev.filter((id) => ovData.books.some((b) => b.id === id));
        return ovData.books.length > 0 ? [ovData.books[0].id] : [];
      });
      setBenchBookId((prev) => prev || (ovData.books[0] ? String(ovData.books[0].id) : ""));

      if (bmRes.ok) {
        const bmData = (await bmRes.json()) as { items?: BenchmarkCase[] };
        setBenchmarks(bmData.items ?? []);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "خطا در دریافت وضعیت RAG");
    } finally {
      setLoading(false);
    }
  }, [authHeaders, onUnauthorized]);

  useEffect(() => {
    let active = true;
    (async () => {
      if (!active) return;
      await loadAll();
    })();
    return () => {
      active = false;
    };
  }, [loadAll]);

  const mutateHeaders = useCallback(async (): Promise<Record<string, string>> => {
    const csrf = await ensureCsrfToken();
    return {
      "Content-Type": "application/json",
      ...authHeaders,
      ...(csrf ? { "X-CSRF-Token": csrf } : {}),
    };
  }, [authHeaders]);

  const toggleBookSelection = (bookId: number) => {
    setSelectedBookIds((prev) =>
      prev.includes(bookId) ? prev.filter((id) => id !== bookId) : [...prev, bookId]
    );
  };

  const handleRunPlayground = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!queryText.trim() || selectedBookIds.length === 0) {
      setError("متن پرسش و حداقل یک کتاب را انتخاب کنید.");
      return;
    }
    setPgRunning(true);
    setError(null);
    setNotice(null);
    try {
      const headers = await mutateHeaders();
      const res = await fetch("/api/v1/admin/rag/playground", {
        method: "POST",
        headers,
        body: JSON.stringify({
          query: queryText.trim(),
          book_ids: selectedBookIds,
          top_k: topK,
          reranker_mode: rerankerMode,
          include_unapproved: includeUnapproved,
          official_weight: Number.parseFloat(officialWeight) || 1.0,
          supplement_weight: Number.parseFloat(supplementWeight) || 0.72,
        }),
      });
      if (res.status === 401 || res.status === 403) {
        onUnauthorized?.();
        return;
      }
      const data = await res.json().catch(() => null);
      if (!res.ok) {
        throw new Error(detailToMessage(data?.detail, "اجرای Playground ناموفق بود."));
      }
      setPgResult(data as PlaygroundResult);
    } catch (err) {
      setError(err instanceof Error ? err.message : "خطا در اجرای Query Playground");
    } finally {
      setPgRunning(false);
    }
  };

  const loadChunks = useCallback(
    async (bookId: number, level: string, ctype: string) => {
      setInspectBookId(bookId);
      setChunksLoading(true);
      setError(null);
      try {
        const params = new URLSearchParams({ limit: "100" });
        if (level) params.set("chunk_level", level);
        if (ctype) params.set("chunk_type", ctype);
        const res = await fetch(`/api/v1/admin/rag/books/${bookId}/chunks?${params.toString()}`, {
          headers: authHeaders,
        });
        if (res.status === 401 || res.status === 403) {
          onUnauthorized?.();
          return;
        }
        const data = await res.json().catch(() => null);
        if (!res.ok) {
          throw new Error(detailToMessage(data?.detail, "دریافت چانک‌ها ناموفق بود."));
        }
        setChunks((data?.items as ChunkItem[]) ?? []);
        setChunksTotal(Number(data?.total ?? 0));
      } catch (err) {
        setError(err instanceof Error ? err.message : "خطا در دریافت چانک‌ها");
      } finally {
        setChunksLoading(false);
      }
    },
    [authHeaders, onUnauthorized]
  );

  const handleRebuildChunks = async (book: BookRagSummary) => {
    setRebuildingBookId(book.id);
    setError(null);
    setNotice(null);
    try {
      const headers = await mutateHeaders();
      const res = await fetch(`/api/v1/admin/rag/books/${book.id}/chunks/rebuild`, {
        method: "POST",
        headers,
        body: JSON.stringify({}),
      });
      if (res.status === 401 || res.status === 403) {
        onUnauthorized?.();
        return;
      }
      const data = await res.json().catch(() => null);
      if (!res.ok) {
        throw new Error(detailToMessage(data?.detail, "بازسازی چانک‌ها ناموفق بود."));
      }
      setNotice(
        `چانک‌های «${book.title}» بازسازی شد: ${data.parent_chunks} والد، ${data.child_chunks} فرزند (${data.bbox_linked_chunks} لینک bbox).`
      );
      await loadAll();
      if (inspectBookId === book.id) {
        await loadChunks(book.id, chunkLevelFilter, chunkTypeFilter);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "خطا در بازسازی چانک‌ها");
    } finally {
      setRebuildingBookId(null);
    }
  };

  const handleUpdateSourceType = async (
    book: BookRagSummary,
    nextType: "official" | "supplement"
  ) => {
    setUpdatingSourceBookId(book.id);
    setError(null);
    setNotice(null);
    try {
      const headers = await mutateHeaders();
      const res = await fetch(`/api/v1/admin/books/${book.id}`, {
        method: "PATCH",
        headers,
        body: JSON.stringify({ source_type: nextType }),
      });
      if (res.status === 401 || res.status === 403) {
        onUnauthorized?.();
        return;
      }
      const data = await res.json().catch(() => null);
      if (!res.ok) {
        throw new Error(detailToMessage(data?.detail, "تغییر نوع منبع ناموفق بود."));
      }
      setNotice(
        `نوع منبع «${book.title}» به «${nextType === "supplement" ? "منبع کمک‌درسی" : "منبع رسمی درسی"}» تغییر یافت.`
      );
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "خطا در تغییر نوع منبع");
    } finally {
      setUpdatingSourceBookId(null);
    }
  };

  const handleAddBenchmark = async (e: React.FormEvent) => {
    e.preventDefault();
    const bid = Number.parseInt(benchBookId, 10);
    const pages = parseIntCsv(benchPages);
    if (!Number.isFinite(bid) || !benchQuestion.trim() || pages.length === 0) {
      setError("کتاب، متن سؤال و حداقل یک شماره صفحهٔ PDF معتبر وارد کنید.");
      return;
    }
    setBenchSaving(true);
    setError(null);
    setNotice(null);
    try {
      const headers = await mutateHeaders();
      const res = await fetch("/api/v1/admin/rag/benchmarks", {
        method: "POST",
        headers,
        body: JSON.stringify({
          book_id: bid,
          question: benchQuestion.trim(),
          expected_page_indices: pages,
          expected_keywords: benchKeywords
            .split(/[,،]+/)
            .map((s) => s.trim())
            .filter(Boolean),
          notes: benchNotes.trim() || null,
        }),
      });
      if (res.status === 401 || res.status === 403) {
        onUnauthorized?.();
        return;
      }
      const data = await res.json().catch(() => null);
      if (!res.ok) {
        throw new Error(detailToMessage(data?.detail, "ثبت مورد تست طلایی ناموفق بود."));
      }
      setBenchQuestion("");
      setBenchPages("");
      setBenchKeywords("");
      setBenchNotes("");
      setNotice("سؤال تست طلایی با موفقیت ثبت شد.");
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "خطا در ثبت تست طلایی");
    } finally {
      setBenchSaving(false);
    }
  };

  const handleDeleteBenchmark = async (caseId: number) => {
    setError(null);
    try {
      const headers = await mutateHeaders();
      const res = await fetch(`/api/v1/admin/rag/benchmarks/${caseId}`, {
        method: "DELETE",
        headers,
      });
      if (!res.ok) {
        const data = await res.json().catch(() => null);
        throw new Error(detailToMessage(data?.detail, "حذف مورد تست ناموفق بود."));
      }
      setBenchmarks((prev) => prev.filter((item) => item.id !== caseId));
      setNotice("مورد تست طلایی حذف شد.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "خطا در حذف تست طلایی");
    }
  };

  const handleRunBenchmark = async (scopeBookId: number | null) => {
    setBenchRunning(true);
    setError(null);
    setNotice(null);
    try {
      const headers = await mutateHeaders();
      const res = await fetch("/api/v1/admin/rag/benchmarks/run", {
        method: "POST",
        headers,
        body: JSON.stringify({
          book_id: scopeBookId,
          top_k: topK,
          reranker_mode: rerankerMode,
          include_unapproved: includeUnapproved,
        }),
      });
      if (res.status === 401 || res.status === 403) {
        onUnauthorized?.();
        return;
      }
      const data = await res.json().catch(() => null);
      if (!res.ok) {
        throw new Error(detailToMessage(data?.detail, "اجرای آزمون طلایی ناموفق بود."));
      }
      setBenchResult(data as BenchmarkRunResult);
    } catch (err) {
      setError(err instanceof Error ? err.message : "خطا در اجرای آزمون طلایی");
    } finally {
      setBenchRunning(false);
    }
  };

  const renderHitCard = (hit: PlaygroundHit, showDelta: boolean) => {
    const delta = hit.rank_delta ?? 0;
    const isSupp = hit.source_type === "supplement";
    return (
      <div
        key={`${showDelta ? "after" : "before"}-${hit.id}`}
        className="rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 p-3 space-y-2 text-xs"
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="inline-flex items-center justify-center rounded-md bg-slate-900 text-white dark:bg-slate-100 dark:text-slate-900 px-2 py-0.5 font-bold">
              #{showDelta ? hit.rank_after : hit.rank}
            </span>
            {showDelta && (
              <span
                className={`inline-flex items-center gap-0.5 rounded-md px-1.5 py-0.5 font-semibold ${
                  delta > 0
                    ? "bg-emerald-100 text-emerald-800 dark:bg-emerald-950/60 dark:text-emerald-300"
                    : delta < 0
                    ? "bg-amber-100 text-amber-800 dark:bg-amber-950/60 dark:text-amber-300"
                    : "bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-300"
                }`}
              >
                {delta > 0 ? <ArrowUp size={12} /> : delta < 0 ? <ArrowDown size={12} /> : <Minus size={12} />}
                {delta > 0 ? `+${delta}` : delta < 0 ? String(delta) : "ثابت"}
              </span>
            )}
            <span
              className={`rounded-full px-2 py-0.5 font-medium ${
                isSupp
                  ? "bg-amber-100 text-amber-900 dark:bg-amber-950/60 dark:text-amber-200"
                  : "bg-sky-100 text-sky-900 dark:bg-sky-950/60 dark:text-sky-200"
              }`}
            >
              {hit.source_label_fa}
            </span>
            <span className="rounded-full bg-indigo-50 text-indigo-800 dark:bg-indigo-950/50 dark:text-indigo-200 px-2 py-0.5">
              {CHUNK_TYPE_FA[hit.chunk_type] ?? hit.chunk_type}
            </span>
          </div>
          <span className="font-mono text-[11px] text-slate-600 dark:text-slate-400">
            امتیاز: {(showDelta ? hit.rerank_score ?? hit.score : hit.score).toFixed(4)}
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-[11px] text-slate-600 dark:text-slate-400">
          <strong className="text-slate-800 dark:text-slate-200">{hit.book_title}</strong>
          <span>· صفحه PDF {hit.pdf_page_index}</span>
          {hit.printed_page_number != null && <span>(چاپی {hit.printed_page_number})</span>}
          {hit.heading_path && <span>· {hit.heading_path}</span>}
          {hit.bbox && (
            <span className="rounded bg-emerald-50 dark:bg-emerald-950/40 px-1.5 py-0.5 font-mono text-[10px] text-emerald-700 dark:text-emerald-300">
              bbox: {hit.bbox.x?.toFixed?.(2) ?? 0},{hit.bbox.y?.toFixed?.(2) ?? 0}
            </span>
          )}
        </div>

        <p className="whitespace-pre-wrap leading-relaxed text-slate-800 dark:text-slate-100 line-clamp-4">
          {hit.content_markdown}
        </p>

        {hit.parent_excerpt && (
          <details className="text-[11px] text-slate-600 dark:text-slate-400">
            <summary className="cursor-pointer select-none font-medium text-indigo-700 dark:text-indigo-300">
              نمایش بافت بخش والد (Parent Chunk)
            </summary>
            <p className="mt-1 rounded-lg bg-slate-50 dark:bg-slate-800/70 p-2 whitespace-pre-wrap leading-relaxed">
              {hit.parent_excerpt}
            </p>
          </details>
        )}
      </div>
    );
  };

  return (
    <div className="space-y-5" dir="rtl">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 p-4">
        <div>
          <h2 className="flex items-center gap-2 text-lg font-bold text-slate-900 dark:text-slate-100">
            <Sparkles size={20} className="text-indigo-600" />
            مرکز کنترل RAG (Parent-Child، Reranker و آزمون طلایی)
          </h2>
          <p className="mt-0.5 text-xs text-slate-600 dark:text-slate-400">
            چانک‌سازی ساختارمند همهٔ کتاب‌ها (حفظ فرمول، جدول و تمرین + اتصال bbox)، وزن‌دهی منبع رسمی در برابر کمک‌درسی، و مقایسهٔ زنده قبل/بعد Rerank.
          </p>
        </div>
        <button
          type="button"
          onClick={() => void loadAll()}
          disabled={loading}
          className="inline-flex items-center gap-1.5 rounded-xl border border-slate-300 dark:border-slate-600 px-3 py-1.5 text-xs font-medium text-slate-700 dark:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800 disabled:opacity-50"
        >
          <RefreshCw size={14} className={loading ? "animate-spin" : ""} />
          به‌روزرسانی
        </button>
      </div>

      {error && (
        <div
          role="alert"
          className="rounded-xl border border-rose-300 bg-rose-50 dark:bg-rose-950/40 px-4 py-2.5 text-xs text-rose-800 dark:text-rose-200"
        >
          {error}
        </div>
      )}

      {notice && (
        <div className="rounded-xl border border-emerald-300 bg-emerald-50 dark:bg-emerald-950/40 px-4 py-2.5 text-xs text-emerald-800 dark:text-emerald-200">
          {notice}
        </div>
      )}

      {overview && (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          <div className="rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 p-3">
            <div className="text-[11px] text-slate-500">پوشش چانک‌سازی کتاب‌ها</div>
            <div className="mt-1 text-xl font-bold text-slate-900 dark:text-slate-100">
              {overview.summary.chunked_books} / {overview.summary.total_books}
            </div>
            <div className="mt-0.5 text-[11px] text-slate-500">
              رسمی: {overview.summary.official_books} · کمک‌درسی: {overview.summary.supplement_books}
            </div>
          </div>
          <div className="rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 p-3">
            <div className="text-[11px] text-slate-500">چانک‌های والد / فرزند</div>
            <div className="mt-1 text-xl font-bold text-slate-900 dark:text-slate-100">
              {overview.summary.parent_chunks} / {overview.summary.child_chunks}
            </div>
            <div className="mt-0.5 text-[11px] text-slate-500">
              دارای لینک bbox: {overview.summary.bbox_linked_chunks}
            </div>
          </div>
          <div className="rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 p-3">
            <div className="text-[11px] text-slate-500">Reranker و وزن‌دهی</div>
            <div className="mt-1 text-sm font-bold text-slate-900 dark:text-slate-100">
              {overview.config.reranker_mode}
            </div>
            <div className="mt-0.5 text-[11px] text-slate-500">
              رسمی {overview.config.official_weight} · کمک‌درسی {overview.config.supplement_weight}
            </div>
          </div>
          <div className="rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 p-3">
            <div className="text-[11px] text-slate-500">موارد آزمون طلایی</div>
            <div className="mt-1 text-xl font-bold text-slate-900 dark:text-slate-100">
              {overview.summary.benchmark_cases}
            </div>
            <div className="mt-0.5 text-[11px] text-slate-500">
              {overview.config.vector_backend} · {overview.config.embedding_model}
            </div>
          </div>
        </div>
      )}

      {/* Sub-navigation */}
      <div className="flex flex-wrap gap-2 border-b border-slate-200 dark:border-slate-700 pb-2">
        <button
          type="button"
          onClick={() => setSubTab("playground")}
          className={`inline-flex items-center gap-1.5 rounded-xl px-3.5 py-2 text-xs font-semibold ${
            subTab === "playground"
              ? "bg-indigo-600 text-white"
              : "bg-slate-100 text-slate-700 dark:bg-slate-800 dark:text-slate-200"
          }`}
        >
          <Search size={14} />
          Query Playground عمومی
        </button>
        <button
          type="button"
          onClick={() => setSubTab("chunks")}
          className={`inline-flex items-center gap-1.5 rounded-xl px-3.5 py-2 text-xs font-semibold ${
            subTab === "chunks"
              ? "bg-indigo-600 text-white"
              : "bg-slate-100 text-slate-700 dark:bg-slate-800 dark:text-slate-200"
          }`}
        >
          <Layers size={14} />
          چانک‌ها و نوع منبع کتاب‌ها
        </button>
        <button
          type="button"
          onClick={() => setSubTab("benchmarks")}
          className={`inline-flex items-center gap-1.5 rounded-xl px-3.5 py-2 text-xs font-semibold ${
            subTab === "benchmarks"
              ? "bg-indigo-600 text-white"
              : "bg-slate-100 text-slate-700 dark:bg-slate-800 dark:text-slate-200"
          }`}
        >
          <FlaskConical size={14} />
          آزمون طلایی (Precision@k / MRR)
        </button>
      </div>

      {/* TAB 1: Universal Query Playground */}
      {subTab === "playground" && (
        <div className="space-y-4">
          <form
            onSubmit={handleRunPlayground}
            className="rounded-2xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 p-4 space-y-4"
          >
            <div>
              <label className="block text-xs font-semibold text-slate-700 dark:text-slate-200 mb-2">
                انتخاب کتاب(های) هدف (ایزوله‌سازی سخت میان‌کتابی):
              </label>
              {overview && overview.books.length > 0 ? (
                <div className="flex flex-wrap gap-2">
                  {overview.books.map((book) => {
                    const active = selectedBookIds.includes(book.id);
                    return (
                      <button
                        key={book.id}
                        type="button"
                        onClick={() => toggleBookSelection(book.id)}
                        className={`inline-flex items-center gap-1.5 rounded-xl border px-3 py-1.5 text-xs transition ${
                          active
                            ? "border-indigo-600 bg-indigo-50 text-indigo-900 dark:bg-indigo-950/60 dark:text-indigo-200 font-semibold"
                            : "border-slate-200 dark:border-slate-700 text-slate-600 dark:text-slate-300"
                        }`}
                      >
                        <BookOpen size={13} />
                        <span>{book.title}</span>
                        {book.grade_number != null && (
                          <span className="text-[10px] opacity-75">پایه {book.grade_number}</span>
                        )}
                        <span
                          className={`rounded px-1 py-0.2 text-[10px] ${
                            book.source_type === "supplement"
                              ? "bg-amber-200/70 text-amber-900"
                              : "bg-sky-200/70 text-sky-900"
                          }`}
                        >
                          {book.source_type === "supplement" ? "کمک‌درسی" : "رسمی"}
                        </span>
                      </button>
                    );
                  })}
                </div>
              ) : (
                <p className="text-xs text-slate-500">
                  {loading ? "در حال بارگذاری کتاب‌ها..." : "هیچ کتابی در سامانه ثبت نشده است."}
                </p>
              )}
            </div>

            <div className="grid gap-3 md:grid-cols-4">
              <div className="md:col-span-2">
                <label className="block text-xs font-medium text-slate-700 dark:text-slate-200 mb-1">
                  پرسش آزمایشی
                </label>
                <input
                  type="text"
                  value={queryText}
                  onChange={(e) => setQueryText(e.target.value)}
                  placeholder="مثلاً: فرمول قانون اهم و مقاومت ویژه مس چیست؟"
                  className="w-full rounded-xl border border-slate-300 dark:border-slate-600 bg-white dark:bg-slate-950 px-3 py-2 text-xs"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-700 dark:text-slate-200 mb-1">
                  حالت Reranker
                </label>
                <select
                  value={rerankerMode}
                  onChange={(e) => setRerankerMode(e.target.value as RerankerMode)}
                  className="w-full rounded-xl border border-slate-300 dark:border-slate-600 bg-white dark:bg-slate-950 px-2.5 py-2 text-xs"
                >
                  {(Object.keys(RERANKER_MODE_FA) as RerankerMode[]).map((m) => (
                    <option key={m} value={m}>
                      {RERANKER_MODE_FA[m]}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-700 dark:text-slate-200 mb-1">
                  تعداد نتیجه (Top-K)
                </label>
                <input
                  type="number"
                  min={1}
                  max={20}
                  value={topK}
                  onChange={(e) => setTopK(Math.max(1, Math.min(20, Number(e.target.value) || 5)))}
                  className="w-full rounded-xl border border-slate-300 dark:border-slate-600 bg-white dark:bg-slate-950 px-3 py-2 text-xs"
                />
              </div>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex flex-wrap items-center gap-3 text-xs">
                <label className="inline-flex items-center gap-1.5">
                  <span className="text-slate-600 dark:text-slate-400">وزن رسمی:</span>
                  <input
                    type="number"
                    step="0.01"
                    min="0.1"
                    max="5"
                    value={officialWeight}
                    onChange={(e) => setOfficialWeight(e.target.value)}
                    className="w-16 rounded-lg border border-slate-300 dark:border-slate-600 bg-white dark:bg-slate-950 px-2 py-1 text-xs"
                  />
                </label>
                <label className="inline-flex items-center gap-1.5">
                  <span className="text-slate-600 dark:text-slate-400">وزن کمک‌درسی:</span>
                  <input
                    type="number"
                    step="0.01"
                    min="0.1"
                    max="5"
                    value={supplementWeight}
                    onChange={(e) => setSupplementWeight(e.target.value)}
                    className="w-16 rounded-lg border border-slate-300 dark:border-slate-600 bg-white dark:bg-slate-950 px-2 py-1 text-xs"
                  />
                </label>
                <label className="inline-flex items-center gap-1.5 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={includeUnapproved}
                    onChange={(e) => setIncludeUnapproved(e.target.checked)}
                  />
                  <span>شامل صفحه‌های پیش‌نویس / در انتظار QA</span>
                </label>
              </div>
              <button
                type="submit"
                disabled={pgRunning || selectedBookIds.length === 0}
                className="inline-flex items-center gap-1.5 rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-700 disabled:opacity-50"
              >
                <Play size={14} />
                {pgRunning ? "در حال بازیابی..." : "اجرای مقایسه قبل و بعد Rerank"}
              </button>
            </div>
          </form>

          {pgResult && (
            <div className="space-y-3">
              <div className="flex flex-wrap items-center gap-3 rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800/60 px-4 py-2.5 text-xs">
                <span>
                  کاندیداها: <b>{pgResult.total_candidates}</b>
                </span>
                <span>
                  حالت پوشش: <b>{pgResult.coverage.mode}</b>
                </span>
                <span>
                  Reranker استفاده‌شده: <b>{pgResult.reranker.mode_used}</b>
                </span>
                <span>
                  تغییر رتبه‌ها: <b>{pgResult.reranker.rank_changes}</b>
                </span>
                <span>
                  منبع رسمی/کمک‌درسی: <b>{pgResult.source_distribution.official}</b> /{" "}
                  <b>{pgResult.source_distribution.supplement}</b>
                </span>
                <span>
                  زمان کل: <b>{pgResult.total_latency_ms}ms</b>
                </span>
              </div>

              {pgResult.coverage.fallback_to_pages && (
                <div className="rounded-xl border border-amber-300 bg-amber-50 dark:bg-amber-950/40 px-4 py-2 text-xs text-amber-900 dark:text-amber-200">
                  برخی کتاب‌های انتخاب‌شده هنوز چانک‌سازی نشده‌اند (fallback صادقانه به متن صفحه). از تب «چانک‌ها و نوع منبع» چانک‌های Parent-Child را بسازید.
                </div>
              )}

              {pgResult.reranker.fallback_used && pgResult.reranker.fallback_reason && (
                <div className="rounded-xl border border-amber-300 bg-amber-50 dark:bg-amber-950/40 px-4 py-2 text-xs text-amber-900 dark:text-amber-200">
                  {pgResult.reranker.fallback_reason}
                </div>
              )}

              <div className="grid gap-4 lg:grid-cols-2">
                <div className="space-y-2">
                  <h3 className="text-xs font-bold text-slate-700 dark:text-slate-200">
                    قبل از Rerank (Baseline + وزن منبع)
                  </h3>
                  {pgResult.before_rerank.length === 0 ? (
                    <p className="rounded-xl border border-dashed p-4 text-xs text-slate-500">
                      نتیجه‌ای یافت نشد.
                    </p>
                  ) : (
                    pgResult.before_rerank.map((hit) => renderHitCard(hit, false))
                  )}
                </div>
                <div className="space-y-2">
                  <h3 className="text-xs font-bold text-indigo-700 dark:text-indigo-300">
                    بعد از Rerank ({pgResult.reranker.mode_used})
                  </h3>
                  {pgResult.after_rerank.length === 0 ? (
                    <p className="rounded-xl border border-dashed p-4 text-xs text-slate-500">
                      نتیجه‌ای یافت نشد.
                    </p>
                  ) : (
                    pgResult.after_rerank.map((hit) => renderHitCard(hit, true))
                  )}
                </div>
              </div>
            </div>
          )}
        </div>
      )}

      {/* TAB 2: Chunk Coverage & Source Type Management */}
      {subTab === "chunks" && (
        <div className="space-y-4">
          {overview && Object.keys(overview.chunk_types).length > 0 && (
            <div className="flex flex-wrap gap-2 text-xs">
              {Object.entries(overview.chunk_types).map(([k, v]) => (
                <span
                  key={k}
                  className="rounded-full border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 px-3 py-1"
                >
                  {CHUNK_TYPE_FA[k] ?? k}: <b>{v}</b>
                </span>
              ))}
            </div>
          )}

          <div className="overflow-x-auto rounded-2xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900">
            <table className="w-full text-right text-xs">
              <thead className="bg-slate-50 dark:bg-slate-800/70 text-slate-600 dark:text-slate-300">
                <tr>
                  <th className="px-3 py-2.5">کتاب</th>
                  <th className="px-3 py-2.5">پایه</th>
                  <th className="px-3 py-2.5">نوع منبع (وزن‌دهی)</th>
                  <th className="px-3 py-2.5">صفحات</th>
                  <th className="px-3 py-2.5">والد / فرزند</th>
                  <th className="px-3 py-2.5">عملیات</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                {(overview?.books ?? []).map((book) => (
                  <tr key={book.id}>
                    <td className="px-3 py-2.5 font-medium text-slate-900 dark:text-slate-100">
                      {book.title}
                    </td>
                    <td className="px-3 py-2.5">{book.grade_number ?? "—"}</td>
                    <td className="px-3 py-2.5">
                      <select
                        aria-label={`نوع منبع ${book.title}`}
                        value={book.source_type}
                        disabled={updatingSourceBookId === book.id}
                        onChange={(e) =>
                          void handleUpdateSourceType(
                            book,
                            e.target.value as "official" | "supplement"
                          )
                        }
                        className="rounded-lg border border-slate-300 dark:border-slate-600 bg-white dark:bg-slate-950 px-2 py-1 text-xs"
                      >
                        <option value="official">منبع رسمی درسی</option>
                        <option value="supplement">منبع کمک‌درسی</option>
                      </select>
                    </td>
                    <td className="px-3 py-2.5">{book.pages_count}</td>
                    <td className="px-3 py-2.5 font-mono">
                      {book.parent_chunks} / {book.child_chunks}
                    </td>
                    <td className="px-3 py-2.5 flex flex-wrap gap-1.5">
                      <button
                        type="button"
                        disabled={rebuildingBookId === book.id}
                        onClick={() => void handleRebuildChunks(book)}
                        className="rounded-lg bg-indigo-600 px-2.5 py-1 text-[11px] font-medium text-white hover:bg-indigo-700 disabled:opacity-50"
                      >
                        {rebuildingBookId === book.id ? "در حال ساخت..." : "ساخت / بازسازی چانک"}
                      </button>
                      <button
                        type="button"
                        onClick={() => void loadChunks(book.id, chunkLevelFilter, chunkTypeFilter)}
                        className="rounded-lg border border-slate-300 dark:border-slate-600 px-2.5 py-1 text-[11px]"
                      >
                        مشاهده چانک‌ها
                      </button>
                    </td>
                  </tr>
                ))}
                {(overview?.books ?? []).length === 0 && (
                  <tr>
                    <td colSpan={6} className="px-3 py-6 text-center text-slate-500">
                      کتابی یافت نشد.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>

          {inspectBookId !== null && (
            <div className="rounded-2xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 p-4 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 className="text-xs font-bold">
                  بازرس چانک‌های کتاب #{inspectBookId} (کل مطابق فیلتر: {chunksTotal})
                </h3>
                <div className="flex flex-wrap gap-2 text-xs">
                  <select
                    value={chunkLevelFilter}
                    onChange={(e) => {
                      const val = e.target.value;
                      setChunkLevelFilter(val);
                      void loadChunks(inspectBookId, val, chunkTypeFilter);
                    }}
                    className="rounded-lg border border-slate-300 dark:border-slate-600 bg-white dark:bg-slate-950 px-2 py-1 text-xs"
                  >
                    <option value="">همه سطوح</option>
                    <option value="parent">فقط والد (parent)</option>
                    <option value="child">فقط فرزند (child)</option>
                  </select>
                  <select
                    value={chunkTypeFilter}
                    onChange={(e) => {
                      const val = e.target.value;
                      setChunkTypeFilter(val);
                      void loadChunks(inspectBookId, chunkLevelFilter, val);
                    }}
                    className="rounded-lg border border-slate-300 dark:border-slate-600 bg-white dark:bg-slate-950 px-2 py-1 text-xs"
                  >
                    <option value="">همه انواع</option>
                    <option value="section">بخش والد</option>
                    <option value="text">متن</option>
                    <option value="formula">فرمول</option>
                    <option value="table">جدول</option>
                    <option value="exercise">تمرین / مثال</option>
                    <option value="figure">شکل / نمودار</option>
                  </select>
                </div>
              </div>
              {chunksLoading ? (
                <p className="text-xs text-slate-500">در حال بارگذاری چانک‌ها...</p>
              ) : chunks.length === 0 ? (
                <p className="text-xs text-slate-500">چانکی برای این فیلتر ثبت نشده است.</p>
              ) : (
                <div className="space-y-2 max-h-96 overflow-y-auto">
                  {chunks.map((ch) => (
                    <div
                      key={ch.id}
                      className="rounded-xl border border-slate-200 dark:border-slate-700 p-2.5 text-xs space-y-1"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-500">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span className="rounded bg-slate-200 dark:bg-slate-800 px-1.5 py-0.5 font-mono">
                            {ch.chunk_level}
                          </span>
                          <span className="rounded bg-indigo-50 dark:bg-indigo-950/60 px-1.5 py-0.5 text-indigo-700 dark:text-indigo-200">
                            {CHUNK_TYPE_FA[ch.chunk_type] ?? ch.chunk_type}
                          </span>
                          <span>صفحه PDF {ch.pdf_page_index}</span>
                          {ch.heading_path && <span>· {ch.heading_path}</span>}
                        </div>
                        <span className="font-mono">~{ch.token_estimate} توکن</span>
                      </div>
                      <p className="whitespace-pre-wrap text-slate-800 dark:text-slate-100 line-clamp-3">
                        {ch.content_markdown}
                      </p>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>
      )}

      {/* TAB 3: Golden Benchmark Suite */}
      {subTab === "benchmarks" && (
        <div className="space-y-4">
          <form
            onSubmit={handleAddBenchmark}
            className="rounded-2xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 p-4 space-y-3"
          >
            <h3 className="text-xs font-bold text-slate-900 dark:text-slate-100">
              افزودن سؤال جدید به مجموعه آزمون طلایی
            </h3>
            <div className="grid gap-3 md:grid-cols-3">
              <div>
                <label className="block text-[11px] mb-1">کتاب</label>
                <select
                  value={benchBookId}
                  onChange={(e) => setBenchBookId(e.target.value)}
                  className="w-full rounded-xl border border-slate-300 dark:border-slate-600 bg-white dark:bg-slate-950 px-2.5 py-2 text-xs"
                >
                  {(overview?.books ?? []).map((b) => (
                    <option key={b.id} value={String(b.id)}>
                      {b.title}
                    </option>
                  ))}
                </select>
              </div>
              <div className="md:col-span-2">
                <label className="block text-[11px] mb-1">متن سؤال</label>
                <input
                  type="text"
                  value={benchQuestion}
                  onChange={(e) => setBenchQuestion(e.target.value)}
                  placeholder="مثلاً: رابطه قانون اهم چیست؟"
                  className="w-full rounded-xl border border-slate-300 dark:border-slate-600 bg-white dark:bg-slate-950 px-3 py-2 text-xs"
                />
              </div>
              <div>
                <label className="block text-[11px] mb-1">
                  صفحه‌های PDF مورد انتظار (با ویرگول)
                </label>
                <input
                  type="text"
                  value={benchPages}
                  onChange={(e) => setBenchPages(e.target.value)}
                  placeholder="مثلاً: 2, 5"
                  className="w-full rounded-xl border border-slate-300 dark:border-slate-600 bg-white dark:bg-slate-950 px-3 py-2 text-xs"
                />
              </div>
              <div>
                <label className="block text-[11px] mb-1">کلیدواژه‌ها (اختیاری)</label>
                <input
                  type="text"
                  value={benchKeywords}
                  onChange={(e) => setBenchKeywords(e.target.value)}
                  placeholder="اهم، مقاومت"
                  className="w-full rounded-xl border border-slate-300 dark:border-slate-600 bg-white dark:bg-slate-950 px-3 py-2 text-xs"
                />
              </div>
              <div>
                <label className="block text-[11px] mb-1">یادداشت (اختیاری)</label>
                <input
                  type="text"
                  value={benchNotes}
                  onChange={(e) => setBenchNotes(e.target.value)}
                  placeholder="فصل ۲"
                  className="w-full rounded-xl border border-slate-300 dark:border-slate-600 bg-white dark:bg-slate-950 px-3 py-2 text-xs"
                />
              </div>
            </div>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <button
                type="submit"
                disabled={benchSaving}
                className="inline-flex items-center gap-1.5 rounded-xl bg-slate-900 dark:bg-slate-100 text-white dark:text-slate-900 px-3.5 py-2 text-xs font-semibold disabled:opacity-50"
              >
                <Plus size={14} />
                {benchSaving ? "در حال ذخیره..." : "ثبت سؤال طلایی"}
              </button>
              <button
                type="button"
                disabled={benchRunning || benchmarks.length === 0}
                onClick={() => void handleRunBenchmark(null)}
                className="inline-flex items-center gap-1.5 rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-700 disabled:opacity-50"
              >
                <Play size={14} />
                {benchRunning ? "در حال ارزیابی..." : "اجرای آزمون طلایی (همه کتاب‌ها)"}
              </button>
            </div>
          </form>

          {benchResult && (
            <div className="rounded-2xl border border-indigo-200 dark:border-indigo-800 bg-indigo-50/40 dark:bg-indigo-950/20 p-4 space-y-3">
              <div className="flex flex-wrap items-center justify-between text-xs">
                <h3 className="font-bold text-indigo-900 dark:text-indigo-200">
                  نتیجهٔ واقعی آزمون طلایی ({benchResult.evaluated_cases} سؤال · Top-{benchResult.top_k} · {benchResult.reranker_mode})
                </h3>
              </div>
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 text-xs">
                {(
                  [
                    ["precision_at_k", `Precision@${benchResult.top_k}`],
                    ["recall_at_k", `Recall@${benchResult.top_k}`],
                    ["hit_rate_at_k", `HitRate@${benchResult.top_k}`],
                    ["mrr", "MRR"],
                  ] as const
                ).map(([key, label]) => (
                  <div
                    key={key}
                    className="rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 p-3"
                  >
                    <div className="text-[11px] text-slate-500">{label}</div>
                    <div className="mt-1 text-lg font-bold text-slate-900 dark:text-slate-100">
                      {fmtPct(benchResult.reranked[key])}
                    </div>
                    <div className="text-[11px] text-slate-500">
                      پایه: {fmtPct(benchResult.baseline[key])} (
                      <span
                        className={
                          benchResult.delta[key] > 0
                            ? "text-emerald-600 font-semibold"
                            : benchResult.delta[key] < 0
                            ? "text-rose-600 font-semibold"
                            : ""
                        }
                      >
                        {fmtDelta(benchResult.delta[key])}
                      </span>
                      )
                    </div>
                  </div>
                ))}
              </div>
              <div className="overflow-x-auto rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900">
                <table className="w-full text-right text-xs">
                  <thead className="bg-slate-50 dark:bg-slate-800/70">
                    <tr>
                      <th className="px-3 py-2">کتاب</th>
                      <th className="px-3 py-2">سؤال</th>
                      <th className="px-3 py-2">مورد انتظار</th>
                      <th className="px-3 py-2">پایه</th>
                      <th className="px-3 py-2">پس از Rerank</th>
                      <th className="px-3 py-2">RR (پایه → جدید)</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                    {benchResult.cases.map((c) => (
                      <tr key={c.case_id}>
                        <td className="px-3 py-2">{c.book_title}</td>
                        <td className="px-3 py-2">{c.question}</td>
                        <td className="px-3 py-2 font-mono">{c.expected_pages.join(", ")}</td>
                        <td className="px-3 py-2 font-mono">{c.baseline_pages.join(", ") || "—"}</td>
                        <td className="px-3 py-2 font-mono">{c.reranked_pages.join(", ") || "—"}</td>
                        <td className="px-3 py-2 font-mono">
                          {c.baseline.rr.toFixed(2)} → <b>{c.reranked.rr.toFixed(2)}</b>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          <div className="overflow-x-auto rounded-2xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900">
            <table className="w-full text-right text-xs">
              <thead className="bg-slate-50 dark:bg-slate-800/70">
                <tr>
                  <th className="px-3 py-2">کتاب</th>
                  <th className="px-3 py-2">سؤال</th>
                  <th className="px-3 py-2">صفحه‌های PDF طلایی</th>
                  <th className="px-3 py-2">کلیدواژه‌ها</th>
                  <th className="px-3 py-2">حذف</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                {benchmarks.map((item) => (
                  <tr key={item.id}>
                    <td className="px-3 py-2">{item.book_title ?? `#${item.book_id}`}</td>
                    <td className="px-3 py-2 font-medium">{item.question}</td>
                    <td className="px-3 py-2 font-mono">{item.expected_page_indices.join(", ")}</td>
                    <td className="px-3 py-2">{item.expected_keywords.join("، ") || "—"}</td>
                    <td className="px-3 py-2">
                      <button
                        type="button"
                        aria-label={`حذف سؤال ${item.id}`}
                        onClick={() => void handleDeleteBenchmark(item.id)}
                        className="rounded-lg p-1 text-rose-600 hover:bg-rose-50 dark:hover:bg-rose-950/40"
                      >
                        <Trash2 size={14} />
                      </button>
                    </td>
                  </tr>
                ))}
                {benchmarks.length === 0 && (
                  <tr>
                    <td colSpan={5} className="px-3 py-6 text-center text-slate-500">
                      هنوز سؤال تست طلایی ثبت نشده است.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}
