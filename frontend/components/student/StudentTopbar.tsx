"use client";

import type React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  ChevronDown,
  CircleHelp,
  Coins,
  LogIn,
  Menu,
  Moon,
  ShieldCheck,
  Sparkles,
  Sun,
} from "lucide-react";
import AcademicProfileGate from "@/components/AcademicProfileGate";
import AccountMenu from "@/components/AccountMenu";
import GlobalSearch, { type SearchItem } from "@/components/GlobalSearch";
import StudentHomeDashboard from "@/components/StudentHomeDashboard";
import { shouldShowHomeDashboard } from "@/lib/chatLayout";
import { formatNumber } from "@/lib/i18n";
import type {
  BookOption,
  ChatMessage,
  ChatSessionSummary,
  Exam,
  ExamSummary,
  FieldOption,
  GradeOption,
  StudentUser,
} from "@/lib/types";

export type StudentTopbarProps = {
  lang: "fa" | "en";
  authReady: boolean;
  isThemeDark: boolean;
  setSidebarOpen: React.Dispatch<React.SetStateAction<boolean>>;
  selectedBook: BookOption | undefined;
  currentGrade: GradeOption | undefined;
  hasMajor: boolean;
  majorCode: string;
  fields: FieldOption[];
  demoMode: boolean;
  currentUser: StudentUser | null;
  currentUserId: string | null;
  userTokenState: string | null;
  studentQuickCommands: SearchItem[];
  setGradeNumber: React.Dispatch<React.SetStateAction<number | null>>;
  selectGradeNumber: (nextGrade: number | null) => void;
  setBranchCode: React.Dispatch<React.SetStateAction<string>>;
  setMajorCode: React.Dispatch<React.SetStateAction<string>>;
  setBookId: React.Dispatch<React.SetStateAction<string>>;
  setActiveExam: React.Dispatch<React.SetStateAction<Exam | null>>;
  setExamHistoryOpen: React.Dispatch<React.SetStateAction<boolean>>;
  setExamSetupOpen: React.Dispatch<React.SetStateAction<boolean>>;
  setMessages: React.Dispatch<React.SetStateAction<ChatMessage[]>>;
  setHasSentMessageInConversation: React.Dispatch<React.SetStateAction<boolean>>;
  setActiveChatId: React.Dispatch<React.SetStateAction<string | null>>;
  setMessageError: React.Dispatch<React.SetStateAction<string>>;
  setDraft: React.Dispatch<React.SetStateAction<string>>;
  inputRef: React.RefObject<HTMLTextAreaElement | null>;
  openChatSession: (sessionId: string) => Promise<void>;
  openSavedExam: (examId: string) => Promise<void>;
  updatePreferences: (patch: { appearance: { color_mode: "light" | "dark" } }) => Promise<unknown>;
  openLoginModal: (notice?: string) => void;
  authFetch: (input: string, init?: RequestInit) => Promise<Response>;
  hydrateAcademicProfile: (profile: {
    gradeNumber: number;
    branchCode: string | null;
    fieldCode: string | null;
  }) => void;
  refreshAccount: () => Promise<StudentUser | null>;
  messages: ChatMessage[];
  capabilityMenuEnabled: (key: string) => boolean;
  visibleChatHistory: ChatSessionSummary[];
  visibleExamHistory: ExamSummary[];
};

export default function StudentTopbar(props: StudentTopbarProps) {
  const router = useRouter();
  const {
    lang,
    authReady,
    isThemeDark,
    setSidebarOpen,
    selectedBook,
    currentGrade,
    hasMajor,
    majorCode,
    fields,
    demoMode,
    currentUser,
    currentUserId,
    userTokenState,
    studentQuickCommands,
    setGradeNumber,
    selectGradeNumber,
    setBranchCode,
    setMajorCode,
    setBookId,
    setActiveExam,
    setExamHistoryOpen,
    setExamSetupOpen,
    setMessages,
    setHasSentMessageInConversation,
    setActiveChatId,
    setMessageError,
    setDraft,
    inputRef,
    openChatSession,
    openSavedExam,
    updatePreferences,
    openLoginModal,
    authFetch,
    hydrateAcademicProfile,
    refreshAccount,
    messages,
    capabilityMenuEnabled,
    visibleChatHistory,
    visibleExamHistory,
  } = props;

  return (
    <>
        <header className="topbar">
          <button
            className="icon-button mobile-menu"
            aria-label={lang === "en" ? "Open menu" : "بازکردن منو"}
            onClick={() => setSidebarOpen(true)}
          >
            <Menu size={20} />
          </button>
          <div className="context-title">
            <span className="online-indicator" />
            <div>
              <b>{selectedBook?.title ?? (lang === "en" ? "Classroom" : "کلاس درس")}</b>
              <span>
                {currentGrade?.title ?? (lang === "en" ? "Select Grade" : "انتخاب پایه")}
                {hasMajor && majorCode
                  ? ` · ${fields.find((field) => field.code === majorCode)?.title ?? ""}`
                  : ""}
              </span>
            </div>
            <ChevronDown size={15} />
          </div>
          <div className="topbar-actions">
            <button
              type="button"
              className="icon-button theme-toggle"
              aria-label={
                lang === "en"
                  ? "Toggle dark mode"
                  : "تغییر حالت نمایش تیره و روشن"
              }
              title={lang === "en" ? "Toggle dark mode" : "حالت تیره / روشن"}
              onClick={() => {
                void updatePreferences({
                  appearance: { color_mode: isThemeDark ? "light" : "dark" },
                });
              }}
            >
              {isThemeDark ? (
                <Sun size={18} />
              ) : (
                <Moon size={18} />
              )}
            </button>
            {demoMode && (
              <span className="private-badge demo-badge">
                <Sparkles size={14} /> {lang === "en" ? "Demo Mode" : "حالت آزمایشی"}
              </span>
            )}
            {currentUser ? (
              <Link
                href="/app/account/upgrade"
                className={`token-status-pill ${
                  currentUser.is_expired || currentUser.tokens_remaining <= 0 ? "depleted" : ""
                }`}
                title={
                  lang === "en" ? "Manage plans & tokens" : "مشاهده پلن‌ها و مصرف توکن"
                }
              >
                <Coins size={14} />
                <span>
                  {formatNumber(currentUser.tokens_remaining, lang)}{" "}
                  {lang === "en" ? "tokens" : "توکن"}
                </span>
                <small>{currentUser.plan_title}</small>
              </Link>
            ) : authReady ? (
              <button
                type="button"
                className="topbar-login-btn"
                onClick={() => openLoginModal()}
              >
                <LogIn size={14} /> {lang === "en" ? "SMS Login" : "ورود پیامکی"}
              </button>
            ) : null}
            <span className="private-badge">
              <ShieldCheck size={14} /> {lang === "en" ? "Private Space" : "فضای خصوصی"}
            </span>
            <Link
              href="/app/account/help"
              className="icon-button help-button"
              aria-label={lang === "en" ? "Help" : "راهنما"}
              title={lang === "en" ? "Help & Documentation" : "راهنما و مستندات"}
            >
              <CircleHelp size={18} />
            </Link>
            <GlobalSearch
              mode="student"
              lang={lang}
              authToken={userTokenState}
              isAuthenticated={Boolean(currentUser)}
              quickCommands={studentQuickCommands}
              onStudentSelectBook={({ bookId: nextBookId, gradeNumber: nextGrade, majorCode: nextMajor, topicTitle }) => {
                setActiveExam(null);
                setExamHistoryOpen(false);
                setExamSetupOpen(false);
                selectGradeNumber(nextGrade);
                setBranchCode(nextMajor ? "theoretical" : nextGrade >= 10 ? "theoretical" : "");
                setMajorCode(nextMajor);
                setBookId(String(nextBookId));
                setMessages([]);
                setHasSentMessageInConversation(false);
                setActiveChatId(null);
                setMessageError("");
                if (topicTitle) {
                  setDraft(
                    lang === "en"
                      ? `Explain "${topicTitle}" from this textbook clearly.`
                      : `لطفاً مبحث «${topicTitle}» از این کتاب را توضیح بده.`
                  );
                }
                window.setTimeout(() => inputRef.current?.focus(), 20);
              }}
              onStudentSelectChat={(chatId) => {
                setActiveExam(null);
                void openChatSession(chatId);
              }}
              onStudentSelectExam={(examId) => void openSavedExam(examId)}
              onNavigateRoute={(href) => router.push(href)}
              onRequestLogin={() => openLoginModal()}
            />
          </div>
        </header>

        {currentUser && (
          <AcademicProfileGate
            onLoaded={hydrateAcademicProfile}
            onSaved={({ gradeNumber: profileGrade, branchCode: profileBranch, fieldCode: profileField }) => {
              setGradeNumber(profileGrade);
              setBranchCode(profileBranch ?? "");
              setMajorCode(profileField ?? "");
            }}
          />
        )}

        {shouldShowHomeDashboard(messages) && (
          <StudentHomeDashboard
            key={currentUserId ?? "anonymous"}
            lang={lang}
            isAuthenticated={Boolean(currentUser)}
            context={{
              gradeTitle: currentGrade?.title,
              majorTitle: majorCode ? fields.find((field) => field.code === majorCode)?.title : undefined,
              bookTitle: selectedBook?.title ?? null,
            }}
            capabilities={{
              quiz: capabilityMenuEnabled("quiz"),
              flashcards: capabilityMenuEnabled("flashcards"),
              mistake_bank: capabilityMenuEnabled("mistake_bank"),
              learning_notebook: capabilityMenuEnabled("learning_notebook"),
            }}
            chatSessions={visibleChatHistory}
            exams={visibleExamHistory}
            onContinueChat={(chatId) => void openChatSession(chatId)}
            onContinueExam={(examId) => void openSavedExam(examId)}
            onStart={() =>
              document.getElementById("today-class")?.scrollIntoView({ behavior: "smooth", block: "start" })
            }
            onRequireLogin={() => openLoginModal()}
          />
        )}


    </>
  );
}
