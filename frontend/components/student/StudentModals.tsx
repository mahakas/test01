"use client";

import type React from "react";
import {
  Check,
  Clock3,
  Coins,
  GraduationCap,
  LoaderCircle,
  MessageSquare,
  Pencil,
  Plus,
  Sparkles,
  X,
} from "lucide-react";
import FeedbackSheet, { type FeedbackReasonId } from "@/components/FeedbackSheet";
import { formatDateTime, formatNumber } from "@/lib/i18n";
import type {  BookOption,
  ChatMessage,
  ExamSummary,
  GradeOption,
  PublicPlansPayload,
  StudentUser,
} from "@/lib/types";
import { buttonClass, cx } from "@/components/ui";

export type StudentModalsProps = {
  lang: "fa" | "en";
  tz: string;
  feedbackTarget: string | null;
  setFeedbackTarget: React.Dispatch<React.SetStateAction<string | null>>;
  feedbackBusy: boolean;
  messages: ChatMessage[];
  submitFeedback: (
    message: ChatMessage,
    verdict: "up" | "down",
    reason?: FeedbackReasonId,
    note?: string
  ) => Promise<void>;
  examHistoryOpen: boolean;
  setExamHistoryOpen: React.Dispatch<React.SetStateAction<boolean>>;
  visibleExamHistory: ExamSummary[];
  openSavedExam: (examId: string) => Promise<void>;
  setExamSetupOpen: React.Dispatch<React.SetStateAction<boolean>>;
  renamingChat: { id: string; title: string; draft: string } | null;
  setRenamingChat: React.Dispatch<
    React.SetStateAction<{ id: string; title: string; draft: string } | null>
  >;
  sidebarMenuBusy: boolean;
  renameChat: () => Promise<void>;
  examSetupOpen: boolean;
  selectedBook: BookOption | undefined;
  currentGrade: GradeOption | undefined;
  examType: "konkoor" | "final";
  setExamType: React.Dispatch<React.SetStateAction<"konkoor" | "final">>;
  questionCount: number;
  setQuestionCount: React.Dispatch<React.SetStateAction<number>>;
  timeLimit: number;
  setTimeLimit: React.Dispatch<React.SetStateAction<number>>;
  busy: boolean;
  historyLoading: boolean;
  messageError: string;
  bookId: string;
  createExam: () => Promise<void>;
  openExamHistory: () => Promise<void>;
  currentUser: StudentUser | null;
  plansPayload: PublicPlansPayload | null;
};

export default function StudentModals(props: StudentModalsProps) {
  const {
    lang,
    tz,
    feedbackTarget,
    setFeedbackTarget,
    feedbackBusy,
    messages,
    submitFeedback,
    examHistoryOpen,
    setExamHistoryOpen,
    visibleExamHistory,
    openSavedExam,
    setExamSetupOpen,
    renamingChat,
    setRenamingChat,
    sidebarMenuBusy,
    renameChat,
    examSetupOpen,
    selectedBook,
    currentGrade,
    examType,
    setExamType,
    questionCount,
    setQuestionCount,
    timeLimit,
    setTimeLimit,
    busy,
    historyLoading,
    messageError,
    bookId,
    createExam,
    openExamHistory,
    currentUser,
    plansPayload,
  } = props;

  return (
    <>
      {feedbackTarget && (
        <FeedbackSheet
          lang={lang}
          open
          busy={feedbackBusy}
          onClose={() => setFeedbackTarget(null)}
          onSubmit={(reason, note) => {
            const message = messages.find((item) => item.id === feedbackTarget);
            if (message) void submitFeedback(message, "down", reason, note);
            else setFeedbackTarget(null);
          }}
        />
      )}

      {examHistoryOpen && (
        <div
          className="modal-backdrop"
          role="presentation"
          onClick={(event) => {
            if (event.target === event.currentTarget) setExamHistoryOpen(false);
          }}
        >
          <section
            className="exam-setup-modal history-modal"
            role="dialog"
            aria-modal="true"
            aria-labelledby="exam-history-title"
          >
            <button
              className="modal-close icon-button"
              onClick={() => setExamHistoryOpen(false)}
              aria-label="بستن"
            >
              <X size={18} />
            </button>
            <div className="history-head">
              <div>
                <span className="eyebrow">
                  {lang === "en" ? "Exam History" : "تاریخچهٔ آزمون‌ها"}
                </span>
                <h2 id="exam-history-title">
                  {lang === "en" ? "My Exams" : "آزمون‌های من"}
                </h2>
                <p>
                  {lang === "en"
                    ? "Review past report cards or create a new timed exam."
                    : "کارنامهٔ آزمون‌های قبلی را مرور کن یا آزمون جدید بساز."}
                </p>
              </div>
              <button
                className={buttonClass("primary")}
                type="button"
                onClick={() => {
                  setExamHistoryOpen(false);
                  setExamSetupOpen(true);
                }}
              >
                <Plus size={16} /> {lang === "en" ? "New Exam" : "آزمون جدید"}
              </button>
            </div>

            {historyLoading ? (
              <div className="history-empty">
                <LoaderCircle className="spin" size={18} />
                <span>
                  {lang === "en" ? "Loading exams..." : "در حال بارگذاری آزمون‌ها..."}
                </span>
              </div>
            ) : visibleExamHistory.length === 0 ? (
              <div className="history-empty">
                <GraduationCap size={22} />
                <span>
                  {lang === "en" ? "No exams recorded yet." : "هنوز آزمونی ثبت نشده است."}
                </span>
              </div>
            ) : (
              <div className="exam-history-list">
                {visibleExamHistory.map((item) => {
                  const summary = item.report_summary;
                  const canOpen = item.status === "submitted" || item.status === "active";
                  return (
                    <button
                      key={item.id}
                      type="button"
                      className="exam-history-item"
                      disabled={!canOpen || busy}
                      onClick={() => void openSavedExam(item.id)}
                    >
                      <div className="exam-history-main">
                        <div className="exam-history-top">
                          <b>{item.title}</b>
                          <span className={`history-status ${item.status}`}>
                            {item.status === "submitted"
                              ? lang === "en"
                                ? "Report Ready"
                                : "کارنامه آماده"
                              : item.status === "active"
                              ? lang === "en"
                                ? "In Progress"
                                : "در حال اجرا"
                              : lang === "en"
                              ? "Expired"
                              : "منقضی‌شده"}
                          </span>
                        </div>
                        <small>
                          {item.book_title ?? `${lang === "en" ? "Book" : "کتاب"} #${item.book_id}`} ·{" "}
                          {item.exam_type === "konkoor"
                            ? lang === "en"
                              ? "Konkoor"
                              : "کنکوری"
                            : lang === "en"
                            ? "Practice"
                            : "تمرینی"}{" "}
                          · {formatNumber(item.question_count, lang)}{" "}
                          {lang === "en" ? "questions" : "سؤال"}
                        </small>
                        <span className="exam-history-date">
                          <Clock3 size={12} />{" "}
                          {formatDateTime(item.submitted_at ?? item.created_at, lang, tz)}
                        </span>
                      </div>
                      <div className="exam-history-score">
                        {summary ? (
                          <>
                            <strong>{formatNumber(summary.score, lang)}</strong>
                            <span>
                              {summary.scale === "percent"
                                ? lang === "en"
                                  ? "%"
                                  : "درصد"
                                : lang === "en"
                                ? "/ 20"
                                : "از ۲۰"}
                            </span>
                          </>
                        ) : (
                          <span>
                            {item.status === "active"
                              ? lang === "en"
                                ? "Resume"
                                : "ادامه"
                              : lang === "en"
                              ? "Closed"
                              : "بسته"}
                          </span>
                        )}
                      </div>
                    </button>
                  );
                })}
              </div>
            )}
          </section>
        </div>
      )}

      {renamingChat && (
        <div
          className="modal-backdrop"
          role="presentation"
          onClick={(event) => {
            if (!sidebarMenuBusy && event.target === event.currentTarget) setRenamingChat(null);
          }}
        >
          <section
            className="exam-setup-modal chat-rename-modal"
            role="dialog"
            aria-modal="true"
            aria-labelledby="chat-rename-title"
          >
            <button
              className="modal-close icon-button"
              disabled={sidebarMenuBusy}
              onClick={() => setRenamingChat(null)}
              aria-label={lang === "en" ? "Close" : "بستن"}
            >
              <X size={18} />
            </button>
            <div className="modal-icon">
              <Pencil size={20} />
            </div>
            <h2 id="chat-rename-title">
              {lang === "en" ? "Rename chat" : "تغییر نام گفت‌وگو"}
            </h2>
            <p>
              {lang === "en"
                ? "Only the title in your recent list changes; the conversation stays exactly as it is."
                : "فقط عنوانی که در فهرست گفت‌وگوهای اخیر می‌بینی عوض می‌شود؛ خود مکالمه دست‌نخورده می‌ماند."}
            </p>
            <form
              onSubmit={(event) => {
                event.preventDefault();
                void renameChat();
              }}
            >
              <label className="form-field">
                <span>{lang === "en" ? "Title" : "عنوان"}</span>
                <input
                  autoFocus
                  value={renamingChat.draft}
                  maxLength={120}
                  onChange={(event) =>
                    setRenamingChat((prev) =>
                      prev ? { ...prev, draft: event.target.value } : prev
                    )
                  }
                  onFocus={(event) => event.currentTarget.select()}
                  aria-label={lang === "en" ? "New chat title" : "عنوان تازهٔ گفت‌وگو"}
                />
              </label>
              <div className="dialog-actions-row">
                <button
                  type="button"
                  className={buttonClass("outline")}
                  disabled={sidebarMenuBusy}
                  onClick={() => setRenamingChat(null)}
                >
                  {lang === "en" ? "Cancel" : "انصراف"}
                </button>
                <button
                  type="submit"
                  className={buttonClass("primary")}
                  disabled={sidebarMenuBusy || !renamingChat.draft.trim()}
                >
                  {sidebarMenuBusy ? (
                    <LoaderCircle className="spin" size={15} />
                  ) : (
                    <Check size={15} />
                  )}
                  <span>{lang === "en" ? "Save" : "ذخیره"}</span>
                </button>
              </div>
            </form>
          </section>
        </div>
      )}

      {examSetupOpen && (
        <div
          className="modal-backdrop"
          role="presentation"
          onClick={(event) => {
            if (event.target === event.currentTarget) setExamSetupOpen(false);
          }}
        >
          <section
            className="exam-setup-modal"
            role="dialog"
            aria-modal="true"
            aria-labelledby="exam-modal-title"
          >
            <button
              className="modal-close icon-button"
              onClick={() => setExamSetupOpen(false)}
              aria-label="بستن"
            >
              <X size={18} />
            </button>
            <div className="modal-icon">
              <GraduationCap size={22} />
            </div>
            <span className="eyebrow">
              {lang === "en" ? "ASSESSMENT" : "سنجش یادگیری"}
            </span>
            <h2 id="exam-modal-title">
              {lang === "en" ? "Configure Your Exam" : "آزمونت را تنظیم کن"}
            </h2>
            <p>
              {lang === "en"
                ? "Questions are generated exclusively from approved pages of the selected textbook."
                : "سؤال‌ها از صفحه‌های تأییدشدهٔ کتاب انتخابی طراحی می‌شوند."}
            </p>
            <label className="form-field">
              <span>{lang === "en" ? "Exam Format" : "نوع آزمون"}</span>
              <select
                value={examType}
                onChange={(event) => setExamType(event.target.value as "konkoor" | "final")}
              >
                <option value="konkoor">
                  {lang === "en"
                    ? "Konkoor — with 1/3 negative marking"
                    : "کنکوری — با نمرهٔ منفی"}
                </option>
                <option value="final">
                  {lang === "en" ? "Practice — scored out of 20" : "تمرینی — نمره از ۲۰"}
                </option>
              </select>
            </label>
            <div className="form-row">
              <label className="form-field">
                <span>{lang === "en" ? "Questions" : "تعداد سؤال"}</span>
                <select
                  value={questionCount}
                  onChange={(event) => setQuestionCount(Number(event.target.value))}
                >
                  {[3, 5, 10, 15, 20].map((count) => (
                    <option key={count} value={count}>
                      {formatNumber(count, lang)} {lang === "en" ? "questions" : "سؤال"}
                    </option>
                  ))}
                </select>
              </label>
              <label className="form-field">
                <span>{lang === "en" ? "Time Limit" : "زمان"}</span>
                <select
                  value={timeLimit}
                  onChange={(event) => setTimeLimit(Number(event.target.value))}
                >
                  {[5, 10, 15, 20, 30, 45, 60].map((minutes) => (
                    <option key={minutes} value={minutes}>
                      {formatNumber(minutes, lang)} {lang === "en" ? "min" : "دقیقه"}
                    </option>
                  ))}
                </select>
              </label>
            </div>
            {messageError && <div className="inline-error">{messageError}</div>}
            <button
              className={cx(buttonClass("primary"), "modal-submit")}
              disabled={!bookId || busy}
              onClick={() => void createExam()}
            >
              {busy ? (
                <LoaderCircle className="spin" size={17} />
              ) : (
                <GraduationCap size={17} />
              )}
              {lang === "en" ? "Start Exam" : "شروع آزمون"}
            </button>
            {visibleExamHistory.length > 0 && (
              <button
                type="button"
                className={cx(buttonClass("outline"), "modal-submit")}
                onClick={() => {
                  setExamSetupOpen(false);
                  void openExamHistory();
                }}
              >
                <MessageSquare size={15} />{" "}
                {lang === "en"
                  ? `View Previous Exams (${visibleExamHistory.length})`
                  : `مشاهدهٔ آزمون‌های قبلی (${formatNumber(visibleExamHistory.length, lang)})`}
              </button>
            )}
            {!bookId && (
              <small className="modal-hint">
                {lang === "en"
                  ? "Select a textbook first to create an exam."
                  : "برای ساخت آزمون، ابتدا کتابت را انتخاب کن."}
              </small>
            )}
          </section>
        </div>
      )}
    </>
  );
}
