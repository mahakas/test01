/**
 * Phase 13 — Personal Curriculum Evidence Coverage API client (read-only).
 *
 * All data comes from `/api/v1/learning-progress`; the backend derives
 * ownership from the session (no client-supplied user ids) and returns
 * evidence summaries only (source types and counts — never scores, rubrics,
 * feedback or page content). «شاهد ثبت‌شده» (evidence_recorded) is NOT
 * «تسلط» — mastery is deliberately absent from this view.
 */

type AuthFetch = (input: string, init?: RequestInit) => Promise<Response>;

export interface LearningProgressChapter {
  chapter_id: number;
  code: string;
  title: string;
  unit_type: string;
  eligible_objectives: number;
  objectives_with_evidence: number;
  evidence_records: number;
  coverage_percent: number | null;
}

export interface LearningProgressUnverifiable {
  id: number;
  code: string;
  title: string;
  status: "not_available";
  evidence_count: number;
  source_summary: Array<{ source_type: string; count: number }>;
}

export interface LearningProgressOverview {
  book: { id: number; title: string };
  academic_year_code: string | null;
  eligible_objectives: number;
  objectives_with_evidence: number;
  objectives_without_evidence: number;
  evidence_records: number;
  unverifiable_evidence_records: number;
  coverage_percent: number | null;
  coverage_available: boolean;
  message?: string;
  chapters_truncated?: boolean;
  chapters: LearningProgressChapter[];
  unverifiable_objectives: LearningProgressUnverifiable[];
}

export interface LearningProgressObjective {
  id: number;
  code: string;
  title: string;
  competency_type: string;
  assessment_profile: string;
  unit: { id: number; code: string; title: string; type: string };
  subject: { code: string; title: string };
  status: "no_evidence" | "evidence_recorded";
  evidence_count: number;
  latest_observed_at: string | null;
  source_summary: Array<{ source_type: string; count: number }>;
}

export interface LearningProgressChapterOverview {
  book: { id: number; title: string };
  chapter: { chapter_id: number; code: string; title: string };
  eligible_objectives: number;
  objectives_with_evidence: number;
  objectives_without_evidence: number;
  evidence_records: number;
  coverage_percent: number | null;
  objectives: LearningProgressObjective[];
  pagination: { limit: number; offset: number; total: number; has_more: boolean };
}

async function readPayload(res: Response): Promise<unknown> {
  if (!res.ok) {
    let detail = "دریافت پیشرفت آموزشی انجام نشد.";
    try {
      const payload = (await res.json()) as { detail?: string };
      if (payload?.detail) detail = String(payload.detail);
    } catch {
      /* non-JSON error body */
    }
    throw new Error(detail);
  }
  return res.json();
}

export async function fetchBookEvidenceOverview(
  authFetch: AuthFetch,
  bookId: number,
): Promise<LearningProgressOverview> {
  const res = await authFetch(`/api/v1/learning-progress/books/${bookId}`);
  return (await readPayload(res)) as unknown as LearningProgressOverview;
}

export async function fetchChapterEvidenceOverview(
  authFetch: AuthFetch,
  bookId: number,
  chapterId: number,
  opts: { limit?: number; offset?: number } = {},
): Promise<LearningProgressChapterOverview> {
  const params = new URLSearchParams();
  params.set("limit", String(opts.limit ?? 20));
  params.set("offset", String(opts.offset ?? 0));
  const res = await authFetch(
    `/api/v1/learning-progress/books/${bookId}/chapters/${chapterId}?${params.toString()}`,
  );
  return (await readPayload(res)) as unknown as LearningProgressChapterOverview;
}

export const SOURCE_TYPE_LABELS: Record<string, string> = {
  reading: "مطالعه",
  self_assessment: "خودارزیابی",
  performance_task: "کار عملکردی",
};

export function sourceTypeLabel(sourceType: string): string {
  return SOURCE_TYPE_LABELS[sourceType] ?? sourceType;
}
