"use client";

import type React from "react";
import Link from "next/link";
import {
  Clock3,
  Coins,
  LogIn,
  MessageSquare,
  Pin,
  Plus,
  ShieldCheck,
  X,
} from "lucide-react";
import AccountAvatar from "@/components/AccountAvatar";
import AccountMenu from "@/components/AccountMenu";
import RecentChatMenu from "@/components/RecentChatMenu";
import StudentSideNav from "@/components/StudentSideNav";
import { formatDateTime, formatNumber } from "@/lib/i18n";
import type { ChatSessionSummary, ExamSummary, StudentUser } from "@/lib/types";

export type StudentSidebarProps = {
  lang: "fa" | "en";
  tz: string;
  sidebarOpen: boolean;
  setSidebarOpen: React.Dispatch<React.SetStateAction<boolean>>;
  sidebarCloseRef: React.RefObject<HTMLButtonElement | null>;
  sidebarRef: React.RefObject<HTMLElement | null>;
  closeSidebar: () => void;
  resetChat: () => void;
  capabilityMenuEnabled: (key: string) => boolean;
  bookId: string;
  setExamSetupOpen: React.Dispatch<React.SetStateAction<boolean>>;
  openExamHistory: () => Promise<void>;
  visibleExamHistory: ExamSummary[];
  currentUser: StudentUser | null;
  historyLoading: boolean;
  visibleChatHistory: ChatSessionSummary[];
  activeChatId: string | null;
  openChatSession: (sessionId: string) => Promise<void>;
  sidebarMenuBusy: boolean;
  toggleChatPin: (chatId: string, pinned: boolean) => Promise<void>;
  setRenamingChat: React.Dispatch<
    React.SetStateAction<{ id: string; title: string; draft: string } | null>
  >;
  deleteChatSession: (sessionId: string) => Promise<void>;
  openLoginModal: (notice?: string) => void;
};

export default function StudentSidebar(props: StudentSidebarProps) {
  const {
    lang,
    tz,
    sidebarOpen,
    setSidebarOpen,
    sidebarCloseRef,
    sidebarRef,
    closeSidebar,
    resetChat,
    capabilityMenuEnabled,
    bookId,
    setExamSetupOpen,
    openExamHistory,
    visibleExamHistory,
    currentUser,
    historyLoading,
    visibleChatHistory,
    activeChatId,
    openChatSession,
    sidebarMenuBusy,
    toggleChatPin,
    setRenamingChat,
    deleteChatSession,
    openLoginModal,
  } = props;

  return (
    <>
      <aside ref={sidebarRef} className={`sidebar ${sidebarOpen ? "sidebar-open" : ""}`} tabIndex={-1}>
        <div className="sidebar-brand">
          <div className="brand-mark">{lang === "en" ? "D" : "د"}</div>
          <div>
            <strong>{lang === "en" ? "Darsyar" : "درسیار"}</strong>
            <span>{lang === "en" ? "AI Textbook Tutor" : "معلم خصوصی هوشمند"}</span>
          </div>
          <button
            className="icon-button mobile-close"
            ref={sidebarCloseRef}
            aria-label={lang === "en" ? "Close menu" : "بستن منو"}
            onClick={closeSidebar}
          >
            <X size={18} />
          </button>
        </div>

        <button className="new-chat-button" onClick={resetChat}>
          <Plus size={18} /> {lang === "en" ? "New Chat" : "گفت‌وگوی تازه"}{" "}
          <span dir="ltr">⌘ K</span>
        </button>

        <StudentSideNav
          lang={lang}
          enabled={{
            chat: capabilityMenuEnabled("chat"),
            quiz: capabilityMenuEnabled("quiz"),
            flashcards: capabilityMenuEnabled("flashcards"),
            mistake_bank: capabilityMenuEnabled("mistake_bank"),
            mastery_path: capabilityMenuEnabled("mastery_path"),
            deep_solve: capabilityMenuEnabled("deep_solve"),
            learning_notebook: capabilityMenuEnabled("learning_notebook"),
            living_book: capabilityMenuEnabled("living_book"),
            audio_podcast: capabilityMenuEnabled("audio_podcast"),
          }}
          examHistoryCount={visibleExamHistory.length}
          onAfterNavigate={closeSidebar}
          onOpenExams={() => {
            closeSidebar();
            void openExamHistory();
          }}
        />
        <div className="sidebar-section-label recent-label">
          {lang === "en" ? "Recent Chats" : "گفت‌وگوهای اخیر"}
        </div>
        {!currentUser ? (
          <div className="sidebar-empty">
            {lang === "en" ? (
              <>
                Sign in via SMS to save your
                <br />
                personal study chats here.
              </>
            ) : (
              <>
                پس از ورود پیامکی، گفت‌وگوهای
                <br />
                شخصی‌ات اینجا ذخیره می‌شوند.
              </>
            )}
          </div>
        ) : visibleChatHistory.length > 0 ? (
          <div className="recent-list">
            {visibleChatHistory.map((item) => (
              <div
                key={item.id}
                className={`recent-row ${activeChatId === item.id ? "active" : ""}${
                  item.pinned ? " pinned" : ""
                }`}
              >
                <button
                  type="button"
                  className="recent-chat"
                  onClick={() => void openChatSession(item.id)}
                  title={`${item.title}${item.book_title ? ` · ${item.book_title}` : ""}`}
                >
                  <span className="recent-indicator" />
                  {item.pinned && (
                    <Pin
                      size={11}
                      className="recent-pin-mark"
                      aria-label={lang === "en" ? "Pinned" : "سنجاق‌شده"}
                    />
                  )}
                  <span className="recent-title">{item.title}</span>
                </button>
                {/* Per-chat actions: pin · rename · delete (rows used to expose a
                    bare trash icon; a menu keeps the rail quiet). */}
                <RecentChatMenu
                  chatId={item.id}
                  title={item.title}
                  pinned={Boolean(item.pinned)}
                  lang={lang}
                  onTogglePin={() => void toggleChatPin(item.id, !item.pinned)}
                  onRename={() => setRenamingChat({ id: item.id, title: item.title, draft: item.title })}
                  onDelete={() => void deleteChatSession(item.id)}
                />
              </div>
            ))}
          </div>
        ) : (
          <div className="sidebar-empty">
            {lang === "en" ? (
              <>
                Your recent chats will
                <br />
                appear here.
              </>
            ) : (
              <>
                گفت‌وگوهای تازه‌ات اینجا
                <br />
                ذخیره می‌شوند.
              </>
            )}
          </div>
        )}

        <div className="sidebar-spacer" />

        <AccountMenu onNavigate={() => setSidebarOpen(false)} />
      </aside>
      {sidebarOpen && (
        <button
          className="sidebar-scrim"
          aria-label={lang === "en" ? "Close menu" : "بستن منو"}
          onClick={() => setSidebarOpen(false)}
        />
      )}

    </>
  );
}
