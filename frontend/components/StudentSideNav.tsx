"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  Activity,
  BookOpen,
  BookOpenCheck,
  Calculator,
  ChevronDown,
  GraduationCap,
  Home,
  Layers,
  Library,
  Mic,
  NotebookPen,
  Route,
  Search,
  Trash2,
  XCircle,
  type LucideIcon,
} from "lucide-react";
import { useId, useState } from "react";
import { formatNumber } from "@/lib/i18n";

type StudentSideNavProps = {
  lang: "fa" | "en";
  /** Capability gating, computed by the caller from /api/v1/capabilities/me. */
  enabled: {
    chat: boolean;
    quiz: boolean;
    flashcards: boolean;
    mistake_bank: boolean;
    mastery_path: boolean;
    deep_solve: boolean;
    learning_notebook: boolean;
    living_book: boolean;
    audio_podcast: boolean;
  };
  isAuthenticated: boolean;
  examHistoryCount: number;
  /** Close the mobile drawer after any navigation. */
  onAfterNavigate: () => void;
  onOpenTutor: () => void;
  onOpenExams: () => void;
  onOpenChatSearch: () => void;
  onOpenChatBin: () => void;
};

type RouteItem = { kind: "route"; href: string; icon: LucideIcon; label: string };
type ActionItem = {
  kind: "action";
  icon: LucideIcon;
  label: string;
  onAction: () => void;
  badge?: string;
};
type NavItem = RouteItem | ActionItem;
type NavArea = { id: string; title: string; items: NavItem[] };

// Student tools stay grouped by intent. Groups collapse to keep the rail quiet;
// the group containing the current route opens automatically.
export default function StudentSideNav({
  lang,
  enabled,
  isAuthenticated,
  examHistoryCount,
  onAfterNavigate,
  onOpenTutor,
  onOpenExams,
  onOpenChatSearch,
  onOpenChatBin,
}: StudentSideNavProps) {
  const pathname = usePathname();
  const en = lang === "en";
  const navId = useId();
  const areas: NavArea[] = [
    {
      id: "teacher",
      title: en ? "My Teacher" : "معلم من",
      items: [
        ...(enabled.chat
          ? [
              {
                kind: "action",
                icon: BookOpen,
                label: en ? "Personal Tutor" : "معلم خصوصی",
                onAction: onOpenTutor,
              } as ActionItem,
            ]
          : []),
        ...(isAuthenticated
          ? [
              {
                kind: "action",
                icon: Search,
                label: en ? "Search chats" : "جستجوی گفت‌وگوها",
                onAction: onOpenChatSearch,
              } as ActionItem,
              {
                kind: "action",
                icon: Trash2,
                label: en ? "Recycle Bin" : "سطل بازیافت",
                onAction: onOpenChatBin,
              } as ActionItem,
            ]
          : []),
      ],
    },
    {
      id: "learning",
      title: en ? "Learning" : "یادگیری",
      items: [
        ...(enabled.living_book
          ? [{ kind: "route", href: "/living-book", icon: BookOpenCheck, label: en ? "Living book" : "کتاب زنده فصل" } as RouteItem]
          : []),
        ...(enabled.learning_notebook
          ? [{ kind: "route", href: "/notebook", icon: NotebookPen, label: en ? "Notebook" : "دفترچهٔ یادداشت" } as RouteItem]
          : []),
        ...(enabled.audio_podcast
          ? [{ kind: "route", href: "/podcast", icon: Mic, label: en ? "Podcast" : "پادکست آموزشی" } as RouteItem]
          : []),
        {
          kind: "route",
          href: "/#today-class",
          icon: Library,
          label: en ? "Textbooks" : "کتاب‌های درسی",
        } as RouteItem,
      ],
    },
    {
      id: "practice",
      title: en ? "Practice" : "تمرین",
      items: [
        ...(enabled.quiz
          ? [
              {
                kind: "action",
                icon: GraduationCap,
                label: en ? "My Exams" : "آزمون‌های من",
                onAction: onOpenExams,
                badge:
                  examHistoryCount > 0 ? formatNumber(examHistoryCount, lang) : undefined,
              } as ActionItem,
            ]
          : []),
        ...(enabled.flashcards
          ? [{ kind: "route", href: "/flashcards", icon: Layers, label: en ? "Flashcards" : "فلش‌کارت‌ها" } as RouteItem]
          : []),
        ...(enabled.mistake_bank
          ? [{ kind: "route", href: "/mistakes", icon: XCircle, label: en ? "Mistake bank" : "بانک اشتباهات" } as RouteItem]
          : []),
        ...(enabled.deep_solve
          ? [{ kind: "route", href: "/deep-solve", icon: Calculator, label: en ? "Deep solve" : "حل گام‌به‌گام" } as RouteItem]
          : []),
      ],
    },
    {
      id: "progress",
      title: en ? "Progress" : "پیشرفت",
      items: [
        { kind: "route", href: "/analytics", icon: Activity, label: en ? "Learning analytics" : "تحلیل یادگیری" } as RouteItem,
        { kind: "route", href: "/progress", icon: GraduationCap, label: en ? "My learning progress" : "پیشرفت آموزشی من" } as RouteItem,
        ...(enabled.mastery_path
          ? [{ kind: "route", href: "/mastery", icon: Route, label: en ? "Mastery path" : "مسیر تسلط" } as RouteItem]
          : []),
      ],
    },
  ].filter((area) => area.items.length > 0);

  const activeArea = areas.find((area) =>
    area.items.some((item) => item.kind === "route" && pathname === item.href),
  )?.id ?? null;
  const [manualExpansion, setManualExpansion] = useState<{
    pathname: string;
    areaId: string | null;
  } | null>(null);
  const openArea = manualExpansion?.pathname === pathname
    ? manualExpansion.areaId
    : activeArea;
  const classroomActive = pathname === "/";

  return (
    <nav className="student-side-nav" aria-label={en ? "Student navigation" : "ناوبری دانش‌آموز"}>
      <Link
        href="/"
        className={`sidebar-item student-sidebar-home${classroomActive ? " active" : ""}`}
        onClick={onAfterNavigate}
        aria-current={classroomActive ? "page" : undefined}
      >
        <Home size={17} aria-hidden="true" />
        <span>{en ? "Classroom" : "کلاس درس"}</span>
      </Link>
      {areas.map((area) => {
        const isOpen = openArea === area.id;
        const isActive = activeArea === area.id;
        const panelId = `${navId}-${area.id}`;
        return (
          <section className={`sidebar-nav-group${isActive ? " is-active" : ""}`} key={area.id}>
            <button
              type="button"
              className="sidebar-section-toggle"
              aria-expanded={isOpen}
              aria-controls={panelId}
              onClick={() => setManualExpansion({
                pathname,
                areaId: isOpen ? null : area.id,
              })}
            >
              <span>{area.title}</span>
              <ChevronDown size={15} aria-hidden="true" />
            </button>
            <div id={panelId} className="sidebar-section-items" hidden={!isOpen}>
              {area.items.map((item) => {
                const Icon = item.icon;
                const itemIsActive = item.kind === "route" && pathname === item.href;
                const className = `sidebar-item${itemIsActive ? " active" : ""}`;
                return item.kind === "route" ? (
                  <Link
                    key={item.href}
                    href={item.href}
                    className={className}
                    onClick={onAfterNavigate}
                    aria-current={itemIsActive ? "page" : undefined}
                  >
                    <Icon size={17} aria-hidden="true" />
                    <span>{item.label}</span>
                  </Link>
                ) : (
                  <button
                    key={item.label}
                    type="button"
                    className={className}
                    onClick={item.onAction}
                  >
                    <Icon size={17} aria-hidden="true" />
                    <span>{item.label}</span>
                    {item.badge && <span className="side-badge">{item.badge}</span>}
                  </button>
                );
              })}
            </div>
          </section>
        );
      })}
    </nav>
  );
}
