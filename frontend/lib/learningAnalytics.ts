/**
 * Phase 11 — personal learning analytics API client (read-only).
 *
 * All data comes from `/api/v1/learning-analytics`; the backend derives
 * ownership from the session (no client-supplied user ids) and never returns
 * provenance/idempotency payloads. Day boundaries use Asia/Tehran (the
 * project's display convention, mirrored by the backend `range.timezone`).
 */

export type AnalyticsDays = 7 | 30 | 90;

export const ANALYTICS_RANGE_OPTIONS: Array<{ value: AnalyticsDays; label: string }> = [
  { value: 7, label: "۷ روز" },
  { value: 30, label: "۳۰ روز" },
  { value: 90, label: "۹۰ روز" },
];

export interface AnalyticsSummary {
  total_events: number;
  flashcard_reviews: number;
  exam_submissions: number;
  /** Phase 12: practice-question answers (mistake-bank practice flow) */
  exercise_answers: number;
  active_days: number;
  /** null ⇒ the backend cannot compute it reliably from entity references */
  distinct_reviewed_cards: number | null;
}

export interface AnalyticsDailyPoint {
  date: string; // Tehran calendar day, ISO (e.g. "2026-11-25")
  flashcard_reviews: number;
  exam_submissions: number;
  /** Phase 12: separate series — practice attempts are never mixed with exams */
  exercise_answers: number;
  /** Phase 12: mistake bookkeeping + evidence records, clearly labeled apart */
  other_activities: number;
  total: number;
}

export interface AnalyticsTimelineItem {
  event_id: string;
  event_type: string;
  event_label: string;
  occurred_at: string; // UTC ISO instant
  source: string;
  entity_type: string | null;
  entity_id: string | null;
}

export interface AnalyticsRange {
  days: number;
  start: string;
  end: string;
  timezone: string;
}

export interface LearningAnalyticsPayload {
  range: AnalyticsRange;
  summary: AnalyticsSummary;
  daily: AnalyticsDailyPoint[];
  timeline: AnalyticsTimelineItem[];
  timeline_has_more: boolean;
  timeline_next_before: string | null;
  timeline_next_before_id: string | null;
}

export interface AnalyticsEventsPage {
  items: AnalyticsTimelineItem[];
  has_more: boolean;
  next_before: string | null;
  next_before_id: string | null;
}

type AuthFetch = (input: string, init?: RequestInit) => Promise<Response>;

async function readPayload(res: Response): Promise<Record<string, unknown>> {
  const payload = await res.json().catch(() => null);
  if (!res.ok) {
    const detail =
      payload && typeof payload === "object" && "detail" in payload
        ? String((payload as { detail: unknown }).detail)
        : "دریافت اطلاعات تحلیل یادگیری ناموفق بود.";
    throw new Error(detail);
  }
  return (payload ?? {}) as Record<string, unknown>;
}

export async function fetchLearningAnalytics(
  authFetch: AuthFetch,
  days: AnalyticsDays,
): Promise<LearningAnalyticsPayload> {
  const res = await authFetch(`/api/v1/learning-analytics?days=${days}`);
  return (await readPayload(res)) as unknown as LearningAnalyticsPayload;
}

export async function fetchAnalyticsEventsPage(
  authFetch: AuthFetch,
  opts: {
    limit?: number;
    before?: string | null;
    beforeId?: string | null;
  } = {},
): Promise<AnalyticsEventsPage> {
  const params = new URLSearchParams();
  params.set("timeline_limit", String(opts.limit ?? 20));
  if (opts.before && opts.beforeId) {
    params.set("before", opts.before);
    params.set("before_id", opts.beforeId);
  }
  const res = await authFetch(`/api/v1/learning-analytics/events?${params.toString()}`);
  return (await readPayload(res)) as unknown as AnalyticsEventsPage;
}

/** Persian (Jalali) short date for chart axis labels, via the project i18n style. */
export function formatAnalyticsDay(isoDate: string): string {
  try {
    return new Intl.DateTimeFormat("fa-IR", {
      timeZone: "Asia/Tehran",
      month: "short",
      day: "numeric",
    }).format(new Date(`${isoDate}T00:00:00+03:30`));
  } catch {
    return isoDate;
  }
}

/** Persian long date+time for timeline entries (Asia/Tehran, like i18n.ts). */
export function formatAnalyticsTimestamp(isoInstant: string): string {
  const ms = Date.parse(isoInstant);
  if (Number.isNaN(ms)) return "—";
  try {
    return new Intl.DateTimeFormat("fa-IR", {
      timeZone: "Asia/Tehran",
      dateStyle: "medium",
      timeStyle: "short",
    }).format(ms);
  } catch {
    return isoInstant;
  }
}

export function formatAnalyticsNumber(value: number): string {
  try {
    return new Intl.NumberFormat("fa-IR").format(value);
  } catch {
    return String(value);
  }
}

const ENTITY_LABELS: Record<string, string> = {
  flashcard: "کارت مرور",
  exam_session: "جلسهٔ آزمون",
  mistake: "مورد اشتباه",
  learning_evidence: "شاهد یادگیری",
};

/** Human chip for the entity reference; hidden when there is none. */
export function entityChip(item: AnalyticsTimelineItem): string | null {
  if (!item.entity_type || !item.entity_id) return null;
  const label = ENTITY_LABELS[item.entity_type] ?? item.entity_type;
  const numeric = Number(item.entity_id);
  const shown = Number.isFinite(numeric) ? formatAnalyticsNumber(numeric) : item.entity_id;
  return `${label} · ${shown}`;
}
