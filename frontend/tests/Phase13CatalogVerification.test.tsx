import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import AdminCatalogManager from "@/components/AdminCatalogManager";
import AdminCatalogVerificationPanel from "@/components/AdminCatalogVerificationPanel";
import AdminEducationIndex from "@/components/AdminEducationIndex";
import AcademicProfilePicker from "@/components/AcademicProfilePicker";

const appState = vi.hoisted(() => ({ authFetch: vi.fn(), lang: "fa" as "fa" | "en" }));
vi.mock("@/components/AppProvider", () => ({
  useAppContext: () => ({
    authFetch: appState.authFetch,
    preferences: { general: { language: appState.lang } },
  }),
}));

beforeEach(() => {
  vi.restoreAllMocks();
  sessionStorage.clear();
  window.history.replaceState(null, "", "/");
  appState.lang = "fa";
});

describe("Phase 13 — Iran Education Catalog verification UI", () => {
  it("AdminCatalogManager renders safe clickable official URL links and blocks javascript: URLs", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => {
        if (url.startsWith("/api/v1/admin/catalog/textbooks")) {
          return new Response(
            JSON.stringify({
              items: [
                {
                  id: 1,
                  title_fa: "ریاضی دهم",
                  grade_title: "دهم",
                  national_code: "110205",
                  source_url: "https://chap.sch.ir/books/110205",
                  is_official_domain: true,
                  validity_status: "active",
                },
                {
                  id: 2,
                  title_fa: "کتاب با لینک ناامن",
                  grade_title: "دهم",
                  national_code: null,
                  source_url: "javascript:alert(1)",
                  is_official_domain: false,
                  validity_status: "needs_verification",
                },
              ],
              total: 2,
              page: 1,
              page_size: 25,
            }),
            { status: 200, headers: { "Content-Type": "application/json" } }
          );
        }
        return new Response(JSON.stringify({ items: [], total: 0, page: 1, page_size: 200 }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      })
    );

    render(
      <AdminCatalogManager
        kind="textbooks"
        authHeaders={{ "X-Admin-Token": "tok" }}
        onUnauthorized={vi.fn()}
      />
    );

    await waitFor(() => expect(screen.getByText("ریاضی دهم")).toBeInTheDocument());
    const link = screen.getByRole("link", { name: /chap\.sch\.ir/i });
    expect(link).toHaveAttribute("href", "https://chap.sch.ir/books/110205");
    expect(link).toHaveAttribute("target", "_blank");
    expect(link).toHaveAttribute("rel", "noopener noreferrer");
    expect(screen.getByText("رسمی")).toBeInTheDocument();
    expect(screen.getByText("لینک نامعتبر")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /راستی‌آزمایی و ورود رسمی/ })).toHaveAttribute(
      "href",
      "/admin/education/verification"
    );

    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: /افزودن/ }));
    expect(screen.getByPlaceholderText("https://chap.sch.ir/books/...")).toHaveAttribute("type", "url");
  });

  it("AdminEducationIndex surfaces live verification quick stats when present in overview", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => {
        if (url === "/api/v1/admin/auth/session") {
          return new Response(JSON.stringify({ authenticated: true }), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
        }
        if (url === "/api/v1/admin/catalog/overview") {
          return new Response(
            JSON.stringify({
              counts: { grades: 12, textbooks: 211 },
              verification: {
                textbooks_total: 211,
                missing_national_code: 211,
                missing_source_url: 211,
                needs_verification_textbooks: 211,
                needs_verification_programs: 118,
                program_availability_total: 118,
                needs_verification_textbooks_pct: 100,
                needs_verification_programs_pct: 100,
                import_runs: 2,
              },
            }),
            { status: 200, headers: { "Content-Type": "application/json" } }
          );
        }
        return new Response(null, { status: 404 });
      })
    );

    render(<AdminEducationIndex />);
    await waitFor(() =>
      expect(screen.getByText(/کتاب‌های بدون کد رسمی: 211 از 211/)).toBeInTheDocument()
    );
    expect(screen.getByText(/اجراهای ورود: 2/)).toBeInTheDocument();
  });

  it("AdminCatalogVerificationPanel renders audit summary and executes dry-run + commit import", async () => {
    const user = userEvent.setup();
    let importCalls = 0;

    const summaryPayload = {
      academic_year: { id: 1, code: "1405-1406", title: "سال تحصیلی ۱۴۰۵–۱۴۰۶", is_active: true },
      textbooks: {
        total: 211,
        with_national_code: 0,
        missing_national_code: 211,
        code_coverage_pct: 0,
        with_source_url: 0,
        missing_source_url: 211,
        url_coverage_pct: 0,
        official_domain_urls: 0,
        active: 0,
        needs_verification: 211,
        unknown: 0,
        needs_verification_pct: 100,
        vocational_specialist_count: 0,
        branch_common_count: 30,
        unassigned_grade_count: 1,
      },
      programs: {
        total: 122,
        theoretical_total: 4,
        tvo_total: 44,
        kardanesh_total: 74,
        tracked_availability: 118,
        missing_availability: 4,
        active: 0,
        needs_verification: 118,
        stopped_development: 0,
        redesigned: 0,
        unknown: 0,
        needs_verification_pct: 100,
        with_source_url: 0,
        official_domain_urls: 0,
        tvo_with_specialist_books: 0,
        kardanesh_with_specialist_books: 0,
      },
      grade_coverage: [
        {
          grade_id: 10,
          grade_number: 10,
          title: "دهم",
          textbooks_total: 38,
          with_national_code: 0,
          missing_national_code: 38,
          with_source_url: 0,
          needs_verification: 38,
        },
      ],
      branch_coverage: [
        {
          branch_id: 2,
          code: "technical_vocational",
          title: "فنی‌وحرفه‌ای",
          programs_total: 44,
          programs_active: 0,
          programs_needs_verification: 44,
          programs_untracked: 0,
          common_textbooks: 30,
          program_textbooks: 0,
          programs_with_specialist_books: 0,
        },
      ],
      ground_coverage: [],
      duplicate_national_codes: [],
      recent_import_runs: [
        {
          id: 1,
          catalog_key: "darsyar_iran_education_catalog_1405-1406",
          academic_year_code: "1405-1406",
          source_key: "owner_md",
          source_title: "فهرست مالک",
          source_url: null,
          status: "success",
          started_at: "2026-12-06T10:00:00Z",
          finished_at: "2026-12-06T10:00:01Z",
          stats: { textbooks: 211, availability_rows: 118 },
          notes: "seed اولیه",
        },
      ],
      ready_for_zero_gap: false,
      official_domains: ["chap.sch.ir", "oerp.ir"],
      official_portals: [
        {
          key: "chap_sch_ir",
          title: "پایگاه کتاب‌های درسی",
          authority: "وزارت آموزش‌وپرورش",
          url: "https://chap.sch.ir/",
          scope: "کد رسمی کتاب",
        },
      ],
    };

    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        if (url === "/api/v1/admin/auth/session") {
          return new Response(JSON.stringify({ authenticated: true }), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
        }
        if (url.startsWith("/api/v1/admin/catalog/verification/summary")) {
          return new Response(JSON.stringify(summaryPayload), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
        }
        if (url === "/api/v1/admin/catalog/import" && init?.method === "POST") {
          importCalls += 1;
          const body = JSON.parse(String(init.body));
          if (body.dry_run) {
            return new Response(
              JSON.stringify({
                valid: true,
                dry_run: true,
                academic_year_code: "1405-1406",
                catalog_key: "darsyar_iran_education_catalog_1405-1406",
                stats: { textbooks_updated: 3, programs_updated: 2, links_created: 1 },
                errors: [],
                import_run: null,
              }),
              { status: 200, headers: { "Content-Type": "application/json" } }
            );
          }
          return new Response(
            JSON.stringify({
              valid: true,
              dry_run: false,
              academic_year_code: "1405-1406",
              catalog_key: "darsyar_iran_education_catalog_1405-1406",
              stats: { textbooks_updated: 3, programs_updated: 2, links_created: 1 },
              errors: [],
              import_run: {
                id: 7,
                catalog_key: "darsyar_iran_education_catalog_1405-1406",
                academic_year_code: "1405-1406",
                source_key: "chap",
                source_title: "chap.sch.ir",
                source_url: "https://chap.sch.ir/",
                status: "success",
                started_at: "2026-12-06T12:00:00Z",
                finished_at: "2026-12-06T12:00:02Z",
                stats: { textbooks_updated: 3, programs_updated: 2, links_created: 1 },
                notes: "test",
              },
            }),
            { status: 200, headers: { "Content-Type": "application/json" } }
          );
        }
        return new Response(null, { status: 404 });
      })
    );

    render(<AdminCatalogVerificationPanel />);
    await waitFor(() => expect(screen.getByText(/پوشش کد رسمی کتاب/)).toBeInTheDocument());
    expect(screen.getByText(/فنی‌وحرفه‌ای: 44 · کاردانش: 74 · نظری: 4/)).toBeInTheDocument();
    expect(screen.getByText("seed اولیه")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /پیش‌نمایش آزمایشی/ }));
    await waitFor(() =>
      expect(screen.getByText(/هیچ تغییری در پایگاه داده ثبت نشده است/)).toBeInTheDocument()
    );
    expect(screen.getByTestId("import-result-box")).toHaveTextContent("~3 کتاب");

    await user.click(screen.getByRole("button", { name: /ثبت نهایی و ثبت گزارش اجرا/ }));
    await waitFor(() => expect(screen.getByText(/شناسهٔ اجرا: #7/)).toBeInTheDocument());
    expect(importCalls).toBe(2);
  });

  it("AcademicProfilePicker previews specialist and common textbooks with official links", async () => {
    appState.authFetch = vi.fn(async (url: string) => {
      if (url.includes("/academic-profile")) {
        return {
          ok: true,
          json: () =>
            Promise.resolve({
              profile: { exists: false },
              options: {
                grades: [{ number: 11, title: "یازدهم", requires_track: true }],
                branches: [
                  {
                    code: "technical_vocational",
                    title: "فنی‌وحرفه‌ای",
                    min_grade: 10,
                    max_grade: 12,
                    uses_grounds: true,
                  },
                ],
                grounds: [{ branch_code: "technical_vocational", code: "industry", title: "صنعت" }],
                programs: [
                  {
                    branch_code: "technical_vocational",
                    ground_code: "industry",
                    code: "tec-industry-شبکه",
                    title: "شبکه و نرم‌افزار رایانه",
                    is_theoretical: false,
                    validity_status: "active",
                  },
                ],
              },
            }),
        };
      }
      if (url.includes("/api/v1/curriculum/catalog-textbooks")) {
        return {
          ok: true,
          json: () =>
            Promise.resolve({
              total: 2,
              specialist_count: 1,
              common_count: 1,
              items: [
                {
                  id: 10,
                  slug: "g11-tvo-db",
                  title_fa: "توسعه برنامه‌سازی و پایگاه داده",
                  national_code: "211287",
                  source_url: "https://chap.sch.ir/books/211287",
                  scope_level: "program_specialist",
                  validity_status: "active",
                  is_mandatory: true,
                  has_ready_edition: true,
                },
                {
                  id: 11,
                  slug: "g11-tvo-farsi",
                  title_fa: "فارسی ۲",
                  national_code: "211101",
                  source_url: null,
                  scope_level: "branch_common",
                  validity_status: "active",
                  is_mandatory: true,
                  has_ready_edition: false,
                },
              ],
            }),
        };
      }
      return { ok: false, json: () => Promise.resolve({ detail: "not found" }) };
    });

    const user = userEvent.setup();
    render(<AcademicProfilePicker />);
    await waitFor(() => expect(screen.getByText("پایهٔ تحصیلی (الزامی)")).toBeInTheDocument());

    await user.selectOptions(screen.getAllByRole("combobox")[0], "11");
    await user.selectOptions(screen.getAllByRole("combobox")[1], "technical_vocational");
    await user.selectOptions(screen.getAllByRole("combobox")[2], "industry");
    await user.selectOptions(screen.getAllByRole("combobox")[3], "tec-industry-شبکه");

    await waitFor(() =>
      expect(screen.getByTestId("academic-picker-textbooks")).toBeInTheDocument()
    );
    expect(screen.getByText("توسعه برنامه‌سازی و پایگاه داده")).toBeInTheDocument();
    expect(screen.getByText("تخصصی")).toBeInTheDocument();
    expect(screen.getByText("آمادهٔ مطالعه")).toBeInTheDocument();
    expect(screen.getByText("211287")).toBeInTheDocument();
    expect(screen.getByText("فارسی ۲")).toBeInTheDocument();
    expect(screen.getByText("مشترک")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /منبع رسمی/ })).toHaveAttribute(
      "href",
      "https://chap.sch.ir/books/211287"
    );
  });
});
