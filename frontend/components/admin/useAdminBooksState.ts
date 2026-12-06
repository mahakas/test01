"use client";

import type React from "react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  buildAuthHeaders,
  detectClientFileFormat,
  formatFaNumber,
  MAX_UPLOAD_BYTES,
  type AdminPageItem,
  type BookQaDecisionAction,
  type BookQaDecisionItem,
  type BookQaQueuePayload,
  type BookStatus,
  type BookStructuredArtifactsPayload,
  type CurriculumBranchOption,
  type CurriculumFieldOption,
  type CurriculumSubjectOption,
  type QaQueueScope,
} from "@/components/admin/adminTypes";
import { detailToMessage, ensureCsrfToken } from "@/lib/apiClient";
import { computeLineDiff } from "@/lib/diff";

export type PendingBookJump = { bookId: number; pageIndex?: number } | null;

export function useAdminBooksState({
  activeToken,
  onUnauthorized,
  diffMarkersEnabled,
  pendingJump,
  onClearPendingJump,
  onOverviewDirty,
}: {
  activeToken: string | null;
  onUnauthorized: () => void;
  diffMarkersEnabled: boolean;
  pendingJump: PendingBookJump;
  onClearPendingJump: () => void;
  onOverviewDirty: () => void;
}) {
  const pendingJumpPageRef = useRef<{ bookId: number; pageIndex: number } | null>(null);
  const [pageImageSrc, setPageImageSrc] = useState<string | null>(null);
  const [previewHtml, setPreviewHtml] = useState<string>("");
  const [editingBookMeta, setEditingBookMeta] = useState(false);
  const [editBookTitle, setEditBookTitle] = useState("");
  const [editBookGrade, setEditBookGrade] = useState(12);
  const [editBookMajor, setEditBookMajor] = useState("math_physics");
  const [bookActionBusy, setBookActionBusy] = useState<string | null>(null);
  const [bookActionMessage, setBookActionMessage] = useState("");
  const [bookActionError, setBookActionError] = useState("");
  const [deleteBookConfirm, setDeleteBookConfirm] = useState<"none" | "confirm" | "force">("none");
  const [deleteConflictDetail, setDeleteConflictDetail] = useState("");

  // Human QA publishing gate state (Policy decision #2)
  const [qaScope, setQaScope] = useState<QaQueueScope>("pending");
  const [qaQueue, setQaQueue] = useState<BookQaQueuePayload | null>(null);
  const [qaQueueLoading, setQaQueueLoading] = useState(false);
  const [qaHistory, setQaHistory] = useState<BookQaDecisionItem[]>([]);
  const [qaHistoryLoading, setQaHistoryLoading] = useState(false);
  const [qaNote, setQaNote] = useState("");
  const [pageFlagReason, setPageFlagReason] = useState("");
  const [pageFlagUnpublish, setPageFlagUnpublish] = useState(true);

  const [file, setFile] = useState<File | null>(null);
  const [title, setTitle] = useState("فیزیک ۳");
  const [grade, setGrade] = useState(12);
  const [branchCode, setBranchCode] = useState("theoretical");
  const [branchOptions, setBranchOptions] = useState<CurriculumBranchOption[]>([]);
  const [fieldOptions, setFieldOptions] = useState<CurriculumFieldOption[]>([]);
  const [subjectOptions, setSubjectOptions] = useState<CurriculumSubjectOption[]>([]);
  const [subjectCode, setSubjectCode] = useState("");
  const [selectedFieldCodes, setSelectedFieldCodes] = useState<string[]>(["math_physics"]);
  const [academicYearCode, setAcademicYearCode] = useState("");
  const [editionLabel, setEditionLabel] = useState("");
  const [printYear, setPrintYear] = useState("");
  const [publisher, setPublisher] = useState("");
  const [isGeneralBook, setIsGeneralBook] = useState(false);
  const [importUrl, setImportUrl] = useState("");
  const [urlImporting, setUrlImporting] = useState(false);
  const [pageArtifacts, setPageArtifacts] = useState<BookStructuredArtifactsPayload | null>(null);
  const [artifactsLoading, setArtifactsLoading] = useState(false);
  const [artifactsExtracting, setArtifactsExtracting] = useState(false);
  const [artifactsError, setArtifactsError] = useState("");
  const [artifactsMessage, setArtifactsMessage] = useState("");
  const [catalogJson, setCatalogJson] = useState('{"academic_years":[],"fields":[],"subjects":[],"units":[]}');
  const [catalogSubmitting, setCatalogSubmitting] = useState(false);
  const [startPage, setStartPage] = useState(12);
  const [endPage, setEndPage] = useState(16);
  const [books, setBooks] = useState<BookStatus[]>([]);
  const [book, setBook] = useState<BookStatus | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");
  const [previewOpen, setPreviewOpen] = useState(false);
  const [previewStatus, setPreviewStatus] = useState<"all" | "needs_review" | "done" | "failed">("all");
  const [previewVersion, setPreviewVersion] = useState(1);
  const [uploadMessage, setUploadMessage] = useState("");

  const [pages, setPages] = useState<AdminPageItem[]>([]);
  const [pagesLoading, setPagesLoading] = useState(false);
  const [selectedIdx, setSelectedIdx] = useState<number | null>(null);
  const [editPrintedPage, setEditPrintedPage] = useState("");
  const [editChapterNumber, setEditChapterNumber] = useState("");
  const [editChapterTitle, setEditChapterTitle] = useState("");
  const [editMarkdown, setEditMarkdown] = useState("");
  const [savingPage, setSavingPage] = useState(false);
  const [saveMessage, setSaveMessage] = useState("");
  const [saveError, setSaveError] = useState("");
  const [imageError, setImageError] = useState(false);
  const [showReviewDiff, setShowReviewDiff] = useState(true);
  const [diffBaseline, setDiffBaseline] = useState<"saved" | "original">("saved");

  const selectPageForEdit = useCallback((page: AdminPageItem | null) => {
    if (!page) {
      setSelectedIdx(null);
      setEditPrintedPage("");
      setEditChapterNumber("");
      setEditChapterTitle("");
      setEditMarkdown("");
      setSaveError("");
      setImageError(false);
      return;
    }
    setSelectedIdx(page.pdf_page_index);
    setEditPrintedPage(page.printed_page_number !== null ? String(page.printed_page_number) : "");
    setEditChapterNumber(page.chapter_number !== null ? String(page.chapter_number) : "");
    setEditChapterTitle(page.chapter_title ?? "");
    setEditMarkdown(page.markdown_content ?? "");
    setSaveError("");
    setImageError(false);
  }, []);



  const getActiveToken = useCallback(() => activeToken, [activeToken]);
  const lockAdminPanel = onUnauthorized;
  const fetchOverviewData = useCallback(async () => {
    onOverviewDirty();
  }, [onOverviewDirty]);

  const fetchBooks = useCallback(
    async (tokenOverride?: string | null): Promise<{ items: BookStatus[]; unauthorized: boolean }> => {
      const token = tokenOverride !== undefined ? tokenOverride : getActiveToken();
      try {
        const response = await fetch("/api/v1/admin/books", {
          cache: "no-store",
          credentials: "same-origin",
          headers: buildAuthHeaders(token),
        });
        if (response.status === 401) return { items: [], unauthorized: true };
        if (!response.ok) return { items: [], unauthorized: false };
        return { items: (await response.json()) as BookStatus[], unauthorized: false };
      } catch {
        return { items: [], unauthorized: false };
      }
    },
    [getActiveToken]
  );

  const fetchBookPages = useCallback(
    async (bookId: number, tokenOverride?: string | null): Promise<{ items: AdminPageItem[]; unauthorized: boolean }> => {
      const token = tokenOverride !== undefined ? tokenOverride : getActiveToken();
      try {
        const response = await fetch(`/api/v1/admin/books/${bookId}/pages`, {
          cache: "no-store",
          credentials: "same-origin",
          headers: buildAuthHeaders(token),
        });
        if (response.status === 401) return { items: [], unauthorized: true };
        if (!response.ok) return { items: [], unauthorized: false };
        return { items: (await response.json()) as AdminPageItem[], unauthorized: false };
      } catch {
        return { items: [], unauthorized: false };
      }
    },
    [getActiveToken]
  );


  const refreshBooksAndSelect = useCallback(
    async (preferredBookId?: number, tokenOverride?: string | null) => {
      const { items, unauthorized } = await fetchBooks(tokenOverride);
      if (unauthorized) {
        lockAdminPanel();
        return;
      }
      setBooks(items);
      if (preferredBookId !== undefined) {
        const match = items.find((item) => item.id === preferredBookId);
        if (match) setBook(match);
      } else if (items.length > 0) {
        setBook((current) => (current ? items.find((item) => item.id === current.id) ?? items[0] : items[0]));
      }
    },
    [fetchBooks, lockAdminPanel]
  );

  const refreshBookPages = useCallback(
    async (bookId: number, keepPageIdx?: number | null) => {
      setPagesLoading(true);
      const { items, unauthorized } = await fetchBookPages(bookId);
      setPagesLoading(false);
      if (unauthorized) {
        lockAdminPanel();
        return;
      }
      setPages(items);
      if (items.length === 0) {
        selectPageForEdit(null);
        return;
      }
      const kept =
        keepPageIdx !== undefined && keepPageIdx !== null
          ? items.find((item) => item.pdf_page_index === keepPageIdx)
          : undefined;
      const firstNeedsReview = items.find((item) => item.status === "needs_review" || item.status === "failed");
      selectPageForEdit(kept ?? firstNeedsReview ?? items[0]);
    },
    [fetchBookPages, lockAdminPanel, selectPageForEdit]
  );



  const openBookMetaEditor = (target: BookStatus) => {
    setEditBookTitle(target.title);
    setEditBookGrade(target.grade_number ?? 12);
    setEditBookMajor(target.major_code ?? "math_physics");
    setEditingBookMeta((prev) => !prev);
    setBookActionError("");
    setBookActionMessage("");
  };

  const handleSaveBookMeta = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!book) return;
    const token = getActiveToken();
    setBookActionBusy("meta");
    setBookActionError("");
    setBookActionMessage("");
    try {
      const res = await fetch(`/api/v1/admin/books/${book.id}`, {
        method: "PATCH",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json", ...buildAuthHeaders(token) },
        body: JSON.stringify({
          title: editBookTitle.trim(),
          grade_number: editBookGrade,
          major_code: editBookGrade >= 10 ? editBookMajor : null,
        }),
      });
      if (res.status === 401) {
        lockAdminPanel();
        return;
      }
      const payload = (await res.json()) as { book?: BookStatus; detail?: string };
      if (!res.ok || !payload.book) throw new Error(payload.detail ?? "ویرایش اطلاعات کتاب انجام نشد");
      setBook(payload.book);
      setEditingBookMeta(false);
      setBookActionMessage("اطلاعات کتاب با موفقیت به‌روزرسانی شد.");
      await refreshBooksAndSelect(payload.book.id);
    } catch (cause) {
      setBookActionError(cause instanceof Error ? cause.message : "خطا در ویرایش کتاب");
    } finally {
      setBookActionBusy(null);
    }
  };

  const handleReindexBook = async (targetBookId: number) => {
    const token = getActiveToken();
    setBookActionBusy("reindex");
    setBookActionError("");
    setBookActionMessage("");
    try {
      const res = await fetch(`/api/v1/admin/books/${targetBookId}/reindex`, {
        method: "POST",
        credentials: "same-origin",
        headers: buildAuthHeaders(token),
      });
      if (res.status === 401) {
        lockAdminPanel();
        return;
      }
      const payload = (await res.json()) as {
        indexed_pages?: number;
        vector_backend?: string;
        detail?: string;
      };
      if (!res.ok) throw new Error(payload.detail ?? "ایندکس مجدد کتاب ناموفق بود");
      setBookActionMessage(
        `${formatFaNumber(payload.indexed_pages ?? 0)} صفحه در موتور برداری (${payload.vector_backend ?? "vector"}) ایندکس شد.`
      );
    } catch (cause) {
      setBookActionError(cause instanceof Error ? cause.message : "خطا در ایندکس مجدد برداری");
    } finally {
      setBookActionBusy(null);
    }
  };

  const handleReprocessBook = async (targetBookId: number) => {
    const token = getActiveToken();
    setBookActionBusy("reprocess");
    setBookActionError("");
    setBookActionMessage("");
    try {
      const res = await fetch(`/api/v1/admin/books/${targetBookId}/reprocess`, {
        method: "POST",
        credentials: "same-origin",
        headers: buildAuthHeaders(token),
      });
      if (res.status === 401) {
        lockAdminPanel();
        return;
      }
      const payload = (await res.json()) as { detail?: string; start_page?: number; end_page?: number };
      if (!res.ok) throw new Error(payload.detail ?? "شروع پردازش مجدد ناموفق بود");
      setBook((prev) => (prev && prev.id === targetBookId ? { ...prev, status: "ingesting" } : prev));
      setBookActionMessage(
        `پردازش مجدد صفحه‌های ${payload.start_page ?? 1} تا ${payload.end_page ?? 1} آغاز شد.`
      );
    } catch (cause) {
      setBookActionError(cause instanceof Error ? cause.message : "خطا در پردازش مجدد کتاب");
    } finally {
      setBookActionBusy(null);
    }
  };

  const handleDeleteBook = async (targetBookId: number, forceDelete: boolean) => {
    const token = getActiveToken();
    setBookActionBusy("delete");
    setBookActionError("");
    setBookActionMessage("");
    try {
      const res = await fetch(`/api/v1/admin/books/${targetBookId}?force=${forceDelete ? "true" : "false"}`, {
        method: "DELETE",
        credentials: "same-origin",
        headers: buildAuthHeaders(token),
      });
      if (res.status === 401) {
        lockAdminPanel();
        return;
      }
      const payload = (await res.json()) as { detail?: string };
      if (res.status === 409) {
        setDeleteBookConfirm("force");
        setDeleteConflictDetail(payload.detail ?? "این کتاب دارای سوابق گفت‌وگو یا آزمون است.");
        return;
      }
      if (!res.ok) throw new Error(payload.detail ?? "حذف کتاب ناموفق بود");
      setDeleteBookConfirm("none");
      setDeleteConflictDetail("");
      setEditingBookMeta(false);
      setPreviewOpen(false);
      setPages([]);
      selectPageForEdit(null);
      setBook(null);
      setBookActionMessage("کتاب و صفحه‌های مربوطه با موفقیت حذف شدند.");
      const { items } = await fetchBooks();
      setBooks(items);
      if (items.length > 0) setBook(items[0]);
      await refreshQaQueue();
    } catch (cause) {
      setBookActionError(cause instanceof Error ? cause.message : "خطا در حذف کتاب");
    } finally {
      setBookActionBusy(null);
    }
  };

  const refreshQaQueue = useCallback(
    async (scopeOverride?: QaQueueScope) => {
      const targetScope = scopeOverride ?? qaScope;
      const token = getActiveToken();
      setQaQueueLoading(true);
      try {
        const res = await fetch(
          `/api/v1/admin/books/qa-queue?scope=${encodeURIComponent(targetScope)}`,
          {
            cache: "no-store",
            credentials: "same-origin",
            headers: buildAuthHeaders(token),
          }
        );
        if (res.status === 401) {
          lockAdminPanel();
          return;
        }
        if (!res.ok) return;
        const payload = (await res.json()) as BookQaQueuePayload;
        setQaQueue(payload);
      } catch {
        // non-fatal network glitch; existing books card remains usable
      } finally {
        setQaQueueLoading(false);
      }
    },
    [getActiveToken, lockAdminPanel, qaScope]
  );

  const refreshQaHistory = useCallback(
    async (targetBookId: number) => {
      const token = getActiveToken();
      setQaHistoryLoading(true);
      try {
        const res = await fetch(`/api/v1/admin/books/${targetBookId}/qa-history?limit=25`, {
          cache: "no-store",
          credentials: "same-origin",
          headers: buildAuthHeaders(token),
        });
        if (res.status === 401) {
          lockAdminPanel();
          return;
        }
        if (!res.ok) return;
        const payload = (await res.json()) as { decisions?: BookQaDecisionItem[] };
        setQaHistory(Array.isArray(payload.decisions) ? payload.decisions : []);
      } catch {
        setQaHistory([]);
      } finally {
        setQaHistoryLoading(false);
      }
    },
    [getActiveToken, lockAdminPanel]
  );

  const handleQaDecision = async (
    targetBookId: number,
    decision: BookQaDecisionAction,
    noteOverride?: string
  ) => {
    const token = getActiveToken();
    setBookActionBusy(`qa-${decision}`);
    setBookActionError("");
    setBookActionMessage("");
    try {
      const headers: Record<string, string> = {
        "Content-Type": "application/json",
        ...buildAuthHeaders(token),
      };
      const csrf = await ensureCsrfToken().catch(() => null);
      if (csrf) headers["X-CSRF-Token"] = csrf;

      const noteToSend = (noteOverride ?? qaNote).trim();
      const res = await fetch(`/api/v1/admin/books/${targetBookId}/qa-decision`, {
        method: "POST",
        credentials: "same-origin",
        headers,
        body: JSON.stringify({
          decision,
          note: noteToSend || null,
        }),
      });
      if (res.status === 401) {
        lockAdminPanel();
        return;
      }
      const payload = await res.json().catch(() => null);
      if (!res.ok) {
        throw new Error(detailToMessage(payload, "ثبت تصمیم QA ناموفق بود."));
      }
      setQaNote("");
      setBookActionMessage(
        decision === "approve"
          ? "کتاب پس از تأیید انسانی QA منتشر شد و اکنون برای دانش‌آموزان قابل‌دسترسی است."
          : decision === "reject"
            ? "کتاب در مرحلهٔ QA رد شد و برای دانش‌آموزان نمایش داده نمی‌شود."
            : "انتشار کتاب لغو شد و به صف بازبینی QA بازگشت."
      );
      await Promise.all([
        refreshBooksAndSelect(targetBookId),
        refreshQaQueue(),
        refreshQaHistory(targetBookId),
        fetchOverviewData(),
      ]);
    } catch (cause) {
      setBookActionError(cause instanceof Error ? cause.message : "خطا در ثبت تصمیم QA");
    } finally {
      setBookActionBusy(null);
    }
  };

  const handleFlagPage = async (targetBookId: number, pageIdx: number) => {
    const token = getActiveToken();
    setSavingPage(true);
    setSaveError("");
    setSaveMessage("");
    try {
      const headers: Record<string, string> = {
        "Content-Type": "application/json",
        ...buildAuthHeaders(token),
      };
      const csrf = await ensureCsrfToken().catch(() => null);
      if (csrf) headers["X-CSRF-Token"] = csrf;

      const res = await fetch(`/api/v1/admin/books/${targetBookId}/pages/${pageIdx}/flag`, {
        method: "POST",
        credentials: "same-origin",
        headers,
        body: JSON.stringify({
          reason: pageFlagReason.trim() || null,
          unpublish_if_ready: pageFlagUnpublish,
        }),
      });
      if (res.status === 401) {
        lockAdminPanel();
        return;
      }
      const payload = await res.json().catch(() => null);
      if (!res.ok) {
        throw new Error(detailToMessage(payload, "پرچم‌گذاری صفحه ناموفق بود."));
      }
      setPageFlagReason("");
      const unpublished = Boolean((payload as { unpublished?: boolean } | null)?.unpublished);
      setSaveMessage(
        unpublished
          ? `صفحهٔ PDF ${pageIdx} برای بازبینی مجدد علامت‌گذاری شد و انتشار کتاب تا تأیید دوباره متوقف گردید.`
          : `صفحهٔ PDF ${pageIdx} به وضعیت «نیازمند بازبینی» بازگردانده شد.`
      );
      setPreviewVersion((current) => current + 1);
      await Promise.all([
        refreshBooksAndSelect(targetBookId),
        refreshBookPages(targetBookId, pageIdx),
        refreshQaQueue(),
        refreshQaHistory(targetBookId),
        fetchOverviewData(),
      ]);
    } catch (cause) {
      setSaveError(cause instanceof Error ? cause.message : "خطا در پرچم‌گذاری صفحه");
    } finally {
      setSavingPage(false);
    }
  };

  const selectBookForQa = (targetId: number) => {
    const found = books.find((item) => item.id === targetId) ?? null;
    if (!found) {
      void refreshBooksAndSelect(targetId);
      return;
    }
    setBook(found);
    setPages([]);
    setPagesLoading(found.status !== "ingesting");
    selectPageForEdit(null);
    setPreviewOpen(false);
    setPreviewStatus("all");
    setUploadMessage("");
    setSaveMessage("");
    setEditingBookMeta(false);
    setDeleteBookConfirm("none");
    setDeleteConflictDetail("");
    setBookActionMessage("");
    setBookActionError("");
    setQaNote("");
  };

  useEffect(() => {
    const timer = window.setTimeout(() => {
      void refreshQaQueue(qaScope);
    }, 0);
    return () => window.clearTimeout(timer);
  }, [qaScope, refreshQaQueue]);

  useEffect(() => {
    if (!book?.id) return;
    const timer = window.setTimeout(() => {
      void refreshQaHistory(book.id);
    }, 0);
    return () => window.clearTimeout(timer);
  }, [book?.id, refreshQaHistory]);



  useEffect(() => {
    let active = true;
    void fetchBooks().then(({ items, unauthorized }) => {
      if (!active) return;
      if (unauthorized) {
        lockAdminPanel();
        return;
      }
      if (items.length > 0) {
        setBooks(items);
        setBook((current) => current ?? items[0]);
      }
    });
    return () => {
      active = false;
    };
  }, [fetchBooks, lockAdminPanel]);

  useEffect(() => {
    if (!pendingJump) return;
    const { bookId: targetBookId, pageIndex } = pendingJump;
    const timer = window.setTimeout(() => {
      onClearPendingJump();
      const targetBook = books.find((b) => b.id === targetBookId);
      if (book?.id === targetBookId) {
        if (pageIndex !== undefined) {
          const targetPage = pages.find((p) => p.pdf_page_index === pageIndex);
          if (targetPage) selectPageForEdit(targetPage);
        }
        return;
      }
      if (pageIndex !== undefined) {
        pendingJumpPageRef.current = { bookId: targetBookId, pageIndex };
      }
      if (targetBook) {
        setBook(targetBook);
        setPages([]);
        setPagesLoading(targetBook.status !== "ingesting");
      } else {
        void fetchBooks().then(({ items }) => {
          setBooks(items);
          const match = items.find((b) => b.id === targetBookId) ?? null;
          if (match) {
            setBook(match);
            setPages([]);
            setPagesLoading(match.status !== "ingesting");
          }
        });
      }
    }, 0);
    return () => window.clearTimeout(timer);
  }, [book?.id, books, fetchBooks, onClearPendingJump, pages, pendingJump, selectPageForEdit]);

  const authState = "authenticated" as const;
  const activeBookId = book?.id ?? null;
  const activeBookStatus = book?.status ?? null;

  useEffect(() => {
    if (!activeBookId || !activeBookStatus) return;
    let active = true;

    if (activeBookStatus === "ingesting") {
      const timer = window.setInterval(async () => {
        const token = getActiveToken();
        try {
          const response = await fetch(`/api/v1/admin/books/${activeBookId}/status`, {
            cache: "no-store",
            credentials: "same-origin",
            headers: buildAuthHeaders(token),
          });
          if (!active) return;
          if (response.status === 401) {
            lockAdminPanel();
            return;
          }
          const payload = (await response.json()) as BookStatus;
          if (!response.ok) return;
          setBook(payload);
          if (payload.status !== "ingesting") {
            const { items, unauthorized } = await fetchBooks();
            if (!active) return;
            if (unauthorized) {
              lockAdminPanel();
              return;
            }
            if (items.length > 0) setBooks(items);
          }
        } catch {
          if (active) setError("وضعیت پردازش دریافت نشد؛ ارتباط بک‌اند را بررسی کن.");
        }
      }, 2000);
      return () => {
        active = false;
        window.clearInterval(timer);
      };
    }

    fetchBookPages(activeBookId).then(({ items, unauthorized }) => {
      if (!active) return;
      setPagesLoading(false);
      if (unauthorized) {
        lockAdminPanel();
        return;
      }
      setPages(items);
      if (items.length === 0) {
        selectPageForEdit(null);
        return;
      }
      const pending = pendingJumpPageRef.current;
      const jumped =
        pending && pending.bookId === activeBookId
          ? items.find((item) => item.pdf_page_index === pending.pageIndex)
          : undefined;
      if (pending && pending.bookId === activeBookId) {
        pendingJumpPageRef.current = null;
      }
      const firstNeedsReview = items.find((item) => item.status === "needs_review" || item.status === "failed");
      selectPageForEdit(jumped ?? firstNeedsReview ?? items[0]);
    });

    return () => {
      active = false;
    };
  }, [activeBookId, activeBookStatus, fetchBookPages, fetchBooks, getActiveToken, lockAdminPanel, selectPageForEdit]);

  const selectedPage = useMemo(
    () => pages.find((item) => item.pdf_page_index === selectedIdx) ?? null,
    [pages, selectedIdx]
  );



  const hasOriginalSnapshot = Boolean(
    selectedPage &&
      selectedPage.original_markdown_content !== null &&
      selectedPage.original_markdown_content !== undefined
  );
  const effectiveDiffBaseline =
    diffBaseline === "original" && hasOriginalSnapshot ? "original" : "saved";
  const diffBeforeMarkdown = useMemo(() => {
    if (!selectedPage) return "";
    if (effectiveDiffBaseline === "original") {
      return selectedPage.original_markdown_content ?? selectedPage.markdown_content ?? "";
    }
    return selectedPage.markdown_content ?? "";
  }, [effectiveDiffBaseline, selectedPage]);
  const liveMarkdownDiff = useMemo(
    () => computeLineDiff(diffBeforeMarkdown, editMarkdown),
    [diffBeforeMarkdown, editMarkdown]
  );



  const selectedImageUrl = selectedPage?.image_url ?? null;

  useEffect(() => {
    if (authState !== "authenticated" || !selectedImageUrl) return;
    let active = true;
    let objectUrl: string | null = null;
    const token = getActiveToken();
    fetch(`${selectedImageUrl}?v=${previewVersion}`, {
      cache: "no-store",
      credentials: "same-origin",
      headers: buildAuthHeaders(token),
    })
      .then(async (response) => {
        if (response.status === 401) {
          if (active) lockAdminPanel();
          return null;
        }
        if (!response.ok) return null;
        return response.blob();
      })
      .then((blob) => {
        if (!active) return;
        if (!blob) {
          setImageError(true);
          setPageImageSrc(null);
          return;
        }
        objectUrl = URL.createObjectURL(blob);
        setImageError(false);
        setPageImageSrc(objectUrl);
      })
      .catch(() => {
        if (active) {
          setImageError(true);
          setPageImageSrc(null);
        }
      });

    return () => {
      active = false;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [authState, getActiveToken, lockAdminPanel, previewVersion, selectedImageUrl]);

  useEffect(() => {
    if (authState !== "authenticated" || !previewOpen || !activeBookId) return;
    let active = true;
    const token = getActiveToken();
    fetch(`/api/v1/admin/books/${activeBookId}/preview?status=${previewStatus}&v=${previewVersion}`, {
      cache: "no-store",
      credentials: "same-origin",
      headers: buildAuthHeaders(token),
    })
      .then(async (response) => {
        if (response.status === 401) {
          if (active) lockAdminPanel();
          return "";
        }
        if (!response.ok) return "";
        return response.text();
      })
      .then((htmlText) => {
        if (active && htmlText) setPreviewHtml(htmlText);
      })
      .catch(() => undefined);

    return () => {
      active = false;
    };
  }, [activeBookId, authState, getActiveToken, lockAdminPanel, previewOpen, previewStatus, previewVersion]);

  useEffect(() => {
    let active = true;
    const controller = new AbortController();
    Promise.all([
      fetch(`/api/v1/curriculum/branches?grade_number=${grade}`, {
        cache: "no-store",
        signal: controller.signal,
      }),
      fetch("/api/v1/curriculum/fields", {
        cache: "no-store",
        signal: controller.signal,
      }),
    ])
      .then(async ([branchResponse, fieldResponse]) => {
        if (!branchResponse.ok || !fieldResponse.ok) throw new Error("curriculum catalogue unavailable");
        const branchData = (await branchResponse.json()) as CurriculumBranchOption[];
        const fieldData = (await fieldResponse.json()) as CurriculumFieldOption[];
        const subjectFetch = await fetch("/api/v1/curriculum/subjects", {
          cache: "no-store",
          signal: controller.signal,
        });
        const subjectData = subjectFetch.ok
          ? ((await subjectFetch.json()) as CurriculumSubjectOption[])
          : [];
        if (!active) return;
        setBranchOptions(branchData);
        setFieldOptions(fieldData);
        setSubjectOptions(subjectData);
        setBranchCode((current) =>
          branchData.some((item) => item.code === current)
            ? current
            : branchData.find((item) => item.code === "theoretical")?.code ?? branchData[0]?.code ?? ""
        );
        setSelectedFieldCodes((current) => current.filter((code) => fieldData.some((item) => item.code === code)));
      })
      .catch((error: unknown) => {
        if (error instanceof DOMException && error.name === "AbortError") return;
        if (active) {
          setBranchOptions([]);
          setFieldOptions([]);
          setSubjectOptions([]);
        }
      });
    return () => {
      active = false;
      controller.abort();
    };
  }, [grade]);

  const selectedFileFormat = useMemo(() => detectClientFileFormat(file), [file]);
  const isPdfUpload = selectedFileFormat === "pdf";

  const processedPages = useMemo(
    () => (book ? Object.values(book.pages).reduce((total, count) => total + count, 0) : 0),
    [book]
  );
  const progress = book?.total_pdf_pages ? Math.min(100, (processedPages / book.total_pdf_pages) * 100) : 0;



  const submit = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!file) {
      setError("ابتدا فایل کتاب را انتخاب کن.");
      return;
    }
    if (selectedFileFormat === "unknown") {
      setError(
        "فرمت فایل پشتیبانی نمی‌شود. فرمت‌های مجاز: PDF، Markdown (.md)، JSON (.json)، HTML (.html)، Word (.docx)، PowerPoint (.pptx)، Excel (.xlsx) و بستهٔ ZIP (.zip)."
      );
      return;
    }
    if (file.size > MAX_UPLOAD_BYTES) {
      setError("حجم فایل نباید بیشتر از ۱۰۰ مگابایت باشد.");
      return;
    }
    if (isPdfUpload && (startPage < 1 || endPage < startPage)) {
      setError("بازهٔ صفحه‌ها معتبر نیست.");
      return;
    }
    setSubmitting(true);
    setError("");
    setPreviewOpen(false);
    setPreviewStatus("all");
    setUploadMessage("");
    setSaveMessage("");
    setPages([]);
    selectPageForEdit(null);
    const form = new FormData();
    form.set("file", file);
    form.set("grade_number", String(grade));
    form.set("book_title", title);
    if (isPdfUpload) {
      form.set("start_page", String(startPage));
      form.set("end_page", String(endPage));
    }
    if (subjectCode) form.set("subject_code", subjectCode);
    if (grade >= 10) {
      if (selectedFieldCodes.length > 0) {
        for (const code of selectedFieldCodes) form.append("applicable_field_codes", code);
        if (selectedFieldCodes.length === 1) form.set("major_code", selectedFieldCodes[0]);
      } else if (branchCode && (branchCode !== "theoretical" || !isGeneralBook)) {
        form.set("branch_code", branchCode);
      }
      if (isGeneralBook) form.set("is_general_book", "true");
    }
    if (academicYearCode.trim()) form.set("academic_year_code", academicYearCode.trim());
    if (editionLabel.trim()) form.set("edition_label", editionLabel.trim());
    if (printYear.trim()) form.set("print_year", printYear.trim());
    if (publisher.trim()) form.set("publisher", publisher.trim());
    try {
      const token = getActiveToken();
      const response = await fetch("/api/v1/admin/books/upload-and-ingest", {
        method: "POST",
        credentials: "same-origin",
        headers: buildAuthHeaders(token),
        body: form,
      });
      if (response.status === 401) {
        lockAdminPanel();
        throw new Error("نشست مدیریت منقضی شده است؛ لطفاً دوباره وارد شوید.");
      }
      const payload = await response.json();
      if (!response.ok) throw new Error(payload.detail ?? "آپلود و پردازش شروع نشد.");
      const nextStatus = typeof payload.status === "string" ? payload.status : "ingesting";
      const totalPages = typeof payload.total_pages === "number" ? payload.total_pages : endPage - startPage + 1;
      const art = payload.artifacts as { formulas?: number; tables?: number; charts?: number } | undefined;
      const artNote = art
        ? ` (${formatFaNumber(art.formulas ?? 0)} فرمول، ${formatFaNumber(art.tables ?? 0)} جدول، ${formatFaNumber(art.charts ?? 0)} نمودار/شکل استخراج شد)`
        : "";
      setUploadMessage(
        nextStatus === "ingesting"
          ? `پردازش کتاب با شناسهٔ ${payload.book_id} شروع شد. پس از پایان استخراج، کتاب در صف تأیید QA انسانی قرار می‌گیرد.`
          : `کتاب با شناسهٔ ${payload.book_id} در ${formatFaNumber(totalPages)} بخش/صفحه ثبت شد${artNote} و در صف تأیید QA انسانی قرار گرفت (پیش از تأیید برای دانش‌آموزان نمایش داده نمی‌شود).`
      );
      setPageArtifacts(null);
      setArtifactsMessage("");
      setArtifactsError("");
      if (nextStatus !== "ingesting") {
        setPagesLoading(true);
      }
      setBook({
        id: payload.book_id,
        title,
        grade_number: grade,
        major_code: grade >= 10 && selectedFieldCodes.length === 1 ? selectedFieldCodes[0] : null,
        branch_code: grade >= 10 && selectedFieldCodes.length === 0 ? branchCode : null,
        edition_label: editionLabel.trim() || null,
        print_year: printYear.trim() ? Number(printYear) : null,
        publisher: publisher.trim() || null,
        total_pdf_pages: totalPages,
        status: nextStatus,
        catalog_status: typeof payload.catalog_status === "string" ? payload.catalog_status : "pending_review",
        is_published: false,
        pages: payload.pages ?? {},
      });
      const { items } = await fetchBooks();
      if (items.length > 0) setBooks(items);
      void refreshQaQueue();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "خطا در ارتباط با سرور");
    } finally {
      setSubmitting(false);
    }
  };

  const handleImportFromUrl = async () => {
    const trimmedUrl = importUrl.trim();
    if (!trimmedUrl) {
      setError("نشانی اینترنتی (URL) معتبر وارد کن.");
      return;
    }
    if (!title.trim()) {
      setError("ابتدا عنوان کتاب را وارد کن.");
      return;
    }
    setUrlImporting(true);
    setError("");
    setUploadMessage("");
    try {
      const token = getActiveToken();
      const csrf = await ensureCsrfToken();
      const response = await fetch("/api/v1/admin/books/import-url", {
        method: "POST",
        credentials: "same-origin",
        headers: {
          "Content-Type": "application/json",
          ...buildAuthHeaders(token),
          ...(csrf ? { "X-CSRF-Token": csrf } : {}),
        },
        body: JSON.stringify({
          url: trimmedUrl,
          book_title: title.trim(),
          grade_number: grade,
          branch_code: grade >= 10 && selectedFieldCodes.length === 0 ? branchCode || null : null,
          field_code: grade >= 10 && selectedFieldCodes.length > 0 ? selectedFieldCodes[0] : null,
          subject_code: subjectCode || null,
          is_general_book: grade >= 10 ? isGeneralBook : false,
          edition_label: editionLabel.trim() || null,
          print_year: printYear.trim() ? Number(printYear) : null,
          publisher: publisher.trim() || null,
        }),
      });
      if (response.status === 401) {
        lockAdminPanel();
        throw new Error("نشست مدیریت منقضی شده است؛ لطفاً دوباره وارد شوید.");
      }
      const payload = await response.json().catch(() => ({}));
      if (!response.ok) {
        throw new Error(detailToMessage(payload.detail, "دریافت کتاب از URL ناموفق بود."));
      }
      const totalPages = typeof payload.total_pages === "number" ? payload.total_pages : 0;
      const art = payload.artifacts as { formulas?: number; tables?: number; charts?: number } | undefined;
      setUploadMessage(
        `کتاب از نشانی امن با شناسهٔ ${payload.book_id} (${formatFaNumber(totalPages)} صفحه · ${formatFaNumber(art?.formulas ?? 0)} فرمول، ${formatFaNumber(art?.tables ?? 0)} جدول، ${formatFaNumber(art?.charts ?? 0)} نمودار) ثبت شد و در صف تأیید QA انسانی قرار گرفت.`
      );
      setImportUrl("");
      setPageArtifacts(null);
      setBook({
        id: payload.book_id,
        title: title.trim(),
        grade_number: grade,
        major_code: grade >= 10 && selectedFieldCodes.length > 0 ? selectedFieldCodes[0] : null,
        branch_code: grade >= 10 && selectedFieldCodes.length === 0 ? branchCode : null,
        edition_label: editionLabel.trim() || null,
        print_year: printYear.trim() ? Number(printYear) : null,
        publisher: publisher.trim() || null,
        total_pdf_pages: totalPages,
        status: typeof payload.status === "string" ? payload.status : "created",
        catalog_status: typeof payload.catalog_status === "string" ? payload.catalog_status : "pending_review",
        is_published: false,
        pages: payload.pages ?? {},
      });
      const { items } = await fetchBooks();
      if (items.length > 0) setBooks(items);
      void refreshQaQueue();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "خطا در دریافت URL");
    } finally {
      setUrlImporting(false);
    }
  };

  const loadBookArtifacts = useCallback(
    async (bookId: number, pageIndex?: number | null) => {
      setArtifactsLoading(true);
      setArtifactsError("");
      try {
        const token = getActiveToken();
        const qs = pageIndex !== undefined && pageIndex !== null ? `?page_index=${pageIndex}` : "";
        const response = await fetch(`/api/v1/admin/kb/books/${bookId}/artifacts${qs}`, {
          cache: "no-store",
          credentials: "same-origin",
          headers: buildAuthHeaders(token),
        });
        if (response.status === 401) {
          lockAdminPanel();
          return;
        }
        const payload = await response.json().catch(() => ({}));
        if (!response.ok) {
          setArtifactsError(detailToMessage(payload.detail, "دریافت ساختارهای استخراج‌شده ناموفق بود."));
          return;
        }
        setPageArtifacts(payload as BookStructuredArtifactsPayload);
      } catch {
        setArtifactsError("دریافت ساختارهای استخراج‌شده ناموفق بود.");
      } finally {
        setArtifactsLoading(false);
      }
    },
    [getActiveToken, lockAdminPanel]
  );

  const handleExtractBookArtifacts = useCallback(
    async (bookId: number, pageIndex?: number | null) => {
      setArtifactsExtracting(true);
      setArtifactsError("");
      setArtifactsMessage("");
      try {
        const token = getActiveToken();
        const csrf = await ensureCsrfToken();
        const response = await fetch(`/api/v1/admin/kb/books/${bookId}/artifacts/extract`, {
          method: "POST",
          credentials: "same-origin",
          headers: {
            "Content-Type": "application/json",
            ...buildAuthHeaders(token),
            ...(csrf ? { "X-CSRF-Token": csrf } : {}),
          },
          body: JSON.stringify({
            start_page: pageIndex ?? null,
            end_page: pageIndex ?? null,
            replace: true,
            attach_pdf_bboxes: true,
          }),
        });
        if (response.status === 401) {
          lockAdminPanel();
          return;
        }
        const payload = await response.json().catch(() => ({}));
        if (!response.ok) {
          setArtifactsError(detailToMessage(payload.detail, "استخراج ساختارهای کتاب ناموفق بود."));
          return;
        }
        setArtifactsMessage(
          `استخراج انجام شد: ${formatFaNumber(payload.formulas_count ?? 0)} فرمول، ${formatFaNumber(payload.tables_count ?? 0)} جدول، ${formatFaNumber(payload.charts_count ?? 0)} نمودار/شکل (صفحه‌های دارای BBox PDF: ${formatFaNumber(payload.pdf_bbox_pages_matched ?? 0)}).`
        );
        await loadBookArtifacts(bookId, pageIndex ?? null);
      } catch {
        setArtifactsError("استخراج ساختارهای کتاب ناموفق بود.");
      } finally {
        setArtifactsExtracting(false);
      }
    },
    [getActiveToken, loadBookArtifacts, lockAdminPanel]
  );

  const handleImportCurriculumCatalog = async () => {
    let body: unknown;
    try {
      body = JSON.parse(catalogJson);
    } catch {
      setError("JSON کاتالوگ معتبر نیست.");
      return;
    }
    if (!body || typeof body !== "object" || Array.isArray(body)) {
      setError("ساختار کاتالوگ باید یک شیء JSON باشد.");
      return;
    }
    setCatalogSubmitting(true);
    setError("");
    try {
      const token = getActiveToken();
      const response = await fetch("/api/v1/admin/curriculum/catalog/import", {
        method: "POST",
        credentials: "same-origin",
        headers: {
          "Content-Type": "application/json",
          ...buildAuthHeaders(token),
        },
        body: JSON.stringify(body),
      });
      if (response.status === 401) {
        lockAdminPanel();
        throw new Error("نشست مدیریت منقضی شده است؛ دوباره وارد شوید.");
      }
      const payload = await response.json();
      if (!response.ok) throw new Error(payload.detail ?? "ورود کاتالوگ برنامهٔ درسی ناموفق بود.");
      const fieldResponse = await fetch("/api/v1/curriculum/fields", { cache: "no-store" });
      if (fieldResponse.ok) setFieldOptions((await fieldResponse.json()) as CurriculumFieldOption[]);
      setUploadMessage("کاتالوگ برنامهٔ درسی با موفقیت به‌روزرسانی شد.");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "ورود کاتالوگ برنامهٔ درسی ناموفق بود.");
    } finally {
      setCatalogSubmitting(false);
    }
  };

  const handleSavePage = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!book || !selectedPage) return;
    setSavingPage(true);
    setSaveError("");
    setSaveMessage("");

    const parsedPrinted = editPrintedPage.trim() === "" ? null : Number(editPrintedPage);
    const parsedChapter = editChapterNumber.trim() === "" ? null : Number(editChapterNumber);
    if (parsedPrinted !== null && (!Number.isInteger(parsedPrinted) || parsedPrinted < 0)) {
      setSaveError("شمارهٔ صفحهٔ چاپی باید عدد صحیح نامنفی یا خالی باشد.");
      setSavingPage(false);
      return;
    }
    if (parsedChapter !== null && (!Number.isInteger(parsedChapter) || parsedChapter < 0)) {
      setSaveError("شمارهٔ فصل باید عدد صحیح نامنفی یا خالی باشد.");
      setSavingPage(false);
      return;
    }

    try {
      const token = getActiveToken();
      const response = await fetch(`/api/v1/admin/books/${book.id}/pages/${selectedPage.pdf_page_index}`, {
        method: "PUT",
        headers: {
          "Content-Type": "application/json",
          ...buildAuthHeaders(token),
        },
        credentials: "same-origin",
        body: JSON.stringify({
          printed_page_number: parsedPrinted,
          chapter_number: parsedChapter,
          chapter_title: editChapterTitle.trim() === "" ? null : editChapterTitle.trim(),
          markdown_content: editMarkdown,
        }),
      });
      if (response.status === 401) {
        lockAdminPanel();
        throw new Error("نشست مدیریت منقضی شده است؛ لطفاً دوباره وارد شوید.");
      }
      const payload = await response.json();
      if (!response.ok) throw new Error(payload.detail ?? "ذخیرهٔ صفحه انجام نشد.");
      setSaveMessage(`صفحهٔ PDF ${selectedPage.pdf_page_index} ذخیره و به‌عنوان «تأییدشده» ثبت شد.`);
      setPreviewVersion((current) => current + 1);
      await Promise.all([
        refreshBooksAndSelect(book.id),
        refreshBookPages(book.id, selectedPage.pdf_page_index),
        refreshQaQueue(),
        refreshQaHistory(book.id),
      ]);
    } catch (cause) {
      setSaveError(cause instanceof Error ? cause.message : "خطا در ذخیرهٔ صفحه");
    } finally {
      setSavingPage(false);
    }
  };



  return {
    diffMarkersEnabled,
    pageImageSrc,
    previewHtml,
    editingBookMeta,
    setEditingBookMeta,
    editBookTitle,
    setEditBookTitle,
    editBookGrade,
    setEditBookGrade,
    editBookMajor,
    setEditBookMajor,
    bookActionBusy,
    bookActionMessage,
    setBookActionMessage,
    bookActionError,
    setBookActionError,
    deleteBookConfirm,
    setDeleteBookConfirm,
    deleteConflictDetail,
    setDeleteConflictDetail,
    file,
    setFile,
    title,
    setTitle,
    grade,
    setGrade,
    branchCode,
    setBranchCode,
    branchOptions,
    fieldOptions,
    subjectOptions,
    subjectCode,
    setSubjectCode,
    selectedFieldCodes,
    setSelectedFieldCodes,
    academicYearCode,
    setAcademicYearCode,
    editionLabel,
    setEditionLabel,
    printYear,
    setPrintYear,
    publisher,
    setPublisher,
    isGeneralBook,
    setIsGeneralBook,
    catalogJson,
    setCatalogJson,
    catalogSubmitting,
    startPage,
    setStartPage,
    endPage,
    setEndPage,
    books,
    book,
    setBook,
    submitting,
    error,
    setError,
    previewOpen,
    setPreviewOpen,
    previewStatus,
    setPreviewStatus,
    previewVersion,
    setPreviewVersion,
    uploadMessage,
    setUploadMessage,
    pages,
    setPages,
    pagesLoading,
    setPagesLoading,
    selectedIdx,
    editPrintedPage,
    setEditPrintedPage,
    editChapterNumber,
    setEditChapterNumber,
    editChapterTitle,
    setEditChapterTitle,
    editMarkdown,
    setEditMarkdown,
    savingPage,
    saveMessage,
    setSaveMessage,
    saveError,
    setSaveError,
    imageError,
    setImageError,
    showReviewDiff,
    setShowReviewDiff,
    diffBaseline,
    setDiffBaseline,
    selectedPage,
    hasOriginalSnapshot,
    effectiveDiffBaseline,
    diffBeforeMarkdown,
    liveMarkdownDiff,
    selectedFileFormat,
    isPdfUpload,
    processedPages,
    progress,
    selectPageForEdit,
    refreshBooksAndSelect,
    refreshBookPages,
    openBookMetaEditor,
    handleSaveBookMeta,
    handleReindexBook,
    handleReprocessBook,
    handleDeleteBook,
    submit,
    handleImportCurriculumCatalog,
    importUrl,
    setImportUrl,
    urlImporting,
    handleImportFromUrl,
    pageArtifacts,
    artifactsLoading,
    artifactsExtracting,
    artifactsError,
    artifactsMessage,
    loadBookArtifacts,
    handleExtractBookArtifacts,
    handleSavePage,
    qaScope,
    setQaScope,
    qaQueue,
    qaQueueLoading,
    qaHistory,
    qaHistoryLoading,
    qaNote,
    setQaNote,
    pageFlagReason,
    setPageFlagReason,
    pageFlagUnpublish,
    setPageFlagUnpublish,
    refreshQaQueue,
    refreshQaHistory,
    handleQaDecision,
    handleFlagPage,
    selectBookForQa,
  };
}

export type AdminBooksState = ReturnType<typeof useAdminBooksState>;
