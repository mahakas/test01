"use client";

/**
 * Phase 13 — «پیشرفت آموزشی من»: Personal Curriculum Evidence Coverage.
 *
 * Read-only view over the REAL curriculum structure of one book:
 * Book → فصل (CurriculumUnit) → هدف آموزشی → شواهد ثبت‌شده.
 * Explicitly separates «شاهد ثبت‌شده» from «تسلط تأییدشده» — no mastery
 * percentage, no score, no estimated numbers anywhere in this view.
 */

import { useCallback, useEffect, useState } from "react";

import BookGradePicker from "@/components/BookGradePicker";
import { useAppContext } from "@/components/AppProvider";
import { toPersianDigits } from "@/lib/phase5";
import {
  fetchBookEvidenceOverview,
  fetchChapterEvidenceOverview,
  sourceTypeLabel,
  type LearningProgressChapterOverview,
  type LearningProgressObjective,
  type LearningProgressOverview,
} from "@/lib/learningProgress";

const OBJECTIVES_PAGE_SIZE = 20;

function formatInstant(iso: string | null): string | null {
  if (!iso) return null;
  try {
    return new Intl.DateTimeFormat("fa-IR", {
      dateStyle: "short",
      timeStyle: "short",
    }).format(new Date(iso));
  } catch {
    return iso;
  }
}

function EvidenceBadge({ count }: { count: number }) {
  return count > 0 ? (
    <span
      className="glass-panel"
      style={{
        padding: "2px 10px",
        borderRadius: 999,
        fontSize: 12,
        background: "rgba(37,99,235,0.12)",
        color: "#1d4ed8",
        whiteSpace: "nowrap",
      }}
    >
      شاهد ثبت‌شده · {toPersianDigits(count)}
    </span>
  ) : (
    <span
      className="glass-panel"
      style={{
        padding: "2px 10px",
        borderRadius: 999,
        fontSize: 12,
        background: "rgba(120,120,120,0.12)",
        color: "#57534e",
        whiteSpace: "nowrap",
      }}
    >
      بدون شاهد
    </span>
  );
}

function ObjectiveRow({ objective }: { objective: LearningProgressObjective }) {
  const observed = formatInstant(objective.latest_observed_at);
  return (
    <li className="glass-panel" style={{ padding: 12 }}>
      <div
        style={{
          display: "flex",
          justifyContent: "space-between",
          gap: 8,
          flexWrap: "wrap",
          alignItems: "center",
        }}
      >
        <strong>{objective.title}</strong>
        <EvidenceBadge count={objective.evidence_count} />
      </div>
      <div style={{ fontSize: 13, marginTop: 6, display: "grid", gap: 4 }}>
        <span>
          واحد: {objective.unit.title} · درس: {objective.subject.title}
        </span>
        <span>شواهد ثبت‌شده از منبع‌های:</span>
        <ul style={{ margin: 0, paddingInlineStart: 18, listStyle: "disc" }}>
          {objective.source_summary.length === 0 ? (
            <li>—</li>
          ) : (
            objective.source_summary.map((item) => (
              <li key={item.source_type}>
                {sourceTypeLabel(item.source_type)}: {toPersianDigits(item.count)}
              </li>
            ))
          )}
        </ul>
        {observed ? <span>آخرین ثبت: {observed}</span> : null}
      </div>
    </li>
  );
}

export default function LearningProgressWorkspace() {
  const { authFetch } = useAppContext();
  const [bookId, setBookId] = useState<number | null>(null);
  const [overviewRequestVersion, setOverviewRequestVersion] = useState(0);
  const [overviewResult, setOverviewResult] = useState<
    | {
        bookId: number;
        requestVersion: number;
        authFetch: typeof authFetch;
        status: "success";
        overview: LearningProgressOverview;
      }
    | {
        bookId: number;
        requestVersion: number;
        authFetch: typeof authFetch;
        status: "error";
        error: string;
      }
    | null
  >(null);
  const [chapterView, setChapterView] = useState<LearningProgressChapterOverview | null>(null);
  const [chapterObjectives, setChapterObjectives] = useState<LearningProgressObjective[]>([]);
  const [chapterLoading, setChapterLoading] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);
  const [chapterError, setChapterError] = useState<string | null>(null);
  const overviewRequestMatchesSelection = bookId !== null
    && overviewResult?.bookId === bookId
    && overviewResult.requestVersion === overviewRequestVersion
    && overviewResult.authFetch === authFetch;
  const loading = Boolean(bookId) && !overviewRequestMatchesSelection;
  const overview = overviewRequestMatchesSelection && overviewResult?.status === "success"
    ? overviewResult.overview
    : null;
  const error = overviewRequestMatchesSelection && overviewResult?.status === "error"
    ? overviewResult.error
    : null;

  useEffect(() => {
    if (!bookId) return;
    const targetBookId = bookId;
    let active = true;
    void Promise.resolve()
      .then(() => fetchBookEvidenceOverview(authFetch, targetBookId))
      .then((payload) => {
        if (!active) return;
        setOverviewResult({
          bookId: targetBookId,
          requestVersion: overviewRequestVersion,
          authFetch,
          status: "success",
          overview: payload,
        });
      })
      .catch((err: unknown) => {
        if (!active) return;
        setOverviewResult({
          bookId: targetBookId,
          requestVersion: overviewRequestVersion,
          authFetch,
          status: "error",
          error: err instanceof Error ? err.message : "ارتباط با سرور برقرار نشد.",
        });
      });
    return () => {
      active = false;
    };
  }, [authFetch, bookId, overviewRequestVersion]);

  const openChapter = useCallback(
    async (chapterId: number) => {
      if (!bookId) return;
      setChapterLoading(true);
      setChapterError(null);
      setChapterObjectives([]);
      try {
        const payload = await fetchChapterEvidenceOverview(authFetch, bookId, chapterId, {
          limit: OBJECTIVES_PAGE_SIZE,
          offset: 0,
        });
        setChapterView(payload);
        setChapterObjectives(payload.objectives);
      } catch (err) {
        setChapterView(null);
        setChapterObjectives([]);
        setChapterError(err instanceof Error ? err.message : "ارتباط با سرور برقرار نشد.");
      } finally {
        setChapterLoading(false);
      }
    },
    [authFetch, bookId],
  );

  const loadMoreObjectives = useCallback(async () => {
    if (!bookId || !chapterView || loadingMore || !chapterView.pagination.has_more) return;
    setLoadingMore(true);
    try {
      const page = await fetchChapterEvidenceOverview(authFetch, bookId, chapterView.chapter.chapter_id, {
        limit: chapterView.pagination.limit,
        offset: chapterView.pagination.offset + chapterView.pagination.limit,
      });
      setChapterView(page);
      setChapterObjectives((current) => [...current, ...page.objectives]);
    } catch (err) {
      setChapterError(err instanceof Error ? err.message : "ارتباط با سرور برقرار نشد.");
    } finally {
      setLoadingMore(false);
    }
  }, [authFetch, bookId, chapterView, loadingMore]);

  return (
    <div dir="rtl" style={{ display: "grid", gap: 16 }}>
      <BookGradePicker
        value={bookId}
        onChange={(nextBookId) => {
          setBookId(nextBookId);
          setOverviewRequestVersion((current) => current + 1);
          setChapterView(null);
          setChapterObjectives([]);
          setChapterError(null);
        }}
      />
      {!bookId ? (
        <div className="glass-panel" style={{ padding: 20 }}>
          برای مشاهدهٔ پوشش شواهد، یک کتاب رسمی را انتخاب کنید.
        </div>
      ) : null}
      {loading ? <div className="glass-panel" style={{ padding: 20 }}>در حال دریافت…</div> : null}
      {error ? (
        <div className="glass-panel" role="alert" style={{ padding: 14, display: "grid", gap: 8 }}>
          <span>{error}</span>
          {bookId ? (
            <button
              type="button"
              className="auth-button"
              onClick={() => setOverviewRequestVersion((current) => current + 1)}
            >
              تلاش دوباره
            </button>
          ) : null}
        </div>
      ) : null}

      {overview && !loading ? (
        <>
          <div
            className="glass-panel"
            style={{ padding: 16, display: "flex", gap: 12, flexWrap: "wrap", justifyContent: "space-between" }}
          >
            <strong>{overview.book.title}</strong>
            {overview.coverage_available ? (
              <span>
                پوشش شواهد: {toPersianDigits(overview.coverage_percent ?? 0)}٪
                ({toPersianDigits(overview.objectives_with_evidence)} هدف دارای شاهد از{" "}
                {toPersianDigits(overview.eligible_objectives)} هدف)
              </span>
            ) : (
              <span>{overview.message ?? "ساختار اهداف این کتاب کامل نیست؛ درصد نمایش داده نمی‌شود."}</span>
            )}
          </div>
          <div
            className="glass-panel"
            role="note"
            style={{ padding: 12, fontSize: 13, background: "rgba(37,99,235,0.06)" }}
          >
            «شاهد ثبت‌شده» به معنی «تسلط تأییدشده» نیست؛ مسیر تسلط در بخش «مسیر تسلط» با معیارهای خودش
            نمایش داده می‌شود و این نما فقط شواهد واقعی ثبت‌شده را می‌شمارد.
          </div>
          <div style={{ display: "grid", gap: 8, gridTemplateColumns: "repeat(auto-fit, minmax(150px, 1fr))" }}>
            <div className="glass-panel" style={{ padding: 12 }}>
              اهداف دارای شاهد: {toPersianDigits(overview.objectives_with_evidence)}
            </div>
            <div className="glass-panel" style={{ padding: 12 }}>
              اهداف بدون شاهد: {toPersianDigits(overview.objectives_without_evidence)}
            </div>
            <div className="glass-panel" style={{ padding: 12 }}>
              رکوردهای شواهد: {toPersianDigits(overview.evidence_records)}
            </div>
            {overview.unverifiable_evidence_records > 0 ? (
              <div className="glass-panel" style={{ padding: 12 }}>
                شواهدِ هدف‌های خارج از ساختار فعلی: {toPersianDigits(overview.unverifiable_evidence_records)}
              </div>
            ) : null}
          </div>
          {overview.chapters.length === 0 ? (
            <div className="glass-panel" style={{ padding: 20 }}>
              هنوز فصلی با هدف آموزشی برای این کتاب ثبت نشده است.
            </div>
          ) : (
            <ul style={{ margin: 0, padding: 0, listStyle: "none", display: "grid", gap: 8 }}>
              {overview.chapters.map((chapter) => (
                <li key={chapter.chapter_id} className="glass-panel" style={{ padding: 14 }}>
                  <div
                    style={{
                      display: "flex",
                      justifyContent: "space-between",
                      gap: 8,
                      flexWrap: "wrap",
                      alignItems: "center",
                    }}
                  >
                    <strong>{chapter.title}</strong>
                    <span style={{ fontSize: 13 }}>
                      {chapter.coverage_percent !== null
                        ? `پوشش شواهد فصل: ${toPersianDigits(chapter.coverage_percent)}٪`
                        : "درصد پوشش برای این فصل قابل محاسبه نیست"}
                    </span>
                  </div>
                  <div style={{ fontSize: 13, marginTop: 6 }}>
                    اهداف دارای شاهد: {toPersianDigits(chapter.objectives_with_evidence)} · بدون شاهد:{" "}
                    {toPersianDigits(chapter.eligible_objectives - chapter.objectives_with_evidence)} · رکوردهای
                    شواهد: {toPersianDigits(chapter.evidence_records)}
                  </div>
                  <button
                    type="button"
                    className="auth-button"
                    style={{ marginTop: 8 }}
                    onClick={() => void openChapter(chapter.chapter_id)}
                  >
                    مشاهدهٔ اهداف آموزشی
                  </button>
                </li>
              ))}
            </ul>
          )}
          {overview.chapters_truncated ? (
            <div className="glass-panel" role="note" style={{ padding: 12, fontSize: 13 }}>
              فهرست فصل‌ها به ۱۰۰ مورد محدود شده است.
            </div>
          ) : null}
          {overview.unverifiable_objectives.length > 0 ? (
            <div className="glass-panel" style={{ padding: 14 }}>
              <strong>هدف‌های با شواهدِ خارج از ساختار قابل تأیید فعلی</strong>
              <ul style={{ margin: "8px 0 0", paddingInlineStart: 18 }}>
                {overview.unverifiable_objectives.map((item) => (
                  <li key={item.id}>
                    {item.title} — وضعیت: غیرقابل محاسبه (not_available) · شواهد ثبت‌شده:{" "}
                    {toPersianDigits(item.evidence_count)}
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
        </>
      ) : null}

      {chapterLoading ? (
        <div className="glass-panel" style={{ padding: 20 }}>در حال دریافت فصل…</div>
      ) : null}
      {chapterError ? (
        <div className="glass-panel" role="alert" style={{ padding: 14 }}>
          {chapterError}
        </div>
      ) : null}
      {chapterView && !chapterLoading ? (
        <section aria-label="اهداف آموزشی فصل" style={{ display: "grid", gap: 8 }}>
          <div className="glass-panel" style={{ padding: 14, display: "flex", gap: 12, flexWrap: "wrap" }}>
            <strong>فصل: {chapterView.chapter.title}</strong>
            <span style={{ fontSize: 13 }}>
              اهداف دارای شاهد: {toPersianDigits(chapterView.objectives_with_evidence)} از{" "}
              {toPersianDigits(chapterView.eligible_objectives)} · رکوردهای شواهد:{" "}
              {toPersianDigits(chapterView.evidence_records)}
            </span>
          </div>
          <ul style={{ margin: 0, padding: 0, listStyle: "none", display: "grid", gap: 8 }}>
            {chapterObjectives.map((objective) => (
              <ObjectiveRow key={objective.id} objective={objective} />
            ))}
          </ul>
          {chapterView.pagination.has_more ? (
            <button
              type="button"
              className="auth-button"
              disabled={loadingMore}
              onClick={() => void loadMoreObjectives()}
            >
              {loadingMore ? "در حال دریافت…" : "نمایش اهداف بیشتر"}
            </button>
          ) : null}
        </section>
      ) : null}
    </div>
  );
}
