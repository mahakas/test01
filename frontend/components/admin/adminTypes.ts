import type { PaymentTransactionItem, StudentUser, TokenUsageLogItem } from "@/lib/types";

export type BookStatus = {
  id: number;
  title: string;
  grade_number?: number;
  major_code?: string | null;
  branch_code?: string | null;
  academic_year_id?: number | null;
  edition_label?: string | null;
  print_year?: number | null;
  publisher?: string | null;
  source_checksum?: string | null;
  total_pdf_pages: number;
  status: string;
  pages: Record<string, number>;
  catalog_status?: string;
  approved_at?: string | null;
  qa_reviewed_by?: string | null;
  qa_note?: string | null;
  is_published?: boolean;
  qa_ready_to_approve?: boolean;
  visual_pages_count?: number;
};

export type QaQueueScope = "pending" | "ready_to_approve" | "rejected" | "approved" | "all";
export type BookQaDecisionAction = "approve" | "reject" | "unpull";

export type BookQaDecisionItem = {
  id: number;
  book_id: number;
  pdf_page_index: number | null;
  decision: string;
  previous_status: string | null;
  new_status: string | null;
  previous_catalog_status: string | null;
  new_catalog_status: string | null;
  note: string | null;
  reviewer_actor: string;
  reviewer_user_id: string | null;
  pages_done_count: number;
  pages_needs_review_count: number;
  pages_failed_count: number;
  created_at: string | null;
};

export type BookQaQueueItem = BookStatus & {
  last_decision?: BookQaDecisionItem | null;
};

export type BookQaQueuePayload = {
  scope: QaQueueScope;
  policy: string;
  published_catalog_statuses: string[];
  summary: {
    total: number;
    pending: number;
    ready_to_approve: number;
    rejected: number;
    approved: number;
    ingesting: number;
    failed: number;
  };
  items: BookQaQueueItem[];
};

export type CurriculumBranchOption = {
  code: string;
  title: string;
  min_grade: number;
  max_grade: number;
};
export type CurriculumFieldOption = {
  code: string;
  title: string;
  branch_code: string;
  branch_title: string;
};
export type CurriculumSubjectOption = { code: string; title: string; description?: string | null };

export type VisualElement = {
  label?: string;
  type?: string;
  scientific_description?: string;
};

export type AdminPageItem = {
  pdf_page_index: number;
  printed_page_number: number | null;
  chapter_number: number | null;
  chapter_title: string | null;
  status: string;
  warnings: string[];
  markdown_content: string;
  original_markdown_content?: string | null;
  visual_elements: VisualElement[];
  extraction_model: string | null;
  edited_by_human: boolean;
  error_message: string | null;
  image_url: string | null;
};

export type NormalizedBbox = {
  x: number;
  y: number;
  w: number;
  h: number;
  page_width_pt?: number;
  page_height_pt?: number;
};

export type ExtractedFormulaItem = {
  id: number;
  book_id: number;
  pdf_page_index: number;
  sequence_index: number;
  latex: string;
  raw_text: string;
  is_display: boolean;
  label: string | null;
  variables: string[];
  bbox: NormalizedBbox | null;
  confidence: number;
  source_kind: string;
  needs_review: boolean;
};

export type ExtractedTableItem = {
  id: number;
  book_id: number;
  pdf_page_index: number;
  sequence_index: number;
  caption: string | null;
  headers: string[];
  rows: string[][];
  row_count: number;
  col_count: number;
  bbox: NormalizedBbox | null;
  confidence: number;
  source_kind: string;
  needs_review: boolean;
};

export type ExtractedChartItem = {
  id: number;
  book_id: number;
  pdf_page_index: number;
  sequence_index: number;
  chart_type: string;
  title: string | null;
  x_axis_label: string | null;
  y_axis_label: string | null;
  series: Record<string, unknown>[];
  description_fa: string;
  bbox: NormalizedBbox | null;
  confidence: number;
  source_kind: string;
  needs_review: boolean;
};

export type BookStructuredArtifactsPayload = {
  book_id: number;
  page_index: number | null;
  summary: {
    formulas: number;
    tables: number;
    charts: number;
  };
  formulas: ExtractedFormulaItem[];
  tables: ExtractedTableItem[];
  charts: ExtractedChartItem[];
};

export type PdfIsolationStatus = {
  enabled: boolean;
  worker_script_exists: boolean;
  worker_script: string;
  timeout_seconds: number;
  max_memory_mb: number;
  max_cpu_seconds: number;
  env_stripped: boolean;
  process_group_kill: boolean;
};

export type ClientDocumentFormat =
  | "pdf"
  | "markdown"
  | "json"
  | "html"
  | "docx"
  | "pptx"
  | "xlsx"
  | "zip"
  | "unknown";

export const CLIENT_FORMAT_LABELS: Record<ClientDocumentFormat, string> = {
  pdf: "PDF",
  markdown: "Markdown",
  json: "JSON",
  html: "HTML",
  docx: "Word (.docx)",
  pptx: "PowerPoint (.pptx)",
  xlsx: "Excel (.xlsx)",
  zip: "بستهٔ ZIP (.zip)",
  unknown: "ناشناخته",
};

export const MAX_UPLOAD_BYTES = 100 * 1024 * 1024;
export const ADMIN_TOKEN_KEY = "iran_tutor_admin_token";

export function detectClientFileFormat(file: File | null): ClientDocumentFormat {
  if (!file) return "pdf";
  const name = file.name.toLowerCase();
  if (name.endsWith(".pdf")) return "pdf";
  if (name.endsWith(".md") || name.endsWith(".markdown")) return "markdown";
  if (name.endsWith(".json")) return "json";
  if (name.endsWith(".html") || name.endsWith(".htm")) return "html";
  if (name.endsWith(".docx")) return "docx";
  if (name.endsWith(".pptx")) return "pptx";
  if (name.endsWith(".xlsx")) return "xlsx";
  if (name.endsWith(".zip")) return "zip";
  const mime = (file.type || "").toLowerCase();
  if (mime.includes("pdf")) return "pdf";
  if (mime.includes("markdown")) return "markdown";
  if (mime.includes("json")) return "json";
  if (mime.includes("html")) return "html";
  if (mime.includes("wordprocessingml")) return "docx";
  if (mime.includes("presentationml")) return "pptx";
  if (mime.includes("spreadsheetml")) return "xlsx";
  if (mime === "application/zip" || mime === "application/x-zip-compressed") return "zip";
  return "unknown";
}

export function readStoredAdminToken(): string | null {
  if (typeof window === "undefined") return null;
  try {
    return window.sessionStorage.getItem(ADMIN_TOKEN_KEY);
  } catch {
    return null;
  }
}

export function storeAdminToken(token: string | null): void {
  if (typeof window === "undefined") return;
  try {
    if (token) {
      window.sessionStorage.setItem(ADMIN_TOKEN_KEY, token);
    } else {
      window.sessionStorage.removeItem(ADMIN_TOKEN_KEY);
    }
  } catch {
    // ignore storage restriction
  }
}

export function buildAuthHeaders(token: string | null): Record<string, string> {
  if (!token) return {};
  return {
    Authorization: `Bearer ${token}`,
    "X-Admin-Token": token,
  };
}

export const statusLabel: Record<string, string> = {
  done: "تأییدشده",
  needs_review: "نیازمند بازبینی",
  failed: "خطا",
  pending: "در انتظار",
};

export const catalogStatusLabel: Record<string, string> = {
  pending_review: "در انتظار تأیید QA",
  legacy_unverified: "قدیمی (تأییدنشده)",
  approved: "تأییدشده (منتشرشده)",
  demo: "نسخهٔ نمایشی (منتشرشده)",
  rejected: "ردشده در QA",
};

export const qaDecisionLabel: Record<string, string> = {
  approved: "تأیید و انتشار کتاب",
  rejected: "رد کتاب در QA",
  unpulled: "لغو انتشار (بازگشت به صف QA)",
  page_approved: "تأیید صفحه",
  page_flagged: "پرچم‌گذاری صفحه برای بازبینی",
};

export type BillingSettingsData = {
  token_price_per_1k_toman: number;
  starter_tokens: number;
  starter_duration_days: number;
  starter_storage_bytes?: number;
};

export type AdminUserSessionRow = {
  id: string;
  user_agent: string | null;
  ip_address: string | null;
  is_active: boolean;
  last_seen_at: string | null;
  expires_at: string | null;
  revoked_at: string | null;
  created_at: string | null;
};

export type AdminUsersSummary = {
  total_users: number;
  active_users: number;
  paid_users: number;
  total_tokens_used: number;
  total_used_value_toman: number;
  total_revenue_toman: number;
};

export type AdminUsageActionSummary = {
  action: string;
  count: number;
  prompt_tokens: number;
  completion_tokens: number;
  total_tokens: number;
  cost_toman: number;
};

export type AdminUsageDailyItem = {
  date: string;
  requests: number;
  total_tokens: number;
  cost_toman: number;
};

export type AdminUsageLogRow = TokenUsageLogItem & {
  book_title?: string | null;
};

export type AdminUserUsageReport = {
  user: StudentUser;
  token_price_per_1k_toman: number;
  by_action: AdminUsageActionSummary[];
  daily: AdminUsageDailyItem[];
  logs: AdminUsageLogRow[];
  transactions: PaymentTransactionItem[];
};

export const actionLabels: Record<string, string> = {
  tutor_ask: "پرسش متنی از معلم",
  tutor_image: "آپلود و تحلیل تصویر",
  tutor_audio: "آپلود/ضبط صدا",
  exam_create: "ساخت آزمون زمان‌دار",
};

export const providerLabels: Record<string, string> = {
  demo: "درگاه آزمایشی",
  zarinpal: "زرین‌پال",
  admin_grant: "تخصیص مدیر",
};

export function formatFaNumber(value: number) {
  try {
    return new Intl.NumberFormat("fa-IR").format(value);
  } catch {
    return String(value);
  }
}

export function formatFaDateTime(iso?: string | null) {
  if (!iso) return "—";
  try {
    return new Date(iso).toLocaleString("fa-IR", {
      dateStyle: "short",
      timeStyle: "short",
    });
  } catch {
    return iso;
  }
}

export function formatFaDate(isoDate: string) {
  try {
    return new Date(`${isoDate}T00:00:00Z`).toLocaleDateString("fa-IR", {
      dateStyle: "medium",
    });
  } catch {
    return isoDate;
  }
}

// The tab lives in the `?tab=` query parameter so every admin section is a stable,
// deep-linkable URL: refresh, back/forward and new-tab all land on the same section.
// Programmatic jumps (quick actions, search, post-login defaults) go through
// `setAdminTab`, which pushes the URL instead of only flipping local state — the
// client component is not remounted by a search-param change, so auth and loaded
