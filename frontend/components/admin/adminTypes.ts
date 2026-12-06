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

export const MAX_UPLOAD_BYTES = 100 * 1024 * 1024;
export const ADMIN_TOKEN_KEY = "iran_tutor_admin_token";

export function detectClientFileFormat(file: File | null): "pdf" | "markdown" | "json" | "html" | "unknown" {
  if (!file) return "pdf";
  const name = file.name.toLowerCase();
  if (name.endsWith(".pdf")) return "pdf";
  if (name.endsWith(".md") || name.endsWith(".markdown")) return "markdown";
  if (name.endsWith(".json")) return "json";
  if (name.endsWith(".html") || name.endsWith(".htm")) return "html";
  const mime = (file.type || "").toLowerCase();
  if (mime.includes("pdf")) return "pdf";
  if (mime.includes("markdown")) return "markdown";
  if (mime.includes("json")) return "json";
  if (mime.includes("html")) return "html";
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
