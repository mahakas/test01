"use client";

/**
 * Phase 11 — Learning Analytics dashboard (personal, API-backed).
 *
 * Sections: range selector (7/30/90), activity summary cards, daily stacked
 * bar chart (SVG, no extra chart library), recent-activity timeline with
 * keyset "load more". Loading / empty / error states for every section.
 * All numbers come from the API — no hardcoded analytics values. Persian-first
 * RTL layout using the existing design system (Tailwind classes).
 */

import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Activity,
  BadgeCheck,
  CalendarDays,
  FileCheck2,
  Layers,
  Loader2,
  PencilLine,
  RefreshCw,
} from "lucide-react";
import { useAppContext } from "@/components/AppProvider";
import {
  ANALYTICS_RANGE_OPTIONS,
  entityChip,
  fetchAnalyticsEventsPage,
  fetchLearningAnalytics,
  formatAnalyticsDay,
  formatAnalyticsNumber,
  formatAnalyticsTimestamp,
  type AnalyticsDays,
  type AnalyticsTimelineItem,
  type LearningAnalyticsPayload,
} from "@/lib/learningAnalytics";

const CHART_COLORS = {
  reviews: "var(--color-info)",   // blue — flashcard reviews
  exams: "#f59e0b",     // amber — exam submissions
  exercises: "#10b981", // green — practice-question answers (Phase 12)
  other: "#a1a1aa",     // zinc — mistake bookkeeping & evidence (Phase 12)
};

function DailyChart({ daily }: { daily: LearningAnalyticsPayload["daily"] }) {
  const n = daily.length;
  if (n === 0) return null;
  const max = Math.max(1, ...daily.map((d) => d.total));
  // SVG viewBox: bars grow from the left; timestamps ascend to the right.
  const width = 720;
  const height = 200;
  const padTop = 12;
  const barW = width / n;
  const labelEvery = n <= 7 ? 1 : n <= 30 ? 5 : 15;
  return (
    <figure aria-label="نمودار فعالیت روزانه" className="w-full">
      <svg
        viewBox={`0 0 ${width} ${height}`}
        className="h-44 w-full"
        role="img"
        preserveAspectRatio="none"
      >
        {/* baseline */}
        <line x1="0" x2={width} y1={height - 20} y2={height - 20} stroke="#d4d4d8" strokeWidth="1" />
        {daily.map((d, i) => {
          // stacked segments, bottom → top: reviews, exams, exercises, other
          const scale = (height - 20 - padTop) / max;
          const revH = scale * d.flashcard_reviews;
          const examH = scale * d.exam_submissions;
          const exH = scale * d.exercise_answers;
          const othH = scale * d.other_activities;
          const yExam = height - 20 - revH;
          const yEx = yExam - examH;
          const yOth = yEx - exH;
          const x = i * barW + barW * 0.18;
          const w = barW * 0.64;
          return (
            <g key={d.date}>
              {d.total > 0 ? (
                <>
                  <rect x={x} y={height - 20 - revH} width={w} height={revH} fill={CHART_COLORS.reviews} rx="1.5">
                    <title>{`${formatAnalyticsDay(d.date)} — مرور فلش‌کارت: ${formatAnalyticsNumber(d.flashcard_reviews)}`}</title>
                  </rect>
                  {d.exam_submissions > 0 ? (
                    <rect x={x} y={yExam} width={w} height={examH} fill={CHART_COLORS.exams} rx="1.5">
                      <title>{`${formatAnalyticsDay(d.date)} — ثبت آزمون: ${formatAnalyticsNumber(d.exam_submissions)}`}</title>
                    </rect>
                  ) : null}
                  {d.exercise_answers > 0 ? (
                    <rect x={x} y={yEx} width={w} height={exH} fill={CHART_COLORS.exercises} rx="1.5">
                      <title>{`${formatAnalyticsDay(d.date)} — پاسخ تمرین: ${formatAnalyticsNumber(d.exercise_answers)}`}</title>
                    </rect>
                  ) : null}
                  {d.other_activities > 0 ? (
                    <rect x={x} y={yOth} width={w} height={othH} fill={CHART_COLORS.other} rx="1.5">
                      <title>{`${formatAnalyticsDay(d.date)} — سایر فعالیت‌های ثبت‌شده: ${formatAnalyticsNumber(d.other_activities)}`}</title>
                    </rect>
                  ) : null}
                </>
              ) : null}
              {i % labelEvery === 0 ? (
                <text x={x + w / 2} y={height - 6} textAnchor="middle" fontSize="10" fill="#71717a">
                  {formatAnalyticsDay(d.date)}
                </text>
              ) : null}
              <rect
                x={i * barW}
                y={padTop}
                width={barW}
                height={height - 20 - padTop}
                fill="transparent"
                data-testid={`chart-day-${d.date}`}
                data-total={d.total}
              >
                <title>{`${formatAnalyticsDay(d.date)} — مجموع: ${formatAnalyticsNumber(d.total)}`}</title>
              </rect>
            </g>
          );
        })}
      </svg>
      <figcaption className="mt-2 flex items-center gap-4 text-xs text-zinc-500">
        <span className="flex items-center gap-1.5">
          <span className="inline-block h-2.5 w-2.5 rounded-sm" style={{ background: CHART_COLORS.reviews }} />
          مرور فلش‌کارت
        </span>
        <span className="flex items-center gap-1.5">
          <span className="inline-block h-2.5 w-2.5 rounded-sm" style={{ background: CHART_COLORS.exams }} />
          ثبت آزمون
        </span>
        <span className="flex items-center gap-1.5">
          <span className="inline-block h-2.5 w-2.5 rounded-sm" style={{ background: CHART_COLORS.exercises }} />
          پاسخ تمرین
        </span>
        <span className="flex items-center gap-1.5">
          <span className="inline-block h-2.5 w-2.5 rounded-sm" style={{ background: CHART_COLORS.other }} />
          سایر فعالیت‌های ثبت‌شده
        </span>
        <span className="ms-auto">به‌وقت تهران</span>
      </figcaption>
    </figure>
  );
}

function TimelineRow({ item }: { item: AnalyticsTimelineItem }) {
  const Icon = item.event_type === "flashcard_reviewed"
    ? Layers
    : item.event_type === "exam_submitted"
      ? FileCheck2
      : item.event_type === "exercise_answered"
        ? PencilLine
        : item.event_type === "learning_evidence_recorded"
          ? BadgeCheck
          : Activity;
  const chip = entityChip(item);
  return (
    <li className="flex items-start gap-3 rounded-xl border border-zinc-200 bg-white p-3 dark:border-zinc-800 dark:bg-zinc-900">
      <span className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-zinc-100 text-zinc-600 dark:bg-zinc-800 dark:text-zinc-300">
        <Icon size={16} aria-hidden="true" />
      </span>
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
          <span className="text-sm font-medium text-zinc-800 dark:text-zinc-100">{item.event_label}</span>
          <time dateTime={item.occurred_at} className="text-xs text-zinc-500">
            {formatAnalyticsTimestamp(item.occurred_at)}
          </time>
        </div>
        <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-zinc-500">
          <span>منبع: <code className="rounded bg-zinc-100 px-1 py-0.5 dark:bg-zinc-800">{item.source}</code></span>
          {chip ? <span>{chip}</span> : null}
        </div>
      </div>
    </li>
  );
}

export default function LearningAnalyticsWorkspace() {
  const { authFetch } = useAppContext();
  const [days, setDays] = useState<AnalyticsDays>(30);
  const [data, setData] = useState<LearningAnalyticsPayload | null>(null);
  const [timeline, setTimeline] = useState<AnalyticsTimelineItem[]>([]);
  const [hasMore, setHasMore] = useState(false);
  const [cursor, setCursor] = useState<{ before: string; beforeId: string } | null>(null);
  const [loadingMore, setLoadingMore] = useState(false);
  const [requestVersion, setRequestVersion] = useState(0);
  const [requestState, setRequestState] = useState<{
    range: AnalyticsDays;
    requestVersion: number;
    authFetch: typeof authFetch;
    error: string | null;
  } | null>(null);
  const [timelineError, setTimelineError] = useState<{
    range: AnalyticsDays;
    requestVersion: number;
    authFetch: typeof authFetch;
    message: string;
  } | null>(null);
  const requestMatchesSelection = requestState?.range === days
    && requestState.requestVersion === requestVersion
    && requestState.authFetch === authFetch;
  const loading = !requestMatchesSelection;
  const timelineRequestError = requestMatchesSelection
    && timelineError?.range === days
    && timelineError.requestVersion === requestVersion
    && timelineError.authFetch === authFetch
    ? timelineError.message
    : null;
  const error = requestMatchesSelection ? requestState?.error ?? timelineRequestError : null;

  useEffect(() => {
    let active = true;
    void Promise.resolve()
      .then(() => fetchLearningAnalytics(authFetch, days))
      .then((payload) => {
        if (!active) return;
        setData(payload);
        setTimeline(payload.timeline);
        setHasMore(payload.timeline_has_more);
        setCursor(
          payload.timeline_next_before && payload.timeline_next_before_id
            ? { before: payload.timeline_next_before, beforeId: payload.timeline_next_before_id }
            : null,
        );
        setRequestState({ range: days, requestVersion, authFetch, error: null });
      })
      .catch((err: unknown) => {
        if (!active) return;
        setData(null);
        setTimeline([]);
        setHasMore(false);
        setCursor(null);
        setRequestState({
          range: days,
          requestVersion,
          authFetch,
          error: err instanceof Error ? err.message : "خطای نامشخص",
        });
      });
    return () => {
      active = false;
    };
  }, [authFetch, days, requestVersion]);

  const loadMore = useCallback(async () => {
    if (!cursor || loadingMore) return;
    setLoadingMore(true);
    try {
      const page = await fetchAnalyticsEventsPage(authFetch, {
        limit: 20,
        before: cursor.before,
        beforeId: cursor.beforeId,
      });
      setTimeline((prev) => {
        const seen = new Set(prev.map((p) => p.event_id));
        return [...prev, ...page.items.filter((i) => !seen.has(i.event_id))];
      });
      setHasMore(page.has_more);
      setCursor(
        page.next_before && page.next_before_id
          ? { before: page.next_before, beforeId: page.next_before_id }
          : null,
      );
    } catch (err) {
      setTimelineError({
        range: days,
        requestVersion,
        authFetch,
        message: err instanceof Error ? err.message : "خطای نامشخص",
      });
    } finally {
      setLoadingMore(false);
    }
  }, [authFetch, cursor, days, loadingMore, requestVersion]);

  const rangeLabel = useMemo(
    () => ANALYTICS_RANGE_OPTIONS.find((o) => o.value === days)?.label ?? "",
    [days],
  );
  const isEmpty = !loading && !error && data !== null && data.summary.total_events === 0;

  return (
    <div className="space-y-6" data-testid="learning-analytics">
      {/* Range selector — server-validated 7/30/90, default 30 */}
      <section aria-label="انتخاب بازهٔ زمانی" className="flex flex-wrap items-center gap-2">
        {ANALYTICS_RANGE_OPTIONS.map((opt) => (
          <button
            key={opt.value}
            type="button"
            onClick={() => {
              if (days === opt.value) return;
              setDays(opt.value);
              setRequestVersion((current) => current + 1);
            }}
            aria-pressed={days === opt.value}
            className={`rounded-full px-4 py-1.5 text-sm transition ${
              days === opt.value
                ? "bg-blue-600 text-white"
                : "bg-white text-zinc-600 ring-1 ring-zinc-200 hover:bg-zinc-50 dark:bg-zinc-900 dark:text-zinc-300 dark:ring-zinc-700"
            }`}
          >
            {opt.label}
          </button>
        ))}
        <span className="ms-auto text-xs text-zinc-400">مبنای روزها: منطقهٔ زمانی تهران</span>
      </section>

      {loading ? (
        <div className="flex items-center justify-center gap-2 rounded-2xl border border-zinc-200 p-10 text-sm text-zinc-500 dark:border-zinc-800">
          <Loader2 className="animate-spin" size={18} aria-hidden="true" />
          در حال بارگذاری تحلیل یادگیری…
        </div>
      ) : error ? (
        <div
          role="alert"
          className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-red-200 bg-red-50 p-4 text-sm text-red-700 dark:border-red-900 dark:bg-red-950/40 dark:text-red-300"
        >
          <span>{error}</span>
          <button
            type="button"
            onClick={() => setRequestVersion((current) => current + 1)}
            className="flex items-center gap-1.5 rounded-lg bg-red-600 px-3 py-1.5 text-white"
          >
            <RefreshCw size={14} aria-hidden="true" /> تلاش دوباره
          </button>
        </div>
      ) : isEmpty ? (
        <div className="rounded-2xl border border-dashed border-zinc-300 p-10 text-center text-sm text-zinc-500 dark:border-zinc-700">
          هنوز فعالیتی در {rangeLabel} گذشته ثبت نشده است. با مرور فلش‌کارت‌ها یا شرکت در آزمون‌ها،
          نمودار یادگیری شما همین‌جا شکل می‌گیرد.
        </div>
      ) : data ? (
        <>
          {/* Activity summary */}
          <section aria-label="خلاصهٔ فعالیت" className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
            {[
              { label: "مرور فلش‌کارت", value: data.summary.flashcard_reviews, icon: Layers },
              { label: "آزمون ثبت‌شده", value: data.summary.exam_submissions, icon: FileCheck2 },
              { label: "پاسخ تمرین", value: data.summary.exercise_answers, icon: Activity },
              { label: "روزهای فعال", value: data.summary.active_days, icon: CalendarDays },
              {
                label: "کارت مرورشده (متمایز)",
                value: data.summary.distinct_reviewed_cards,
                icon: Activity,
                dash: data.summary.distinct_reviewed_cards === null,
              },
              { label: "مجموع فعالیت‌ها", value: data.summary.total_events, icon: Activity },
            ].map((card) => (
              <div
                key={card.label}
                className="rounded-2xl border border-zinc-200 bg-white p-4 dark:border-zinc-800 dark:bg-zinc-900"
              >
                <div className="flex items-center gap-2 text-xs text-zinc-500">
                  <card.icon size={14} aria-hidden="true" />
                  {card.label}
                </div>
                <div className="mt-2 text-2xl font-bold text-zinc-900 dark:text-zinc-50" data-testid={`summary-${card.label}`}>
                  {card.dash ? "—" : formatAnalyticsNumber(card.value ?? 0)}
                </div>
                <div className="mt-1 text-[11px] text-zinc-400">{rangeLabel} گذشته</div>
              </div>
            ))}
          </section>

          {/* Daily activity chart */}
          <section
            aria-label="نمودار فعالیت روزانه"
            className="rounded-2xl border border-zinc-200 bg-white p-4 dark:border-zinc-800 dark:bg-zinc-900"
          >
            <h3 className="mb-3 text-sm font-semibold text-zinc-700 dark:text-zinc-200">
              فعالیت روزانه — {rangeLabel} گذشته
            </h3>
            <DailyChart daily={data.daily} />
          </section>

          {/* Recent activity timeline */}
          <section aria-label="فعالیت‌های اخیر" className="rounded-2xl border border-zinc-200 bg-white p-4 dark:border-zinc-800 dark:bg-zinc-900">
            <h3 className="mb-3 text-sm font-semibold text-zinc-700 dark:text-zinc-200">فعالیت‌های اخیر</h3>
            {timeline.length === 0 ? (
              <p className="py-6 text-center text-sm text-zinc-500">رویدادی ثبت نشده است.</p>
            ) : (
              <ul className="space-y-2">
                {timeline.map((item) => (
                  <TimelineRow key={item.event_id} item={item} />
                ))}
              </ul>
            )}
            {hasMore && cursor ? (
              <div className="mt-4 text-center">
                <button
                  type="button"
                  onClick={() => void loadMore()}
                  disabled={loadingMore}
                  className="rounded-lg bg-zinc-100 px-4 py-2 text-sm text-zinc-700 disabled:opacity-50 dark:bg-zinc-800 dark:text-zinc-200"
                >
                  {loadingMore ? "در حال دریافت…" : "نمایش فعالیت‌های بیشتر"}
                </button>
              </div>
            ) : null}
          </section>
        </>
      ) : null}
    </div>
  );
}
