/** Strict client types & helpers for the Phase 3 Dashboard Widget system (T3.1–T3.4). */

import { detailToMessage, ensureCsrfToken } from "@/lib/apiClient";

export type WidgetKey =
  | "academic_identity"
  | "continue_learning"
  | "today_plan"
  | "my_books"
  | "mastery_summary"
  | "due_flashcards"
  | "recent_exams"
  | "unresolved_mistakes"
  | "saved_notebook"
  | "plan_quota"
  | "smart_suggestions"
  | (string & {});

export type IdentityWidgetData = {
  has_profile: boolean;
  grade_number: number | null;
  grade_title: string | null;
  branch_code: string | null;
  branch_title: string | null;
  field_code: string | null;
  field_title: string | null;
  academic_year_title: string | null;
  full_name: string | null;
};

export type ContinueTargetData =
  | { kind: "exam"; id: string; title: string; status: string }
  | { kind: "chat"; id: string; title: string; book_id?: number | null; updated_at?: string | null }
  | { kind: "flashcards"; due_count: number }
  | { kind: "mistakes"; open_count: number };

export type ContinueWidgetData = {
  target: ContinueTargetData | null;
};

export type TodayWidgetData = {
  due_flashcards: number;
  unresolved_mistakes: number;
  active_exams: number;
  first_active_exam_id: string | null;
  flashcards_enabled: boolean;
  mistake_bank_enabled: boolean;
  quiz_enabled: boolean;
  planned_tasks_total?: number;
  planned_tasks_done?: number;
  planned_tasks_pending?: number;
  planned_minutes_today?: number;
  next_exam?: {
    title: string;
    exam_date: string;
    days_left: number;
  } | null;
};

export type MyBookItem = {
  id: number;
  title: string;
  total_pages: number;
  edition_label: string | null;
  grade_number: number | null;
  grade_title: string | null;
  major_code: string | null;
  major_title: string | null;
};

export type MyBooksWidgetData = {
  grade_number: number | null;
  field_code: string | null;
  count: number;
  items: MyBookItem[];
};

export type MasteryBookItem = {
  book_id: number;
  book_title: string;
  chapters_tracked: number;
  attempts: number;
  mastery_pct: number;
};

export type MasterySummaryWidgetData = {
  overall_pct: number | null;
  chapters_tracked: number;
  total_attempts: number;
  books: MasteryBookItem[];
};

export type DueDeckItem = {
  id: number;
  title: string;
  book_id: number | null;
  due: number;
  new: number;
  total: number;
  mastered: number;
};

export type DueFlashcardsWidgetData = {
  due_count: number;
  total_cards: number;
  mastered_cards: number;
  deck_count: number;
  decks: DueDeckItem[];
};

export type RecentExamItem = {
  id: string;
  title: string;
  book_id: number | null;
  exam_type: string;
  status: string;
  score: number | null;
  scale: number;
  created_at: string | null;
  submitted_at: string | null;
};

export type RecentExamsWidgetData = {
  active_count: number;
  submitted_count: number;
  total_count: number;
  avg_readiness_pct: number | null;
  items: RecentExamItem[];
};

export type MistakeItemLite = {
  id: number;
  book_id: number | null;
  book_title: string | null;
  chapter_title: string | null;
  topic_tag: string | null;
  error_tag: string | null;
  status: string;
  printed_page_number: number | null;
};

export type MistakesWidgetData = {
  unresolved_count: number;
  open_count: number;
  practiced_count: number;
  mastered_count: number;
  items: MistakeItemLite[];
};

export type SavedNotebookItem = {
  id: number;
  title: string;
  book_id: number | null;
  block_count: number;
  updated_at?: string | null;
};

export type SavedNotebookWidgetData = {
  notebook_count: number;
  recent_blocks_count: number;
  items: SavedNotebookItem[];
};

export type PlanQuotaWidgetData = {
  plan_code: string;
  plan_title: string;
  tokens_total: number;
  tokens_remaining: number;
  tokens_used_total: number;
  tokens_used_today: number;
  remaining_pct: number | null;
  expires_at: string | null;
  days_left: number | null;
  credit_ledger_ready?: boolean;
};

export type SmartSuggestionEntry = {
  kind: string;
  label_fa: string;
  label_en: string;
  href: string | null;
  action: "link" | "continue_exam" | "continue_chat";
  target_id: string | null;
};

export type PodcastEpisodeLite = {
  id: number;
  title: string;
  status: string;
  duration_seconds: number | null;
  book_id: number | null;
};

export type SmartSuggestionsWidgetData = {
  streak: {
    current_days: number;
    active_last_7_days: number;
    last_active_date: string | null;
    active_today: boolean;
  };
  podcast_enabled: boolean;
  recent_podcasts: PodcastEpisodeLite[];
  suggestions: SmartSuggestionEntry[];
};

export type DashboardWidgetRecord = {
  key: WidgetKey;
  title_fa: string;
  title_en: string;
  description_fa: string;
  icon: string;
  category: string;
  required_capability: string | null;
  is_pinned: boolean;
  visible: boolean;
  column: 1 | 2 | 3;
  span: 1 | 2 | 3;
  order: number;
  data: Record<string, unknown>;
};

export type DashboardWidgetsPayload = {
  role: string;
  plan_code: string;
  customized: boolean;
  hidden_keys: string[];
  active_capabilities: Record<string, boolean>;
  widgets: DashboardWidgetRecord[];
  generated_at: string;
};

export type LayoutSaveItem = {
  key: string;
  visible: boolean;
  column: 1 | 2 | 3;
  order: number;
};

export type AdminWidgetRoleOverride = {
  role_code: string;
  is_enabled: boolean;
  is_pinned: boolean;
  column_index: 1 | 2 | 3;
  sort_order: number;
};

export type AdminWidgetDefinition = {
  key: string;
  title_fa: string;
  title_en: string;
  description_fa: string;
  icon: string;
  category: string;
  required_capability: string | null;
  required_capability_enabled: boolean | null;
  is_enabled: boolean;
  is_pinned: boolean;
  default_column: 1 | 2 | 3;
  default_span: 1 | 2 | 3;
  default_order: number;
  allowed_roles: string[];
  allowed_plans: string[];
  role_overrides: AdminWidgetRoleOverride[];
  updated_at: string | null;
};

export type AdminWidgetPreviewItem = {
  key: string;
  title_fa: string;
  visible: boolean;
  hidden_reason: string | null;
  is_pinned: boolean;
  column: 1 | 2 | 3;
  span: 1 | 2 | 3;
  order: number;
};

export type AdminWidgetsPayload = {
  widgets: AdminWidgetDefinition[];
  known_roles: string[];
  known_plans: Array<{ code: string; name: string }>;
  capabilities: Array<{ key: string; title_fa: string; is_enabled: boolean }>;
  preview: AdminWidgetPreviewItem[] | null;
};

export async function fetchDashboardWidgets(signal?: AbortSignal): Promise<DashboardWidgetsPayload> {
  const res = await fetch("/api/v1/dashboard/widgets", {
    credentials: "same-origin",
    cache: "no-store",
    signal,
  });
  const body = await res.json().catch(() => null);
  if (!res.ok || !body || !Array.isArray((body as DashboardWidgetsPayload).widgets)) {
    throw new Error(detailToMessage(body, "بارگذاری ویجت‌های داشبورد ناموفق بود."));
  }
  return body as DashboardWidgetsPayload;
}

async function mutationHeaders(): Promise<Record<string, string>> {
  const headers: Record<string, string> = { "Content-Type": "application/json" };
  const csrf = await ensureCsrfToken().catch(() => null);
  if (csrf) headers["X-CSRF-Token"] = csrf;
  return headers;
}

export async function saveDashboardLayout(items: LayoutSaveItem[]): Promise<DashboardWidgetsPayload> {
  const res = await fetch("/api/v1/dashboard/layout", {
    method: "PUT",
    credentials: "same-origin",
    headers: await mutationHeaders(),
    body: JSON.stringify({ items }),
  });
  const body = await res.json().catch(() => null);
  if (!res.ok || !body || !Array.isArray((body as DashboardWidgetsPayload).widgets)) {
    throw new Error(detailToMessage(body, "ذخیرهٔ چیدمان داشبورد ناموفق بود."));
  }
  return body as DashboardWidgetsPayload;
}

export async function resetDashboardLayout(): Promise<DashboardWidgetsPayload> {
  const res = await fetch("/api/v1/dashboard/layout/reset", {
    method: "POST",
    credentials: "same-origin",
    headers: await mutationHeaders(),
  });
  const body = await res.json().catch(() => null);
  if (!res.ok || !body || !Array.isArray((body as DashboardWidgetsPayload).widgets)) {
    throw new Error(detailToMessage(body, "بازنشانی چیدمان داشبورد ناموفق بود."));
  }
  return body as DashboardWidgetsPayload;
}
