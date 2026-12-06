"use client";

import type React from "react";
import Link from "next/link";
import {
  AudioLines,
  BookOpen,
  Check,
  FileImage,
  GraduationCap,
  LoaderCircle,
  Mic,
  Paperclip,
  Pencil,
  Send,
  ShieldCheck,
  Sparkles,
  Square,
  Trash2,
  Wand2,
  X,
} from "lucide-react";
import RecordingWaveform from "@/components/RecordingWaveform";
import {
  MAX_RECORDING_SECONDS,
  RECORDING_WARN_SECONDS,
  recordingClock,
} from "@/components/student/studentHelpers";
import { formatNumber } from "@/lib/i18n";
import type { BookOption, StudentUser, TutorMode } from "@/lib/types";

export type StudentComposerProps = {
  lang: "fa" | "en";
  currentUser: StudentUser | null;
  getActiveToken: () => string | null;
  openLoginModal: (notice?: string) => void;
  setExamSetupOpen: React.Dispatch<React.SetStateAction<boolean>>;
  flashcardNotice: { text: string; deckId: number | null } | null;
  setFlashcardNotice: React.Dispatch<
    React.SetStateAction<{ text: string; deckId: number | null } | null>
  >;
  notebookNotice: { text: string; notebookId: number | null } | null;
  setNotebookNotice: React.Dispatch<
    React.SetStateAction<{ text: string; notebookId: number | null } | null>
  >;
  messageError: string;
  setMessageError: React.Dispatch<React.SetStateAction<string>>;
  imageFile: File | null;
  setImageFile: React.Dispatch<React.SetStateAction<File | null>>;
  audioFile: File | null;
  setAudioFile: React.Dispatch<React.SetStateAction<File | null>>;
  recordedSeconds: number | null;
  clearAttachments: () => void;
  editingMessageId: string | null;
  cancelEditing: () => void;
  recording: boolean;
  recordingSeconds: number;
  recordingStream: MediaStream | null;
  startRecording: () => Promise<void>;
  stopRecording: () => void;
  discardRecording: () => void;
  imageInputRef: React.RefObject<HTMLInputElement | null>;
  inputRef: React.RefObject<HTMLTextAreaElement | null>;
  draft: string;
  setDraft: React.Dispatch<React.SetStateAction<string>>;
  busy: boolean;
  canAsk: boolean;
  bookId: string;
  selectedBook: BookOption | undefined;
  streamingId: string | null;
  stopCurrentTurn: () => Promise<void>;
  sendMessage: () => Promise<void>;
  tutoringMode: TutorMode;
  setTutoringMode: React.Dispatch<React.SetStateAction<TutorMode>>;
  autoMode: boolean;
  setAutoMode: React.Dispatch<React.SetStateAction<boolean>>;
  capabilityMenuEnabled: (key: string) => boolean;
};

export default function StudentComposer(props: StudentComposerProps) {
  const {
    lang,
    currentUser,
    getActiveToken,
    openLoginModal,
    setExamSetupOpen,
    flashcardNotice,
    setFlashcardNotice,
    notebookNotice,
    setNotebookNotice,
    messageError,
    setMessageError,
    imageFile,
    setImageFile,
    audioFile,
    setAudioFile,
    recordedSeconds,
    clearAttachments,
    editingMessageId,
    cancelEditing,
    recording,
    recordingSeconds,
    recordingStream,
    startRecording,
    stopRecording,
    discardRecording,
    imageInputRef,
    inputRef,
    draft,
    setDraft,
    busy,
    canAsk,
    bookId,
    selectedBook,
    streamingId,
    stopCurrentTurn,
    sendMessage,
    tutoringMode,
    setTutoringMode,
    autoMode,
    setAutoMode,
    capabilityMenuEnabled,
  } = props;

  return (
    <>
        {flashcardNotice && (
          <div className="fc-chat-notice" role="status">
            <span>{flashcardNotice.text}</span>
            {flashcardNotice.deckId !== null && (
              <Link href={`/app/flashcards`} onClick={() => setFlashcardNotice(null)}>
                مشاهدهٔ فلش‌کارت‌ها
              </Link>
            )}
          </div>
        )}
        {notebookNotice && (
          <div className="fc-chat-notice" role="status">
            <span>{notebookNotice.text}</span>
            {notebookNotice.notebookId !== null && (
              <Link href={`/app/notebook`} onClick={() => setNotebookNotice(null)}>
                {lang === "en" ? "Open notebook" : "مشاهدهٔ دفترچه"}
              </Link>
            )}
          </div>
        )}

        <footer className="composer-area">
          {messageError && (
            <div className="inline-error composer-error">
              {messageError}
              <button onClick={() => setMessageError("")} aria-label="بستن">
                <X size={15} />
              </button>
            </div>
          )}
          {(imageFile || audioFile) && (
            <div className="attachment-preview">
              <span>
                {imageFile ? <FileImage size={15} /> : <AudioLines size={15} />}
                {imageFile
                  ? imageFile.name
                  : audioFile
                  ? recordedSeconds !== null
                    ? lang === "en"
                      ? `Voice question · ${recordingClock(recordedSeconds)}`
                      : `پرسش صوتی · ${recordingClock(recordedSeconds)}`
                    : audioFile.name
                  : recordedSeconds !== null
                  ? lang === "en"
                    ? `Voice question · ${recordingClock(recordedSeconds)}`
                    : `پرسش صوتی · ${recordingClock(recordedSeconds)}`
                  : ""}
              </span>
              <button onClick={clearAttachments} aria-label="حذف فایل">
                <X size={15} />
              </button>
            </div>
          )}
          <div className="composer-box" data-recording={recording ? "true" : undefined}>
            {editingMessageId && (
              <div className="composer-editing" role="status">
                <Pencil size={14} />
                <span>
                  {lang === "en"
                    ? "Editing your question — the next answer replaces the old one."
                    : "در حال ویرایش پرسش — پاسخ بعدی جایگزین پاسخ قبلی می‌شود."}
                </span>
                <button type="button" onClick={cancelEditing}>
                  {lang === "en" ? "Cancel" : "انصراف"}
                </button>
              </div>
            )}
            <div
              className="composer-modes"
              role="toolbar"
              aria-label={lang === "en" ? "Answer mode" : "حالت پاسخ‌دهی"}
            >
              <div className="composer-mode-list">
                <button
                  type="button"
                  className={`composer-mode-chip ${autoMode ? "selected" : ""}`}
                  aria-pressed={autoMode}
                  onClick={() => setAutoMode((value) => !value)}
                  title={
                    lang === "en"
                      ? "Auto: the router picks tutor, solver, or designer for each question"
                      : "خودکار: مسیریاب برای هر پرسش، حالت مناسب را انتخاب می‌کند"
                  }
                >
                  <Wand2 size={15} />
                  {lang === "en" ? "Auto" : "خودکار"}
                </button>
                <button
                  type="button"
                  className={`composer-mode-chip ${tutoringMode === "tutor" ? "selected" : ""}`}
                  aria-pressed={tutoringMode === "tutor"}
                  onClick={() => setTutoringMode("tutor")}
                >
                  <Sparkles size={15} />
                  {lang === "en" ? "Personal Tutor" : "معلم خصوصی"}
                </button>
                <button
                  type="button"
                  className={`composer-mode-chip ${tutoringMode === "problem_solver" ? "selected" : ""}`}
                  aria-pressed={tutoringMode === "problem_solver"}
                  onClick={() => setTutoringMode("problem_solver")}
                >
                  <Check size={15} />
                  {lang === "en" ? "Problem Solver" : "حل تمرین"}
                </button>
                <button
                  type="button"
                  className={`composer-mode-chip ${tutoringMode === "question_designer" ? "selected" : ""}`}
                  aria-pressed={tutoringMode === "question_designer"}
                  onClick={() => setTutoringMode("question_designer")}
                >
                  <BookOpen size={15} />
                  {lang === "en" ? "Question Designer" : "طراحی سؤال"}
                </button>
                <button
                  type="button"
                  className="composer-mode-chip"
                  onClick={() => {
                    if (!currentUser || !getActiveToken()) {
                      openLoginModal(
                        lang === "en"
                          ? "Sign in to start a timed exam."
                          : "برای شروع آزمون زمان‌دار، ابتدا با شماره موبایل وارد شوید."
                      );
                      return;
                    }
                    setExamSetupOpen(true);
                  }}
                >
                  <GraduationCap size={15} />
                  {lang === "en" ? "Timed Exam" : "آزمون زمان‌دار"}
                </button>
              </div>
              <span className="composer-grounding">
                <ShieldCheck size={14} />{" "}
                {lang === "en" ? "Grounded in selected textbook" : "پاسخ مستند از کتاب انتخابی"}
              </span>
            </div>
            {recording ? (
              <div className="composer-recording" role="group" aria-label={lang === "en" ? "Voice recording" : "ضبط صدا"}>
                <button
                  type="button"
                  className="recording-discard"
                  onClick={discardRecording}
                  aria-label={lang === "en" ? "Discard recording" : "حذف ضبط"}
                  title={lang === "en" ? "Discard recording" : "حذف ضبط"}
                >
                  <Trash2 size={16} />
                </button>
                <span
                  className="recording-dot"
                  aria-hidden="true"
                  data-warn={recordingSeconds >= RECORDING_WARN_SECONDS ? "true" : undefined}
                />
                <RecordingWaveform
                  stream={recordingStream}
                  label={lang === "en" ? "Live microphone level" : "سطح صدای میکروفون"}
                />
                <span className="recording-time" role="timer" dir="ltr">
                  {recordingClock(recordingSeconds)}
                </span>
                <button
                  type="button"
                  className="recording-finish"
                  onClick={stopRecording}
                  title={lang === "en" ? "Stop and attach" : "پایان ضبط و پیوست"}
                >
                  <Square size={13} />
                  {lang === "en" ? "Stop" : "پایان ضبط"}
                </button>
              </div>
            ) : (
              <>
            <textarea
              ref={inputRef}
              value={draft}
              onChange={(event) => setDraft(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === "Enter" && !event.shiftKey) {
                  event.preventDefault();
                  void sendMessage();
                }
              }}
              placeholder={
                !bookId
                  ? lang === "en"
                    ? "Select grade, major, and textbook first"
                    : "اول پایه، رشته و کتابت را انتخاب کن"
                  : !currentUser
                  ? lang === "en"
                    ? "Write your question or sign in to ask..."
                    : "برای پرسش از معلم، پیام خود را بنویس یا وارد شو..."
                  : tutoringMode === "problem_solver"
                  ? lang === "en"
                    ? "Type or attach a photo of your exercise..."
                    : "صورت تمرینت را بنویس یا از آن عکس بگیر..."
                  : tutoringMode === "question_designer"
                  ? lang === "en"
                    ? "Which chapter or topic should I design questions from?"
                    : "از کدام مبحث برایت سؤال طراحی کنم؟"
                  : lang === "en"
                  ? "Ask your tutor anything about this textbook..."
                  : "از معلمت هر چیزی دربارهٔ درس بپرس..."
              }
              disabled={!bookId || busy}
              rows={1}
            />
            <div className="composer-tools">
              <div className="tool-group">
                <button
                  className="tool-button"
                  disabled={!bookId || busy}
                  onClick={() => {
                    if (!currentUser || !getActiveToken()) {
                      openLoginModal(
                        lang === "en"
                          ? "Sign in with your mobile number to attach exercise images."
                          : "برای ارسال تصویر سؤال، ابتدا با شماره موبایل وارد شوید."
                      );
                      return;
                    }
                    imageInputRef.current?.click();
                  }}
                  title={lang === "en" ? "Attach image" : "پیوست تصویر"}
                >
                  <Paperclip size={18} />
                  <span>{lang === "en" ? "Question Image" : "تصویر سؤال"}</span>
                </button>
                <input
                  ref={imageInputRef}
                  type="file"
                  accept="image/png,image/jpeg,image/webp"
                  hidden
                  onChange={(event) => {
                    const file = event.target.files?.[0];
                    if (file) {
                      setImageFile(file);
                      setAudioFile(null);
                    }
                  }}
                />
                <button
                  className="tool-button"
                  disabled={!bookId || busy}
                  onClick={() => void startRecording()}
                  title={lang === "en" ? "Record voice" : "ضبط صدا"}
                >
                  <Mic size={18} />
                  <span>{lang === "en" ? "Voice" : "صدا"}</span>
                </button>
              </div>
              {busy && streamingId ? (
                <button
                  type="button"
                  className="send-button stop-button"
                  onClick={() => void stopCurrentTurn()}
                  aria-label={lang === "en" ? "Stop generating" : "توقف تولید پاسخ"}
                  title={lang === "en" ? "Stop" : "توقف"}
                >
                  <Square size={16} />
                </button>
              ) : (
                <button
                  className="send-button"
                  disabled={!canAsk || (!draft.trim() && !imageFile && !audioFile)}
                  onClick={() => void sendMessage()}
                  aria-label={lang === "en" ? "Send question" : "ارسال پرسش"}
                >
                  {busy ? <LoaderCircle className="spin" size={18} /> : <Send size={18} />}
                </button>
              )}
            </div>
              </>
            )}
          </div>
          <div className="composer-disclaimer">
            <span>
              {lang === "en"
                ? "Darsyar can make mistakes; verify answers against your textbook."
                : "درسیار ممکن است اشتباه کند؛ پاسخ را با کتاب درسی تطبیق بده."}
            </span>
            <span>
              <Check size={13} />{" "}
              {lang === "en" ? "Metered by token usage" : "مصرف بر اساس توکن محاسبه می‌شود"}
            </span>
          </div>
        </footer>

    </>
  );
}
