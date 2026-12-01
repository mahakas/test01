"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import StudentSideNav from "@/components/StudentSideNav";
import RecentChatMenu from "@/components/RecentChatMenu";
import { toast } from "@/lib/toast";
import StudentHomeDashboard from "@/components/StudentHomeDashboard";
import AcademicProfileGate from "@/components/AcademicProfileGate";
import { buildNotebookBlockFromMessage } from "@/lib/handoffs";
import { shouldHideSuggestions, shouldShowHomeDashboard } from "@/lib/chatLayout";
import { useNavDrawer } from "@/lib/useNavDrawer";
import {
  ArrowUp,
  AudioLines,
  BookOpen,
  Check,
  ChevronDown,
  CircleHelp,
  Clock3,
  Coins,
  Copy,
  FileImage,
  GraduationCap,
  LoaderCircle,
  LogIn,
  Menu,
  Moon,
  Sun,
  MessageSquare,
  Mic,
  NotebookPen,
  Paperclip,
  Pencil,
  Phone,
  Pin,
  Plus,
  RefreshCw,
  Send,
  ShieldCheck,
  Sparkles,
  Square,
  Trash2,
  Wand2,
  X,
  Layers,
} from "lucide-react";
import AccountAvatar from "@/components/AccountAvatar";
import AccountMenu from "@/components/AccountMenu";
import { buildUserAuthHeaders, useAppContext } from "@/components/AppProvider";
import ExamRunner from "@/components/ExamRunner";
import GlobalSearch, { type SearchItem } from "@/components/GlobalSearch";
import MathContent from "@/components/MathContent";
import LearningBlockRenderer from "@/components/LearningBlockRenderer";
import { fetchMyCapabilities } from "@/lib/capabilities";
import ThemedSelect from "@/components/ThemedSelect";
import RecordingWaveform from "@/components/RecordingWaveform";
import MessageActions from "@/components/MessageActions";
import FeedbackSheet, { type FeedbackReasonId } from "@/components/FeedbackSheet";
import { speakMessage, stopSpeaking, subscribeSpeakState, type SpeakState } from "@/lib/ttsPlayer";
import { sourceDetail, summarizeSources, type SourceChip } from "@/lib/sourceSummary";
import {
  consumeTutorStream,
  startTutorStream,
  stopTutorStream,
  type TutorStreamOutcome,
} from "@/lib/tutorStream";
import { formatDateTime, formatNumber } from "@/lib/i18n";
import type {
  BookOption,
  ChatMessage,
  ChatSessionDetail,
  ChatSessionSummary,
  Exam,
  ExamSummary,
  GradeOption,
  BranchOption,
  FieldOption,
  PublicPlansPayload,
  Source,
  TutorMode,
  TutorResponse,
} from "@/lib/types";

function errorMessage(payload: unknown, fallback: string) {
  if (payload && typeof payload === "object" && "detail" in payload && typeof payload.detail === "string") {
    return payload.detail;
  }
  return fallback;
}

/** Backend rejects audio uploads above 25 MB (app/api/tutor.py MAX_AUDIO_BYTES). */
const MAX_RECORDING_SECONDS = 120;
/** Long recordings cut themselves off instead of failing the upload later. */
const RECORDING_WARN_SECONDS = MAX_RECORDING_SECONDS - 15;

function recordingClock(totalSeconds: number) {
  const minutes = Math.floor(totalSeconds / 60);
  const seconds = totalSeconds % 60;
  return `${minutes}:${String(seconds).padStart(2, "0")}`;
}

function dedupeSources(sources: Source[] | undefined): Source[] {
  const seen = new Set<string>();
  const out: Source[] = [];
  for (const source of sources ?? []) {
    const key = `${source.book_id ?? "x"}|${source.pdf_page_index ?? "x"}|${source.chapter_number ?? "x"}|${source.book_title ?? ""}`;
    if (seen.has(key)) continue;
    seen.add(key);
    out.push(source);
  }
  return out;
}

function uniqueSourceTexts(sources: Source[], lang: "fa" | "en") {
  return Array.from(new Set(sources.map((source) => sourceDetail(source, lang))));
}

function makeChatTitle(text: string, lang: "fa" | "en") {
  const clean = text.replace(/\s+/g, " ").trim();
  if (!clean) return lang === "en" ? "Tutor Conversation" : "گفت‌وگو با معلم";
  return clean.length > 44 ? `${clean.slice(0, 44)}…` : clean;
}

export default function StudentApp() {
  const router = useRouter();
  const {
    user: currentUser,
    token: userTokenState,
    authReady,
    preferences,
    getActiveToken,
    setUser: setCurrentUser,
    refreshAccount,
    authFetch,
    openLoginModal,
    updatePreferences,
  } = useAppContext();

  const lang = preferences.general.language === "en" ? "en" : "fa";
  const [isThemeDark, setIsThemeDark] = useState(false);
  useEffect(() => {
    const root = document.documentElement;
    const sync = () => setIsThemeDark(root.getAttribute("data-theme") === "dark");
    sync();
    const observer = new MutationObserver(sync);
    observer.observe(root, { attributes: true, attributeFilter: ["data-theme"] });
    return () => observer.disconnect();
  }, []);
  const tz = preferences.general.timezone || "Asia/Tehran";

  const [grades, setGrades] = useState<GradeOption[]>([]);
  const [branches, setBranches] = useState<BranchOption[]>([]);
  const [fields, setFields] = useState<FieldOption[]>([]);
  const [books, setBooks] = useState<BookOption[]>([]);
  const [gradeNumber, setGradeNumber] = useState<number | null>(null);
  const [branchCode, setBranchCode] = useState("");
  // Legacy request field retained; the API now interprets it as field_of_study.code.
  const [majorCode, setMajorCode] = useState("");
  const [bookId, setBookId] = useState("");
  const [curriculumError, setCurriculumError] = useState("");
  const [demoMode, setDemoMode] = useState(false);
  const [plansPayload, setPlansPayload] = useState<PublicPlansPayload | null>(null);

  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [activeChatId, setActiveChatId] = useState<string | null>(null);
  const [chatHistory, setChatHistory] = useState<ChatSessionSummary[]>([]);
  /** Sidebar rename dialog: the chat being renamed plus its draft title. */
  const [renamingChat, setRenamingChat] = useState<{ id: string; title: string; draft: string } | null>(
    null
  );
  const [sidebarMenuBusy, setSidebarMenuBusy] = useState(false);
  const [examHistory, setExamHistory] = useState<ExamSummary[]>([]);
  const [historyLoading, setHistoryLoading] = useState(false);
  const [draft, setDraft] = useState("");
  const [hideSuggestions, setHideSuggestions] = useState(false);
  const [hasSentMessageInConversation, setHasSentMessageInConversation] = useState(false);
  const [busy, setBusy] = useState(false);
  const [messageError, setMessageError] = useState("");
  const [tutoringMode, setTutoringMode] = useState<TutorMode>(
    preferences.general.default_tutor_mode || "tutor"
  );
  const [imageFile, setImageFile] = useState<File | null>(null);
  const [audioFile, setAudioFile] = useState<File | null>(null);
  const [recording, setRecording] = useState(false);
  const [recordingSeconds, setRecordingSeconds] = useState(0);
  // Answer-level actions (copy / read aloud / sources / feedback / retry).
  const [openSourcesId, setOpenSourcesId] = useState<string | null>(null);
  const [speak, setSpeak] = useState<SpeakState>({ speakingId: null, loadingId: null });
  const [feedbackVotes, setFeedbackVotes] = useState<Record<string, { verdict: "up" | "down"; id: string | null }>>({});
  const [feedbackTarget, setFeedbackTarget] = useState<string | null>(null);
  const [feedbackBusy, setFeedbackBusy] = useState(false);
  const [copyErrorId, setCopyErrorId] = useState<string | null>(null);
  const [editingMessageId, setEditingMessageId] = useState<string | null>(null);
  const [recordedSeconds, setRecordedSeconds] = useState<number | null>(null);
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const sidebarCloseRef = useRef<HTMLButtonElement | null>(null);
  const closeSidebar = useCallback(() => setSidebarOpen(false), []);
  // Mobile drawer behaviour: Escape closes, focus moves in/out, body scroll locks
  // only while the drawer actually overlays the page (below 768px).
  useNavDrawer({ open: sidebarOpen, onClose: closeSidebar, focusRef: sidebarCloseRef });
  // Phase 4: Auto-Mode router, streaming, chat search / bin.
  const [autoMode, setAutoMode] = useState(false);
  const selectGradeNumber = useCallback((nextGrade: number | null) => {
    setGradeNumber(nextGrade);
  }, []);
  const hydrateAcademicProfile = useCallback(
    (profile: { gradeNumber: number; branchCode: string | null; fieldCode: string | null }) => {
      selectGradeNumber(profile.gradeNumber);
      setBranchCode(profile.branchCode ?? "");
      setMajorCode(profile.fieldCode ?? "");
    },
    [selectGradeNumber]
  );
  const [streamingId, setStreamingId] = useState<string | null>(null);
  // Capability Registry (Phase 2): null = registry unreachable -> keep the legacy menu.
  const [enabledCapabilities, setEnabledCapabilities] = useState<Set<string> | null>(null);
  const [examSetupOpen, setExamSetupOpen] = useState(false);
  const [examHistoryOpen, setExamHistoryOpen] = useState(false);
  const [examType, setExamType] = useState<"konkoor" | "final">("konkoor");
  const [questionCount, setQuestionCount] = useState(5);
  const [timeLimit, setTimeLimit] = useState(15);
  const [activeExam, setActiveExam] = useState<Exam | null>(null);

  const inputRef = useRef<HTMLTextAreaElement>(null);
  const imageInputRef = useRef<HTMLInputElement>(null);
  const recorderRef = useRef<MediaRecorder | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const audioChunks = useRef<BlobPart[]>([]);
  // Live microphone stream mirrored into state so the level meter can attach to it.
  const [recordingStream, setRecordingStream] = useState<MediaStream | null>(null);
  const recordingSecondsRef = useRef(0);
  const stopRecordingRef = useRef<() => void>(() => undefined);
  const appliedDefaultModeRef = useRef(false);

  useEffect(() => {
    const markKeyboardNavigation = (event: KeyboardEvent) => {
      if (event.key === "Tab") document.documentElement.dataset.keyboardNav = "true";
    };
    const markPointerNavigation = () => {
      delete document.documentElement.dataset.keyboardNav;
    };

    document.addEventListener("keydown", markKeyboardNavigation, true);
    document.addEventListener("pointerdown", markPointerNavigation, true);
    return () => {
      document.removeEventListener("keydown", markKeyboardNavigation, true);
      document.removeEventListener("pointerdown", markPointerNavigation, true);
      delete document.documentElement.dataset.keyboardNav;
    };
  }, []);

  useEffect(() => {
    const textarea = inputRef.current;
    if (!textarea) return;

    const syncDraftSize = () => {
      textarea.style.height = "auto";
      const contentHeight = textarea.scrollHeight;
      const normalMaxHeight = Number.parseFloat(
        window.getComputedStyle(textarea).getPropertyValue("--chat-composer-base-max-height")
      );

      setHideSuggestions(
        shouldHideSuggestions(contentHeight, normalMaxHeight, hasSentMessageInConversation)
      );
      textarea.style.height = `${contentHeight}px`;
    };

    syncDraftSize();
    window.addEventListener("resize", syncDraftSize);
    return () => window.removeEventListener("resize", syncDraftSize);
  }, [draft, hasSentMessageInConversation]);

  const selectedBook = books.find((book) => String(book.id) === bookId);
  const currentGrade = grades.find((grade) => grade.number === gradeNumber);
  const isUpperSecondary = gradeNumber !== null && gradeNumber >= 10;
  const hasMajor = Boolean(majorCode);
  const branchRequiresField = isUpperSecondary && (branchCode === "theoretical" || fields.length > 0);
  const canAsk = Boolean(bookId && !busy);

  useEffect(() => {
    if (!appliedDefaultModeRef.current && preferences.general.default_tutor_mode && messages.length === 0) {
      setTutoringMode(preferences.general.default_tutor_mode);
      appliedDefaultModeRef.current = true;
    }
  }, [messages.length, preferences.general.default_tutor_mode]);

  const loadChatHistory = useCallback(
    async (tokenOverride?: string | null) => {
      const token = tokenOverride !== undefined ? tokenOverride : getActiveToken();
      if (!token && !currentUser) return;
      try {
        const response = await fetch("/api/v1/tutor/sessions", {
          cache: "no-store",
          credentials: "same-origin",
          headers: buildUserAuthHeaders(token),
        });
        if (!response.ok) return;
        const items = (await response.json()) as ChatSessionSummary[];
        setChatHistory(items);
      } catch {
        // Ignore silent history fetch failure
      }
    },
    [currentUser, getActiveToken]
  );

  const loadExamHistory = useCallback(
    async (tokenOverride?: string | null) => {
      const token = tokenOverride !== undefined ? tokenOverride : getActiveToken();
      if (!token && !currentUser) return;
      try {
        const response = await fetch("/api/v1/exams", {
          cache: "no-store",
          credentials: "same-origin",
          headers: buildUserAuthHeaders(token),
        });
        if (!response.ok) return;
        const items = (await response.json()) as ExamSummary[];
        setExamHistory(items);
      } catch {
        // Ignore silent history fetch failure
      }
    },
    [currentUser, getActiveToken]
  );

  // Load curriculum, status, and public plans once
  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const [gradeResponse, branchResponse] = await Promise.all([
          fetch("/api/v1/curriculum/grades"),
          fetch("/api/v1/curriculum/branches?grade_number=12"),
        ]);
        if (!gradeResponse.ok || !branchResponse.ok) {
          throw new Error(
            lang === "en"
              ? "Curriculum catalog is unavailable"
              : "کتابخانهٔ آموزشی در دسترس نیست"
          );
        }
        const gradeData = (await gradeResponse.json()) as GradeOption[];
        const branchData = (await branchResponse.json()) as BranchOption[];
        if (cancelled) return;
        setGrades(gradeData);
        setBranches(branchData);
        selectGradeNumber(
          gradeData.find((item) => item.number === 12)?.number ?? gradeData[0]?.number ?? null
        );
        setBranchCode(branchData.find((item) => item.code === "theoretical")?.code ?? branchData[0]?.code ?? "");
      } catch (error) {
        if (!cancelled) {
          setCurriculumError(
            error instanceof Error
              ? error.message
              : lang === "en"
              ? "Failed to load curriculum"
              : "خطا در دریافت فهرست کتاب‌ها"
          );
        }
      }
    })();

    fetch("/api/v1/system/status")
      .then((response) => (response.ok ? response.json() : null))
      .then((status: { mode?: string } | null) => {
        if (!cancelled) setDemoMode(status?.mode === "demo");
      })
      .catch(() => {
        if (!cancelled) setDemoMode(false);
      });

    fetch("/api/v1/plans", { cache: "no-store" })
      .then((response) => (response.ok ? response.json() : null))
      .then((plansData: PublicPlansPayload | null) => {
        if (!cancelled && plansData) setPlansPayload(plansData);
      })
      .catch(() => undefined);

    return () => {
      cancelled = true;
    };
  }, [lang, selectGradeNumber]);

  const currentUserId = currentUser?.id ?? null;

  // Sync chat & exam history when authenticated user changes
  useEffect(() => {
    if (!currentUserId) return;
    let active = true;
    const token = getActiveToken();
    void (async () => {
      if (!active) return;
      await Promise.all([loadChatHistory(token), loadExamHistory(token)]);
    })();
    return () => {
      active = false;
    };
  }, [currentUserId, getActiveToken, loadChatHistory, loadExamHistory]);

  // Redirect payment callback query params to /account/upgrade if user lands on / with Authority
  useEffect(() => {
    if (!currentUser || typeof window === "undefined") return;
    const params = new URLSearchParams(window.location.search);
    if (params.get("Authority")) {
      router.replace(`/account/upgrade${window.location.search}`);
    }
  }, [currentUser, router]);

  useEffect(() => {
    let cancelled = false;
    let controller: AbortController | null = null;
    void (async () => {
      // Defer one microtask: effects run after paint and microtasks run before the next
      // paint, so the reset+fetch sequence is unchanged — it is just not synchronous
      // inside the effect (React 19 cascading-render rule).
      await Promise.resolve();
      if (cancelled || !gradeNumber) return;
      if (isUpperSecondary && (!branchCode || (branchRequiresField && !majorCode))) {
        setBooks([]);
        setBookId("");
        return;
      }
      controller = new AbortController();
      const query = new URLSearchParams({ grade_number: String(gradeNumber) });
      if (isUpperSecondary) {
        query.set("branch_code", branchCode);
        if (majorCode) query.set("field_code", majorCode);
      }
      try {
        const response = await fetch(`/api/v1/curriculum/books?${query.toString()}`, {
          signal: controller.signal,
        });
        const payload = await response.json();
        if (cancelled) return;
        if (!response.ok) {
          throw new Error(
            errorMessage(
              payload,
              lang === "en" ? "No books found for this selection" : "کتابی برای این انتخاب پیدا نشد"
            )
          );
        }
        setBooks(payload as BookOption[]);
        setCurriculumError("");
      } catch (error: unknown) {
        if (error instanceof DOMException && error.name === "AbortError") return;
        setCurriculumError(
          error instanceof Error
            ? error.message
            : lang === "en"
            ? "Failed to load books"
            : "خطا در دریافت کتاب‌ها"
        );
      }
    })();
    return () => {
      cancelled = true;
      controller?.abort();
    };
  }, [gradeNumber, branchCode, majorCode, isUpperSecondary, branchRequiresField, lang]);

  useEffect(() => {
    let cancelled = false;
    let controller: AbortController | null = null;
    void (async () => {
      await Promise.resolve();
      if (cancelled || !isUpperSecondary || !branchCode) {
        if (!cancelled) setFields([]);
        return;
      }
      controller = new AbortController();
      try {
        const response = await fetch(
          `/api/v1/curriculum/fields?branch_code=${encodeURIComponent(branchCode)}`,
          {
            signal: controller.signal,
            cache: "no-store",
          }
        );
        if (!response.ok) throw new Error("field catalogue unavailable");
        if (cancelled) return;
        setFields((await response.json()) as FieldOption[]);
      } catch (error: unknown) {
        if (error instanceof DOMException && error.name === "AbortError") return;
        setFields([]);
      }
    })();
    return () => {
      cancelled = true;
      controller?.abort();
    };
  }, [branchCode, isUpperSecondary]);

  const clearAttachments = useCallback(() => {
    setImageFile(null);
    setAudioFile(null);
    setRecordedSeconds(null);
    if (imageInputRef.current) imageInputRef.current.value = "";
  }, []);

  const resetChat = useCallback(() => {
    setMessages([]);
    setHasSentMessageInConversation(false);
    setActiveChatId(null);
    setDraft("");
    setMessageError("");
    clearAttachments();
    setSidebarOpen(false);
    window.setTimeout(() => inputRef.current?.focus(), 0);
  }, [clearAttachments]);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        resetChat();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [resetChat]);

  useEffect(() => {
    if (!messages.length && !busy) return;
    document.getElementById("message-end")?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages.length, busy]);

  const [flashcardBusyId, setFlashcardBusyId] = useState<string | null>(null);
  const [flashcardNotice, setFlashcardNotice] = useState<{ text: string; deckId: number | null } | null>(null);

  // Server resolves the message text and citations from the saved chat session; the client sends only ids.
  const convertMessageToFlashcards = useCallback(
    async (message: ChatMessage) => {
      if (!activeChatId) return;
      setFlashcardBusyId(message.id);
      setFlashcardNotice(null);
      try {
        const response = await authFetch("/api/v1/flashcards/generate", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            source: "chat",
            chat_session_id: activeChatId,
            message_ids: [message.id],
            count: 5,
          }),
        });
        const payload = await response.json().catch(() => null);
        if (!response.ok) {
          setFlashcardNotice({
            text: errorMessage(
              payload,
              lang === "en" ? "Could not create flashcards" : "ساخت فلش‌کارت ناموفق بود"
            ),
            deckId: null,
          });
          return;
        }
        const created = payload as { deck_id: number; created_count: number };
        setFlashcardNotice({
          text:
            lang === "en"
              ? `${created.created_count} flashcards created from this answer.`
              : `${formatNumber(created.created_count, lang)} فلش‌کارت از این پاسخ ساخته شد.`,
          deckId: created.deck_id,
        });
      } catch {
        setFlashcardNotice({
          text: lang === "en" ? "Could not reach the server" : "ارتباط با سرور برقرار نشد",
          deckId: null,
        });
      } finally {
        setFlashcardBusyId(null);
      }
    },
    [activeChatId, authFetch, lang]
  );

  // Phase 02 handoff: save a tutor answer into the learning notebook of the same
  // book. Provenance (book / chapter / printed page) travels in the block metadata
  // so the source is never lost between tools. Uses only existing APIs:
  // GET/POST /notebooks and POST /notebooks/{id}/blocks.
  const [notebookBusyId, setNotebookBusyId] = useState<string | null>(null);
  const [notebookNotice, setNotebookNotice] = useState<{ text: string; notebookId: number | null } | null>(
    null
  );

  const convertMessageToNotebook = useCallback(
    async (message: ChatMessage) => {
      const book = selectedBook;
      if (!book || notebookBusyId !== null) return; // busy-guard: ignore re-clicks while a save is in flight
      setNotebookBusyId(message.id);
      setNotebookNotice(null);
      try {
        const listResponse = await authFetch("/api/v1/notebooks");
        const listPayload = listResponse.ok ? await listResponse.json().catch(() => null) : null;
        // The endpoint returns {"items": [...]} (same envelope NotebookWorkspace
        // reads); tolerate a bare array defensively so an existing per-book
        // notebook is found instead of duplicated on every handoff.
        const listItems: Array<{ id: number; book_id: number | null }> = Array.isArray(listPayload)
          ? listPayload
          : Array.isArray((listPayload as { items?: unknown } | null)?.items)
            ? ((listPayload as { items: Array<{ id: number; book_id: number | null }> }).items)
            : [];
        let notebook: { id: number } | null =
          listResponse.ok
            ? (listItems.find((nb: { book_id: number | null }) => nb.book_id === book.id) ?? null)
            : null;
        if (!notebook) {
          // dedupe_book=1: the server reuses an existing per-book notebook under
          // a row lock, so parallel handoffs cannot spawn duplicates.
          const createResponse = await authFetch("/api/v1/notebooks?dedupe_book=1", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              title: lang === "en" ? `Notebook — ${book.title}` : `دفترچهٔ ${book.title}`,
              book_id: book.id,
            }),
          });
          const created = createResponse.ok ? await createResponse.json().catch(() => null) : null;
          if (!createResponse.ok || !created?.id) {
            setNotebookNotice({
              text:
                lang === "en"
                  ? "Could not open a notebook for this book"
                  : "ساخت دفترچه برای این کتاب ناموفق بود",
              notebookId: null,
            });
            return;
          }
          notebook = { id: Number(created.id) };
        }
        // Stable handoff identity: the backend replays the existing block when
        // the same conversation/message is saved again (retry, parallel POST).
        const block = buildNotebookBlockFromMessage(message, book.title ?? "", {
          conversationId: activeChatId,
          messageId: message.id,
        });
        const blockResponse = await authFetch(`/api/v1/notebooks/${notebook.id}/blocks`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(block),
        });
        if (!blockResponse.ok) {
          const errorPayload = await blockResponse.json().catch(() => null);
          setNotebookNotice({
            text: errorMessage(
              errorPayload,
              lang === "en" ? "Could not add to notebook" : "افزودن به دفترچه ناموفق بود"
            ),
            notebookId: null,
          });
          return;
        }
        const savedBlock = (await blockResponse.json().catch(() => null)) as
          | { idempotent_replay?: boolean }
          | null;
        setNotebookNotice({
          text:
            lang === "en"
              ? savedBlock?.idempotent_replay
                ? "Already in this book's notebook."
                : "Saved to this book's notebook."
              : savedBlock?.idempotent_replay
                ? "این پاسخ از قبل در دفترچهٔ این کتاب بود."
                : "به دفترچهٔ این کتاب اضافه شد.",
          notebookId: notebook.id,
        });
      } catch {
        setNotebookNotice({
          text: lang === "en" ? "Could not reach the server" : "ارتباط با سرور برقرار نشد",
          notebookId: null,
        });
      } finally {
        setNotebookBusyId(null);
      }
    },
    [activeChatId, authFetch, lang, notebookBusyId, selectedBook]
  );

  const persistConversation = useCallback(
    async (
      existingSessionId: string | null,
      nextMessages: ChatMessage[],
      firstPrompt: string,
      selectedGrade: number,
      selectedMajor: string | null,
      selectedBookId: number,
      mode: TutorMode
    ) => {
      if (!preferences.privacy.save_chat_history) return existingSessionId;
      const token = getActiveToken();
      if (!token) return existingSessionId;
      try {
        if (existingSessionId) {
          const response = await authFetch(`/api/v1/tutor/sessions/${existingSessionId}`, {
            method: "PUT",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ mode, messages: nextMessages }),
          });
          if (response.ok) {
            await loadChatHistory(token);
            return existingSessionId;
          }
        }
        const response = await authFetch("/api/v1/tutor/sessions", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            book_id: selectedBookId,
            grade_number: selectedGrade,
            major_code: selectedMajor,
            mode,
            title: makeChatTitle(firstPrompt, lang),
            messages: nextMessages,
          }),
        });
        if (!response.ok) return existingSessionId;
        const created = (await response.json()) as ChatSessionDetail;
        setActiveChatId(created.id);
        await loadChatHistory(token);
        return created.id;
      } catch {
        return existingSessionId;
      }
    },
    [authFetch, getActiveToken, lang, loadChatHistory, preferences.privacy.save_chat_history]
  );

  /**
   * Phase 4 text turn: streamed answer with Stop and Regenerate.
   * Stop/failure restores `snapshot` exactly, so nothing from the turn is persisted.
   */
  const runTextTurn = useCallback(
    async (args: {
      query: string;
      snapshot: ChatMessage[];
      threadBase: ChatMessage[];
      regenerateOf: string | null;
      regenerateOfEdit?: string | null;
      restoreDraft: boolean;
    }) => {
      const { query, snapshot, threadBase, regenerateOf, restoreDraft } = args;
      const placeholderId = crypto.randomUUID();
      const en = lang === "en";
      setMessages([...threadBase, { id: placeholderId, role: "assistant", content: "", pending: true }]);
      setMessageError("");
      setBusy(true);
      const started = await startTutorStream(authFetch, {
        query,
        grade_number: gradeNumber,
        major_code: hasMajor ? majorCode : null,
        branch_code: isUpperSecondary ? branchCode : null,
        book_id: Number(bookId),
        mode: tutoringMode,
        auto_mode: autoMode,
        chat_session_id: activeChatId,
        // Editing re-runs the same turn, so the replaced answer is marked as
        // regenerated instead of leaving an orphaned audit row.
        regenerate_of: regenerateOf ?? args.regenerateOfEdit ?? null,
      });
      if (!started.ok) {
        setMessages(snapshot);
        if (restoreDraft) setDraft(query);
        if (started.status === 401) {
          openLoginModal(
            en ? "Please sign in again." : "لطفاً دوباره وارد حساب خود شوید."
          );
        } else if (started.status === 402) {
          setMessageError(
            started.detail ||
              (en
                ? "Your token quota is depleted. Visit Upgrade Plan to renew."
                : "اعتبار توکن شما به پایان رسیده است. از بخش ارتقای پلن اعتبار خود را تمدید کنید.")
          );
          void refreshAccount();
        } else {
          setMessageError(
            started.detail || (en ? "No response received. Please try again." : "پاسخی دریافت نشد. دوباره تلاش کن.")
          );
        }
        setBusy(false);
        return;
      }

      setStreamingId(started.streamId);
      let outcome: TutorStreamOutcome;
      try {
        outcome = await consumeTutorStream(authFetch, started.streamId, (chunk) => {
          setMessages((prev) =>
            prev.map((item) => (item.id === placeholderId ? { ...item, content: item.content + chunk } : item))
          );
        });
      } catch {
        outcome = { status: "error", text: "", final: null };
      }
      setStreamingId(null);

      if (outcome.status !== "done" || !outcome.final) {
        setMessages(snapshot);
        if (restoreDraft) setDraft(query);
        if (outcome.status === "error") {
          setMessageError(en ? "The answer was interrupted. Please try again." : "پاسخ قطع شد. دوباره تلاش کن.");
        }
        setBusy(false);
        window.setTimeout(() => inputRef.current?.focus(), 0);
        return;
      }

      const final = outcome.final;
      const turnMode = (final.mode ?? tutoringMode) as TutorMode;
      const assistantMessage: ChatMessage = {
        id: placeholderId,
        role: "assistant",
        content: outcome.text,
        sources: final.sources,
        blocks: final.blocks,
        streamId: started.streamId,
        routedMode: final.router ? turnMode : undefined,
        routerSource: final.router?.source,
        noAnswer: final.no_answer === true,
        noAnswerReason: final.no_answer_reason,
        auditId: final.audit_id ?? null,
      };
      const fullThread = [...threadBase, assistantMessage];
      setMessages(fullThread);
      if (final.usage) {
        const usage = final.usage;
        setCurrentUser((prev) =>
          prev
            ? {
                ...prev,
                tokens_remaining: usage.tokens_remaining,
                tokens_used_total: prev.tokens_used_total + usage.total_tokens,
                tokens_used_today: prev.tokens_used_today + usage.total_tokens,
              }
            : prev
        );
      }
      await persistConversation(
        activeChatId,
        fullThread,
        query,
        gradeNumber as number,
        hasMajor ? majorCode : null,
        Number(bookId),
        turnMode
      );
      setBusy(false);
      window.setTimeout(() => inputRef.current?.focus(), 0);
    },
    [
      activeChatId,
      authFetch,
      autoMode,
      bookId,
      gradeNumber,
      hasMajor,
      isUpperSecondary,
      branchCode,
      lang,
      majorCode,
      openLoginModal,
      persistConversation,
      refreshAccount,
      setCurrentUser,
      tutoringMode,
    ]
  );

  const stopCurrentTurn = useCallback(async () => {
    if (!streamingId) return;
    await stopTutorStream(authFetch, streamingId);
  }, [authFetch, streamingId]);

  // Read-aloud state lives in a tiny shared player so only one answer talks.
  useEffect(() => subscribeSpeakState(setSpeak), []);

  // Reload the votes already cast in this conversation, so the thumbs show
  // their state after a refresh or when an old session is reopened.
  useEffect(() => {
    if (!currentUser || !activeChatId) return;
    let cancelled = false;
    void (async () => {
      try {
        const response = await authFetch(
          `/api/v1/feedback/answer/mine?chat_session_id=${encodeURIComponent(activeChatId)}`
        );
        if (!response.ok) return;
        const payload = (await response.json()) as {
          items?: { id: string; verdict: "up" | "down"; audit_id: string | null }[];
        };
        if (cancelled) return;
        const next: Record<string, { verdict: "up" | "down"; id: string | null }> = {};
        for (const item of payload.items ?? []) {
          if (item.audit_id) next[item.audit_id] = { verdict: item.verdict, id: item.id };
        }
        setFeedbackVotes(next);
      } catch {
        // Feedback state is best-effort; the bar still works without it.
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [activeChatId, authFetch, currentUser]);

  const copyAnswer = useCallback(
    async (message: ChatMessage) => {
      const text = message.content ?? "";
      try {
        if (navigator.clipboard?.writeText) {
          await navigator.clipboard.writeText(text);
        } else {
          // Older/insecure contexts: fall back to a hidden textarea.
          const helper = document.createElement("textarea");
          helper.value = text;
          helper.setAttribute("readonly", "");
          helper.style.position = "fixed";
          helper.style.opacity = "0";
          document.body.appendChild(helper);
          helper.select();
          document.execCommand("copy");
          document.body.removeChild(helper);
        }
        setCopyErrorId(null);
      } catch {
        setCopyErrorId(message.id);
        setMessageError(
          lang === "en" ? "Could not copy the answer." : "کپی پاسخ انجام نشد."
        );
      }
    },
    [lang]
  );

  const readAnswerAloud = useCallback(
    async (message: ChatMessage) => {
      const ok = await speakMessage({
        id: message.id,
        text: message.content ?? "",
        bookId: selectedBook?.id ?? null,
        authFetch,
      });
      if (!ok) {
        setMessageError(
          lang === "en"
            ? "Read aloud is not available for this answer."
            : "خواندن صوتی این پاسخ ممکن نشد."
        );
      }
    },
    [authFetch, lang, selectedBook]
  );

  const submitFeedback = useCallback(
    async (message: ChatMessage, verdict: "up" | "down", reason?: FeedbackReasonId, note?: string) => {
      if (!currentUser) {
        openLoginModal(
          lang === "en"
            ? "Sign in to send feedback."
            : "برای ثبت بازخورد، ابتدا با شماره موبایل وارد شوید."
        );
        return;
      }
      const voteKey = message.auditId ?? message.id;
      const previous = feedbackVotes[voteKey];
      // Tapping the same thumb again withdraws the vote.
      if (!reason && previous?.verdict === verdict && previous.id) {
        setFeedbackVotes((current) => {
          const next = { ...current };
          delete next[voteKey];
          return next;
        });
        await authFetch(`/api/v1/feedback/answer/${previous.id}`, { method: "DELETE" }).catch(
          () => undefined
        );
        return;
      }
      setFeedbackBusy(true);
      try {
        const response = await authFetch("/api/v1/feedback/answer", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            verdict,
            reason: verdict === "down" ? reason ?? "other" : null,
            note: note || null,
            audit_id: message.auditId ?? null,
            chat_session_id: activeChatId,
            feature_key: "chat",
            mode: message.routedMode ?? tutoringMode,
            answer_preview: (message.content ?? "").slice(0, 400),
          }),
        });
        if (!response.ok) throw new Error("feedback failed");
        const payload = (await response.json()) as { id: string; verdict: "up" | "down" };
        setFeedbackVotes((current) => ({
          ...current,
          [voteKey]: { verdict: payload.verdict, id: payload.id },
        }));
        setFeedbackTarget(null);
        setFeedbackBusy(false);
        setMessageError("");
      } catch {
        setFeedbackBusy(false);
        setMessageError(
          lang === "en" ? "Feedback could not be saved." : "ثبت بازخورد انجام نشد."
        );
      }
    },
    [
      activeChatId,
      authFetch,
      currentUser,
      feedbackVotes,
      lang,
      openLoginModal,
      tutoringMode,
    ]
  );

  const startEditingMessage = useCallback((message: ChatMessage) => {
    setEditingMessageId(message.id);
    setDraft(message.content ?? "");
    setOpenSourcesId(null);
    window.setTimeout(() => {
      inputRef.current?.focus();
      const length = inputRef.current?.value.length ?? 0;
      inputRef.current?.setSelectionRange(length, length);
    }, 0);
  }, []);

  const cancelEditing = useCallback(() => {
    setEditingMessageId(null);
    setDraft("");
  }, []);

  const regenerateLastAnswer = useCallback(async () => {
    if (busy) return;
    let index = -1;
    for (let i = messages.length - 1; i >= 0; i -= 1) {
      if (messages[i].role === "assistant") {
        index = i;
        break;
      }
    }
    if (index < 1 || messages[index - 1].role !== "user") return;
    const question = messages[index - 1];
    if (question.attachment) return; // image/audio turns are not re-sent as text
    await runTextTurn({
      query: question.content,
      snapshot: messages,
      threadBase: messages.slice(0, index),
      regenerateOf: messages[index].streamId ?? null,
      restoreDraft: false,
    });
  }, [busy, messages, runTextTurn]);

  const sendMessage = useCallback(async () => {
    const query = draft.trim();
    if ((!query && !imageFile && !audioFile) || !bookId || gradeNumber === null || busy) return;

    const token = getActiveToken();
    if (!currentUser || !token) {
      openLoginModal(
        lang === "en"
          ? "Sign in with your mobile number to ask the tutor."
          : "برای پرسش از معلم، ابتدا با شماره موبایل خود وارد شوید."
      );
      return;
    }

    setHasSentMessageInConversation(true);

    if (!imageFile && !audioFile) {
      const questionMessage: ChatMessage = { id: crypto.randomUUID(), role: "user", content: query };
      // Editing a sent question: the thread continues from that message, so the
      // old answer (and everything after it) is replaced — exactly like ChatGPT.
      const editIndex = editingMessageId
        ? messages.findIndex((item) => item.id === editingMessageId)
        : -1;
      const threadBase =
        editIndex >= 0
          ? [...messages.slice(0, editIndex), { ...messages[editIndex], content: query }]
          : [...messages, questionMessage];
      setDraft("");
      setEditingMessageId(null);
      await runTextTurn({
        query,
        snapshot: messages,
        threadBase,
        regenerateOf: null,
        regenerateOfEdit: editIndex >= 0 ? messages[editIndex + 1]?.streamId ?? null : null,
        restoreDraft: true,
      });
      return;
    }

    const attachment = imageFile?.name ?? audioFile?.name;
    const userMessage: ChatMessage = {
      id: crypto.randomUUID(),
      role: "user",
      content:
        query ||
        (imageFile
          ? lang === "en"
            ? "Solve this exercise from the attached image."
            : "این سؤال را از روی تصویر حل کن."
          : lang === "en"
          ? "Answer this recorded voice question."
          : "این سؤال را از روی صدا پاسخ بده."),
      attachment,
    };
    const priorMessages = messages;
    const withUser = [...priorMessages, userMessage];
    setMessages(withUser);
    setDraft("");
    setMessageError("");
    setBusy(true);
    try {
      const response = await (imageFile || audioFile
        ? (async () => {
            const form = new FormData();
            form.set(imageFile ? "image" : "audio", imageFile ?? (audioFile as File));
            form.set("grade_number", String(gradeNumber));
            form.set("book_id", bookId);
            form.set("mode", tutoringMode);
            if (hasMajor && majorCode) form.set("major_code", majorCode);
            if (isUpperSecondary && branchCode) form.set("branch_code", branchCode);
            if (activeChatId) form.set("chat_session_id", activeChatId);
            const endpoint = imageFile ? "/api/v1/tutor/ask-image" : "/api/v1/tutor/ask-audio";
            return authFetch(endpoint, { method: "POST", body: form });
          })()
        : authFetch("/api/v1/tutor/ask", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              query,
              grade_number: gradeNumber,
              major_code: hasMajor ? majorCode : null,
              branch_code: isUpperSecondary ? branchCode : null,
              book_id: Number(bookId),
              mode: tutoringMode,
            }),
          }));
      const payload = await response.json().catch(() => ({}));
      if (response.status === 401) {
        setMessages(priorMessages);
        openLoginModal(
          errorMessage(
            payload,
            lang === "en" ? "Please sign in again." : "لطفاً دوباره وارد حساب خود شوید."
          )
        );
        return;
      }
      if (response.status === 402) {
        setMessages(priorMessages);
        setMessageError(
          errorMessage(
            payload,
            lang === "en"
              ? "Your token quota is depleted. Visit Upgrade Plan to renew."
              : "اعتبار توکن شما به پایان رسیده است. از بخش ارتقای پلن اعتبار خود را تمدید کنید."
          )
        );
        void refreshAccount();
        return;
      }
      if (!response.ok) {
        throw new Error(
          errorMessage(
            payload,
            lang === "en"
              ? "No response received. Please try again."
              : "پاسخی دریافت نشد. دوباره تلاش کن."
          )
        );
      }

      const result = payload as TutorResponse;
      const detail = result.recognized_question
        ? `${lang === "en" ? "Recognized question:" : "صورت سؤال خوانده‌شده:"} ${result.recognized_question}\n\n${result.answer}`
        : result.transcript
        ? `${lang === "en" ? "Transcript:" : "متن تشخیص‌داده‌شده:"} ${result.transcript}\n\n${result.answer}`
        : result.answer;
      const assistantMessage: ChatMessage = {
        id: crypto.randomUUID(),
        role: "assistant",
        content: detail,
        sources: result.sources,
        noAnswer: result.no_answer === true,
        noAnswerReason: result.no_answer_reason,
        // Typed blocks describe the plain answer only; prefixed transcripts stay markdown.
        blocks: detail === result.answer ? result.blocks : undefined,
      };
      const fullThread = [...withUser, assistantMessage];
      setMessages(fullThread);
      if (result.usage) {
        setCurrentUser((prev) =>
          prev
            ? {
                ...prev,
                tokens_remaining: result.usage!.tokens_remaining,
                tokens_used_total: prev.tokens_used_total + result.usage!.total_tokens,
                tokens_used_today: prev.tokens_used_today + result.usage!.total_tokens,
              }
            : prev
        );
      }
      if (result.uncertain_parts?.length) {
        setMessageError(
          `${lang === "en" ? "Uncertain parts:" : "بخش‌های نامطمئن تصویر:"} ${result.uncertain_parts.join("، ")}`
        );
      }
      clearAttachments();
      await persistConversation(
        activeChatId,
        fullThread,
        userMessage.content,
        gradeNumber,
        hasMajor ? majorCode : null,
        Number(bookId),
        tutoringMode
      );
    } catch (error) {
      setMessageError(
        error instanceof Error
          ? error.message
          : lang === "en"
          ? "Could not reach tutor service"
          : "ارتباط با معلم برقرار نشد"
      );
    } finally {
      setBusy(false);
      window.setTimeout(() => inputRef.current?.focus(), 0);
    }
  }, [
    activeChatId,
    audioFile,
    authFetch,
    bookId,
    busy,
    clearAttachments,
    currentUser,
    draft,
    editingMessageId,
    getActiveToken,
    gradeNumber,
    branchCode,
    isUpperSecondary,
    hasMajor,
    imageFile,
    lang,
    majorCode,
    messages,
    openLoginModal,
    persistConversation,
    refreshAccount,
    runTextTurn,
    setCurrentUser,
    tutoringMode,
  ]);

  const openChatSession = useCallback(
    async (sessionId: string) => {
      const token = getActiveToken();
      if (!token) {
        openLoginModal();
        return;
      }
      setMessageError("");
      try {
        const response = await authFetch(`/api/v1/tutor/sessions/${sessionId}`);
        if (!response.ok) {
          throw new Error(lang === "en" ? "Conversation not found" : "گفت‌وگو پیدا نشد");
        }
        const detail = (await response.json()) as ChatSessionDetail;
        selectGradeNumber(detail.grade_number);
        setMajorCode(detail.major_code === "general" ? "" : detail.major_code);
        setBranchCode(detail.branch_code ?? (detail.major_code !== "general" ? "theoretical" : ""));
        setBookId(String(detail.book_id));
        setTutoringMode(detail.mode);
        setMessages(detail.messages ?? []);
        setHasSentMessageInConversation(false);
        setActiveChatId(detail.id);
        clearAttachments();
        setSidebarOpen(false);
      } catch (error) {
        setMessageError(
          error instanceof Error
            ? error.message
            : lang === "en"
            ? "Could not open chat"
            : "بازکردن گفت‌وگو انجام نشد"
        );
      }
    },
    [authFetch, clearAttachments, getActiveToken, lang, openLoginModal, selectGradeNumber]
  );

  const deleteChatSession = async (sessionId: string) => {
    const token = getActiveToken();
    if (!token) return;
    try {
      const response = await authFetch(`/api/v1/tutor/sessions/${sessionId}`, {
        method: "DELETE",
      });
      if (!response.ok) return;
      setChatHistory((prev) => prev.filter((item) => item.id !== sessionId));
      if (activeChatId === sessionId) {
        resetChat();
      }
    } catch {
      // Ignore silent delete error
    }
  };

  const toggleChatPin = async (chatId: string, pinned: boolean) => {
    if (!currentUser) return;
    setSidebarMenuBusy(true);
    // Optimistic: the row re-sorts immediately; the server response re-syncs.
    setChatHistory((prev) => prev.map((item) => (item.id === chatId ? { ...item, pinned } : item)));
    try {
      const response = await authFetch(`/api/v1/tutor/sessions/${chatId}/pin`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ pinned }),
      });
      if (!response.ok) throw new Error("pin failed");
      toast.success(
        pinned
          ? lang === "en"
            ? "Chat pinned to the top."
            : "گفت‌وگو سنجاق شد و بالای فهرست ماند."
          : lang === "en"
          ? "Pin removed."
          : "سنجاق گفت‌وگو برداشته شد."
      );
      const token = getActiveToken();
      if (token) void loadChatHistory(token);
    } catch {
      setChatHistory((prev) =>
        prev.map((item) => (item.id === chatId ? { ...item, pinned: !pinned } : item))
      );
      toast.error(lang === "en" ? "Could not update the pin." : "سنجاق کردن انجام نشد.");
    } finally {
      setSidebarMenuBusy(false);
    }
  };

  const renameChat = async () => {
    if (!renamingChat) return;
    const title = renamingChat.draft.trim();
    if (!title) return;
    setSidebarMenuBusy(true);
    try {
      const response = await authFetch(`/api/v1/tutor/sessions/${renamingChat.id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ title }),
      });
      if (!response.ok) throw new Error("rename failed");
      setChatHistory((prev) =>
        prev.map((item) => (item.id === renamingChat.id ? { ...item, title } : item))
      );
      setRenamingChat(null);
      toast.success(lang === "en" ? "Chat renamed." : "نام گفت‌وگو تغییر کرد.");
      const token = getActiveToken();
      if (token) void loadChatHistory(token);
    } catch {
      toast.error(lang === "en" ? "Rename failed." : "تغییر نام انجام نشد.");
    } finally {
      setSidebarMenuBusy(false);
    }
  };

  const openExamHistory = useCallback(async () => {
    const token = getActiveToken();
    if (!currentUser || !token) {
      setSidebarOpen(false);
      openLoginModal(
        lang === "en"
          ? "Sign in to view or take timed exams."
          : "برای مشاهده و شرکت در آزمون‌ها، ابتدا وارد شوید."
      );
      return;
    }
    setSidebarOpen(false);
    setExamHistoryOpen(true);
    setHistoryLoading(true);
    await loadExamHistory(token);
    setHistoryLoading(false);
  }, [currentUser, getActiveToken, lang, loadExamHistory, openLoginModal]);

  const openSavedExam = useCallback(
    async (examId: string) => {
      const token = getActiveToken();
      if (!token) {
        openLoginModal();
        return;
      }
      setBusy(true);
      setMessageError("");
      try {
        const response = await authFetch(`/api/v1/exams/${examId}`);
        const payload = await response.json();
        if (!response.ok) {
          throw new Error(
            errorMessage(
              payload,
              lang === "en" ? "Failed to open exam" : "دریافت آزمون انجام نشد"
            )
          );
        }
        setActiveExam(payload as Exam);
        setExamHistoryOpen(false);
      } catch (error) {
        setMessageError(
          error instanceof Error
            ? error.message
            : lang === "en"
            ? "Failed to load exam"
            : "دریافت آزمون انجام نشد"
        );
      } finally {
        setBusy(false);
      }
    },
    [authFetch, getActiveToken, lang, openLoginModal]
  );

  /** Tear the recorder down and keep (or discard) the captured audio. */
  const finishRecording = useCallback((keep: boolean) => {
    const seconds = recordingSecondsRef.current;
    setRecording(false);
    setRecordingSeconds(0);
    recordingSecondsRef.current = 0;
    setRecordingStream(null);
    const recorder = recorderRef.current;
    recorderRef.current = null;
    // Stop the recorder first (it flushes the final chunk), then release the mic.
    if (recorder && recorder.state !== "inactive") {
      if (!keep) {
        // Discarding: drop the chunks so onstop never creates a file.
        recorder.ondataavailable = null;
        recorder.onstop = null;
        audioChunks.current = [];
      }
      try {
        recorder.stop();
      } catch {
        /* already stopped */
      }
    }
    streamRef.current?.getTracks().forEach((track) => track.stop());
    streamRef.current = null;
    if (keep && seconds > 0) setRecordedSeconds(seconds);
    if (!keep) {
      setRecordedSeconds(null);
      setAudioFile(null);
    }
  }, []);

  const stopRecording = useCallback(() => finishRecording(true), [finishRecording]);
  const discardRecording = useCallback(() => finishRecording(false), [finishRecording]);

  useEffect(() => {
    stopRecordingRef.current = stopRecording;
  }, [stopRecording]);

  // 1 s tick while recording; stops itself at the size/time limit so the upload
  // never trips the backend's 25 MB guard.
  useEffect(() => {
    if (!recording) return;
    const timer = window.setInterval(() => {
      const next = recordingSecondsRef.current + 1;
      recordingSecondsRef.current = next;
      setRecordingSeconds(next);
      if (next >= MAX_RECORDING_SECONDS) stopRecordingRef.current();
    }, 1000);
    return () => window.clearInterval(timer);
  }, [recording]);

  // Release the microphone if the student leaves or the component unmounts.
  useEffect(() => {
    return () => {
      try {
        recorderRef.current?.stop();
      } catch {
        /* not recording */
      }
      streamRef.current?.getTracks().forEach((track) => track.stop());
      streamRef.current = null;
    };
  }, []);

  const startRecording = async () => {
    if (recording) {
      stopRecording();
      return;
    }
    if (!currentUser || !getActiveToken()) {
      openLoginModal(
        lang === "en"
          ? "Sign in to record voice questions."
          : "برای پرسش صوتی، ابتدا با شماره موبایل وارد شوید."
      );
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      streamRef.current = stream;
      audioChunks.current = [];
      const recorder = new MediaRecorder(
        stream,
        MediaRecorder.isTypeSupported("audio/webm") ? { mimeType: "audio/webm" } : undefined
      );
      recorder.ondataavailable = (event) => {
        if (event.data.size) audioChunks.current.push(event.data);
      };
      recorder.onstop = () => {
        const blob = new Blob(audioChunks.current, { type: recorder.mimeType || "audio/webm" });
        setAudioFile(new File([blob], "question.webm", { type: blob.type }));
        setImageFile(null);
      };
      recorderRef.current = recorder;
      recorder.start();
      recordingSecondsRef.current = 0;
      setRecordingSeconds(0);
      setRecordedSeconds(null);
      setImageFile(null);
      setAudioFile(null);
      setRecording(true);
      setRecordingStream(stream);
      setMessageError("");
      inputRef.current?.focus();
    } catch {
      setMessageError(
        lang === "en"
          ? "Enable microphone permissions in your browser to record voice."
          : "برای ضبط صدا، دسترسی میکروفون را در مرورگر فعال کن."
      );
    }
  };

  const createExam = async () => {
    if (!bookId || gradeNumber === null) return;
    const token = getActiveToken();
    if (!currentUser || !token) {
      setExamSetupOpen(false);
      openLoginModal(
        lang === "en"
          ? "Sign in to generate a timed exam."
          : "برای ساخت آزمون زمان‌دار، ابتدا وارد حساب خود شوید."
      );
      return;
    }
    setBusy(true);
    setMessageError("");
    try {
      const response = await authFetch("/api/v1/exams", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          grade_number: gradeNumber,
          major_code: hasMajor ? majorCode : null,
          branch_code: isUpperSecondary ? branchCode : null,
          book_id: Number(bookId),
          question_count: questionCount,
          time_limit_minutes: timeLimit,
          exam_type: examType,
        }),
      });
      const payload = await response.json().catch(() => ({}));
      if (response.status === 401) {
        setExamSetupOpen(false);
        openLoginModal(
          lang === "en"
            ? "Session expired. Please sign in again."
            : "نشست شما منقضی شده است؛ لطفاً دوباره وارد شوید."
        );
        return;
      }
      if (response.status === 402) {
        setExamSetupOpen(false);
        setMessageError(
          errorMessage(
            payload,
            lang === "en" ? "Insufficient token quota." : "سهمیهٔ توکن شما کافی نیست."
          )
        );
        void refreshAccount();
        return;
      }
      if (!response.ok) {
        throw new Error(
          errorMessage(
            payload,
            lang === "en" ? "Exam generation failed" : "ساخت آزمون انجام نشد"
          )
        );
      }
      const exam = payload as Exam;
      if (exam.usage) {
        setCurrentUser((prev) =>
          prev
            ? {
                ...prev,
                tokens_remaining: exam.usage!.tokens_remaining,
                tokens_used_total: prev.tokens_used_total + exam.usage!.total_tokens,
              }
            : prev
        );
      }
      setActiveExam(exam);
      setExamSetupOpen(false);
      void loadExamHistory(token);
    } catch (error) {
      setMessageError(
        error instanceof Error
          ? error.message
          : lang === "en"
          ? "Exam generation failed"
          : "ساخت آزمون انجام نشد"
      );
      setExamSetupOpen(false);
    } finally {
      setBusy(false);
    }
  };

  const suggestions = useMemo(
    () =>
      lang === "en"
        ? [
            "Explain linear motion simply based on the textbook",
            "Solve a step-by-step example from this chapter",
            "What does the slope of the position-time graph mean?",
          ]
        : [
            "فصل حرکت بر خط راست را ساده توضیح بده",
            "از این مبحث یک مثال مرحله‌به‌مرحله حل کن",
            "شیب نمودار مکان-زمان چه چیزی را نشان می‌دهد؟",
          ],
    [lang]
  );

  const visibleMessages = useMemo(() => (currentUser ? messages : []), [currentUser, messages]);
  const lastAssistantId = useMemo(() => {
    for (let i = visibleMessages.length - 1; i >= 0; i -= 1) {
      if (visibleMessages[i].role === "assistant") return visibleMessages[i].id;
    }
    return null;
  }, [visibleMessages]);
  const visibleChatHistory = currentUser ? chatHistory : [];
  const visibleExamHistory = currentUser ? examHistory : [];
  const visibleActiveExam = currentUser ? activeExam : null;

  const handledDeepLinkRef = useRef(false);
  useEffect(() => {
    if (typeof window === "undefined" || handledDeepLinkRef.current) return;
    const params = new URLSearchParams(window.location.search);
    const jumpBookId = params.get("bookId");
    const jumpGrade = params.get("grade");
    const jumpMajor = params.get("major");
    const jumpTopic = params.get("topic");
    const jumpChatId = params.get("chatId");
    const jumpExamId = params.get("examId");
    const jumpAction = params.get("action");

    if (jumpBookId && jumpGrade) {
      handledDeepLinkRef.current = true;
      const timer = window.setTimeout(() => {
        setActiveExam(null);
        selectGradeNumber(Number(jumpGrade));
        setMajorCode(jumpMajor ?? "");
        setBookId(jumpBookId);
        if (jumpTopic) {
          setDraft(
            lang === "en"
              ? `Explain "${jumpTopic}" from this textbook clearly.`
              : `لطفاً مبحث «${jumpTopic}» از این کتاب را توضیح بده.`
          );
        }
        router.replace("/");
      }, 0);
      return () => window.clearTimeout(timer);
    }
    if (jumpChatId && currentUser) {
      handledDeepLinkRef.current = true;
      const timer = window.setTimeout(() => {
        setActiveExam(null);
        void openChatSession(jumpChatId);
        router.replace("/");
      }, 0);
      return () => window.clearTimeout(timer);
    }
    if (jumpExamId && currentUser) {
      handledDeepLinkRef.current = true;
      const timer = window.setTimeout(() => {
        void openSavedExam(jumpExamId);
        router.replace("/");
      }, 0);
      return () => window.clearTimeout(timer);
    }
    if (jumpAction === "new-exam") {
      handledDeepLinkRef.current = true;
      const timer = window.setTimeout(() => {
        setActiveExam(null);
        setExamSetupOpen(true);
        router.replace("/");
      }, 0);
      return () => window.clearTimeout(timer);
    }
    if (jumpAction === "exams" && currentUser) {
      handledDeepLinkRef.current = true;
      const timer = window.setTimeout(() => {
        setActiveExam(null);
        void openExamHistory();
        router.replace("/");
      }, 0);
      return () => window.clearTimeout(timer);
    }
    if (jumpAction === "new-chat") {
      handledDeepLinkRef.current = true;
      const timer = window.setTimeout(() => {
        setActiveExam(null);
        resetChat();
        router.replace("/");
      }, 0);
      return () => window.clearTimeout(timer);
    }
  }, [currentUser, lang, openChatSession, openExamHistory, openSavedExam, resetChat, router, selectGradeNumber]);

  useEffect(() => {
    let cancelled = false;
    const token = getActiveToken();
    if (!token && !currentUser) return;
    void fetchMyCapabilities(buildUserAuthHeaders(token)).then((keys) => {
      if (!cancelled) setEnabledCapabilities(keys);
    });
    return () => {
      cancelled = true;
    };
  }, [currentUser, getActiveToken]);

  // Unknown (null) registry state keeps the legacy menu; otherwise honour the flags.
  const capabilityMenuEnabled = useCallback(
    (key: string) => enabledCapabilities === null || enabledCapabilities.has(key),
    [enabledCapabilities]
  );

  const studentQuickCommands = useMemo<SearchItem[]>(
    () => [
      {
        id: "st-cmd-new-chat",
        category: "chats",
        title: lang === "en" ? "Start New Tutor Chat" : "شروع گفت‌وگوی تازه با معلم",
        subtitle: "Ctrl + K",
        badge: lang === "en" ? "New chat" : "گفت‌وگوی تازه",
        icon: "chat",
        onSelect: () => {
          setActiveExam(null);
          resetChat();
        },
      },
      {
        id: "st-cmd-new-exam",
        category: "exams",
        title: lang === "en" ? "Create New Timed Exam" : "ساخت آزمون زمان‌دار جدید",
        subtitle: lang === "en" ? "Generate questions from textbook" : "طراحی آزمون از صفحه‌های تأییدشده کتاب",
        badge: lang === "en" ? "New exam" : "آزمون جدید",
        icon: "exam",
        onSelect: () => {
          setActiveExam(null);
          setExamHistoryOpen(false);
          setExamSetupOpen(true);
        },
      },
      {
        id: "st-cmd-exam-history",
        category: "exams",
        title: lang === "en" ? "My Exam History & Reports" : "آزمون‌های من و کارنامه‌ها",
        subtitle: lang === "en" ? "Open past exams and scorecards" : "مشاهده آزمون‌های قبلی و کارنامه",
        badge: lang === "en" ? "Archive" : "آرشیو",
        icon: "exam",
        onSelect: () => {
          setActiveExam(null);
          void openExamHistory();
        },
      },
      {
        id: "st-cmd-storage",
        category: "files",
        title: lang === "en" ? "Storage & Uploaded Files" : "مدیریت حافظه و فایل‌های شخصی",
        subtitle: lang === "en" ? "Inspect quota and attachments" : "مشاهده فایل‌ها، تصاویر و صوت‌های آپلودشده",
        badge: lang === "en" ? "Storage" : "حافظه",
        icon: "file",
        onSelect: () => router.push("/account/settings/storage"),
      },
      {
        id: "st-cmd-appearance",
        category: "commands",
        title: lang === "en" ? "Appearance & Theme Settings" : "تنظیمات ظاهر، تم و فونت",
        subtitle: lang === "en" ? "Light/Dark mode, colors, contrast" : "حالت روشن/تاریک، رنگ‌ها و کنتراست",
        badge: lang === "en" ? "Settings" : "تنظیمات",
        icon: "appearance",
        onSelect: () => router.push("/account/settings/appearance"),
      },
      {
        id: "st-cmd-upgrade",
        category: "commands",
        title: lang === "en" ? "Plans & Token Balance" : "ارتقای پلن و موجودی توکن",
        subtitle: lang === "en" ? "Compare plans & usage history" : "مقایسه پلن‌ها و گزارش مصرف",
        badge: lang === "en" ? "Billing" : "اشتراک",
        icon: "plan",
        onSelect: () => router.push("/account/upgrade"),
      },
      {
        id: "st-cmd-profile",
        category: "commands",
        title: lang === "en" ? "User Profile & Phone" : "پروفایل کاربری و تغییر شماره",
        subtitle: lang === "en" ? "Name, email, avatar & phone OTP" : "نام، ایمیل، تصویر پروفایل",
        badge: lang === "en" ? "Account" : "حساب",
        icon: "nav",
        onSelect: () => router.push("/account/profile"),
      },
      {
        id: "st-cmd-help",
        category: "commands",
        title: lang === "en" ? "Help & Keyboard Shortcuts" : "راهنما و کلیدهای میانبر",
        subtitle: lang === "en" ? "Documentation and FAQ" : "پرسش‌های متداول و مستندات",
        badge: lang === "en" ? "Help" : "راهنما",
        icon: "help",
        onSelect: () => router.push("/account/help"),
      },
    ],
    [lang, openExamHistory, resetChat, router]
  );

  const examAuthHeaders = useMemo(() => buildUserAuthHeaders(userTokenState), [userTokenState]);

  if (visibleActiveExam) {
    return (
      <ExamRunner
        exam={visibleActiveExam}
        authHeaders={examAuthHeaders}
        onExit={() => {
          setActiveExam(null);
          void loadExamHistory();
          void refreshAccount();
        }}
        onStartNewExam={() => {
          setActiveExam(null);
          void loadExamHistory();
          void refreshAccount();
          setExamSetupOpen(true);
        }}
      />
    );
  }

  return (
    <div className="app-shell" dir={lang === "en" ? "ltr" : "rtl"}>
      <aside className={`sidebar ${sidebarOpen ? "sidebar-open" : ""}`}>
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

      <main className={`main-panel${hideSuggestions || hasSentMessageInConversation ? " draft-overflow-active" : ""}`}>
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
                href="/account/upgrade"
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
              href="/account/help"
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

        <section className="curriculum-strip" id="today-class">
          <div className="strip-heading">
            <span className="strip-icon">
              <BookOpen size={17} />
            </span>
            <div>
              <b>{lang === "en" ? "Today's Class" : "کلاس امروزت"}</b>
              <span>
                {lang === "en"
                  ? "Pick your textbook so the tutor answers strictly from it."
                  : "کتابت را انتخاب کن تا معلم دقیقاً با همان منبع کمکت کند."}
              </span>
            </div>
          </div>
          <div className="selector-row">
            <ThemedSelect
              label={lang === "en" ? "Grade" : "پایه"}
              value={gradeNumber !== null ? String(gradeNumber) : ""}
              placeholder={lang === "en" ? "Select Grade" : "انتخاب پایه"}
              options={grades.map((grade) => ({
                value: String(grade.number),
                label: grade.title,
              }))}
              onChange={(nextVal) => {
                if (!nextVal) return;
                const nextGrade = Number(nextVal);
                selectGradeNumber(nextGrade);
                setBranchCode(nextGrade >= 10 ? "theoretical" : "");
                setMajorCode("");
                setBooks([]);
                setBookId("");
                setMessages([]);
                setHasSentMessageInConversation(false);
                setActiveChatId(null);
                setMessageError("");
              }}
            />
            {isUpperSecondary && (
              <ThemedSelect
                label={lang === "en" ? "Branch" : "شاخه"}
                value={branchCode}
                placeholder={lang === "en" ? "Select Branch" : "انتخاب شاخه"}
                emptyOptionLabel={lang === "en" ? "Select Branch" : "انتخاب شاخه"}
                options={branches.map((branch) => ({
                  value: branch.code,
                  label: branch.title,
                }))}
                onChange={(nextVal) => {
                  setBranchCode(nextVal);
                  setMajorCode("");
                  setFields([]);
                  setBooks([]);
                  setBookId("");
                  setMessages([]);
                  setHasSentMessageInConversation(false);
                  setActiveChatId(null);
                  setMessageError("");
                }}
              />
            )}
            {isUpperSecondary && (branchCode === "theoretical" || fields.length > 0) && (
              <ThemedSelect
                label={lang === "en" ? "Field" : "رشته"}
                value={majorCode}
                placeholder={lang === "en" ? "Select Field" : "انتخاب رشته"}
                emptyOptionLabel={lang === "en" ? "Select Field" : "انتخاب رشته"}
                options={fields.map((field) => ({
                  value: field.code,
                  label: field.title,
                }))}
                disabled={!fields.length}
                onChange={(nextVal) => {
                  setMajorCode(nextVal);
                  setBooks([]);
                  setBookId("");
                  setMessages([]);
                  setHasSentMessageInConversation(false);
                  setActiveChatId(null);
                  setMessageError("");
                }}
              />
            )}
            <ThemedSelect
              label={lang === "en" ? "Book" : "کتاب"}
              value={bookId}
              className="book-select"
              placeholder={
                books.length
                  ? lang === "en"
                    ? "Select Textbook"
                    : "انتخاب کتاب"
                  : lang === "en"
                  ? "No textbooks available"
                  : "کتابی در دسترس نیست"
              }
              emptyOptionLabel={
                books.length
                  ? lang === "en"
                    ? "Select Textbook"
                    : "انتخاب کتاب"
                  : undefined
              }
              options={books.map((book) => ({
                value: String(book.id),
                label: [
                  book.title,
                  book.academic_year_code,
                  book.edition_label,
                  book.print_year ? String(book.print_year) : null,
                ].filter(Boolean).join(" — "),
              }))}
              disabled={!books.length}
              onChange={(nextVal) => {
                setBookId(nextVal);
                setMessages([]);
                setHasSentMessageInConversation(false);
                setActiveChatId(null);
                setMessageError("");
              }}
            />
          </div>
          {curriculumError && (
            <div className="notice-error">
              {curriculumError} ·{" "}
              {lang === "en"
                ? "Verify backend & database are running."
                : "مطمئن شو بک‌اند و دیتابیس اجرا هستند."}
            </div>
          )}
        </section>

        <section className={`conversation ${visibleMessages.length ? "has-messages" : ""}`}>
          {!visibleMessages.length ? (
            <div className="welcome-state">
              <span className="eyebrow">
                {lang === "en" ? "YOUR STUDY SPACE" : "فضای یادگیری تو"}
              </span>
              <h1>
                {selectedBook
                  ? lang === "en"
                    ? "What would you like to learn?"
                    : "چی می‌خواهی یاد بگیری؟"
                  : lang === "en"
                    ? "Choose your class and textbook"
                    : "اول کلاس و کتابت را انتخاب کن"}
              </h1>
              <p>
                {selectedBook
                  ? lang === "en"
                    ? "Ask, attach an exercise photo, or use your voice. Answers are grounded in this textbook."
                    : "بپرس، عکس تمرین بفرست یا با صدا بگو؛ پاسخ از همین کتاب پیدا می‌شود."
                  : lang === "en"
                    ? "Select a grade and book in Today’s Class to start asking questions."
                    : "از بخش کلاس امروز پایه و کتاب را انتخاب کن تا پرسشت را بپرسی."}
              </p>
              {authReady && !currentUser && (
                <div className="auth-gate-banner">
                  <div>
                    <b>
                      {lang === "en"
                        ? "Sign in via SMS to start learning"
                        : "ورود پیامکی برای شروع یادگیری"}
                    </b>
                    <span>
                      {lang === "en"
                        ? `Enter your mobile number to receive ${formatNumber(
                            plansPayload?.starter_tokens ?? 15000,
                            lang
                          )} starter tokens.`
                        : `با شماره موبایل وارد شو و ${formatNumber(
                            plansPayload?.starter_tokens ?? 15000,
                            lang
                          )} توکن هدیهٔ شروع دریافت کن.`}
                    </span>
                  </div>
                  <button
                    type="button"
                    className="primary-button"
                    onClick={() => openLoginModal()}
                  >
                    <Phone size={15} /> {lang === "en" ? "SMS Login" : "ورود با پیامک"}
                  </button>
                </div>
              )}
              {selectedBook && (
                <div className="suggestion-grid">
                  {suggestions.map((text) => (
                    <button
                      key={text}
                      onClick={() => {
                        setDraft(text);
                        inputRef.current?.focus();
                      }}
                    >
                      <span>{text}</span>
                      <ArrowUp size={15} />
                    </button>
                  ))}
                </div>
              )}
            </div>
          ) : (
            <div className="message-list">
              {visibleMessages.map((message) => (
                <article key={message.id} className={`message-row ${message.role}`}>
                  {message.role === "assistant" ? (
                    <div className="assistant-avatar">
                      <Sparkles size={15} />
                    </div>
                  ) : (
                    <AccountAvatar size={29} className="user-avatar-wrap" />
                  )}
                  <div className="message-body">
                    {message.attachment && (
                      <div className="attachment-chip">
                        {message.attachment.endsWith(".webm") ? (
                          <AudioLines size={15} />
                        ) : (
                          <FileImage size={15} />
                        )}
                        {message.attachment}
                      </div>
                    )}
                    {message.routedMode && (
                      <div className="routed-chip">
                        <Wand2 size={12} />{" "}
                        {lang === "en" ? "Auto mode:" : "حالت خودکار:"}{" "}
                        {message.routedMode === "problem_solver"
                          ? lang === "en"
                            ? "Problem Solver"
                            : "حل تمرین"
                          : message.routedMode === "question_designer"
                          ? lang === "en"
                            ? "Question Designer"
                            : "طراحی سؤال"
                          : lang === "en"
                          ? "Personal Tutor"
                          : "معلم خصوصی"}
                        {message.routerSource === "heuristic" && (
                          <span className="routed-fallback">{lang === "en" ? " (rule-based)" : " (قاعده‌ای)"}</span>
                        )}
                      </div>
                    )}
                    <div className={`message-bubble ${message.role}`}>
                      {message.pending ? (
                        <p className="stream-text" aria-live="polite">
                          {message.content || (lang === "en" ? "…" : "…")}
                        </p>
                      ) : message.role === "assistant" ? (
                        message.blocks && message.blocks.length > 0 ? (
                          <LearningBlockRenderer
                            blocks={message.blocks.filter(
                              (block) =>
                                !(block && typeof block === "object" && (block as { type?: unknown }).type === "citation_ref")
                            )}
                            fallbackMarkdown={message.content}
                          />
                        ) : (
                          <MathContent content={message.content} />
                        )
                      ) : (
                        <p>{message.content}</p>
                      )}
                    </div>
                    {message.role === "assistant" && message.noAnswer && !message.pending && (
                      <p className="lb-caption" style={{ marginTop: 6 }}>
                        {lang === "en"
                          ? "The selected textbook does not support this answer, so no guess is offered."
                          : "در متن کتاب انتخاب‌شده برای این پرسش پشتوانه‌ای پیدا نشد؛ بنابراین پاسخ حدسی ارائه نمی‌شود."}
                      </p>
                    )}
                    {(() => {
                      if (message.pending) return null;
                      const isLastAnswer =
                        message.role === "assistant" && message.id === lastAssistantId;
                      const sourceCount = dedupeSources(message.sources ?? []).length;
                      const target = feedbackTarget === message.id;
                      return (
                        <>
                          {message.role === "assistant" && (
                            <MessageActions
                              lang={lang}
                              onCopy={() => copyAnswer(message)}
                              copyFailed={copyErrorId === message.id}
                              onSpeak={() => void readAnswerAloud(message)}
                              speaking={speak.speakingId === message.id}
                              ttsBusy={speak.loadingId === message.id}
                              sourcesCount={sourceCount}
                              onShowSources={
                                sourceCount > 0
                                  ? (): void =>
                                      setOpenSourcesId((current) =>
                                        current === message.id ? null : message.id
                                      )
                                  : undefined
                              }
                              feedback={
                                currentUser
                                  ? {
                                      verdict: feedbackVotes[message.auditId ?? ""]?.verdict ?? null,
                                      submitting: feedbackBusy && target,
                                    }
                                  : undefined
                              }
                              onFeedback={
                                currentUser
                                  ? (verdict) => {
                                      if (verdict === "up") {
                                        void submitFeedback(message, "up");
                                        return;
                                      }
                                      // Thumbs-down asks why before anything is filed;
                                      // the sheet submits with the chosen reason.
                                      setOpenSourcesId(null);
                                      setFeedbackTarget(message.id);
                                    }
                                  : undefined
                              }
                              canRetry={isLastAnswer && !busy}
                              onRetry={
                                isLastAnswer && !busy && !message.attachment
                                  ? () => void regenerateLastAnswer()
                                  : undefined
                              }
                              retryDisabledReason={
                                message.attachment
                                  ? lang === "en"
                                    ? "Image or voice answers cannot be regenerated as text."
                                    : "پاسخ تصویری یا صوتی را نمی‌شود به‌صورت متنی دوباره ساخت."
                                  : undefined
                              }
                            />
                          )}
                          {message.role === "user" && (
                            <div className="message-actions message-actions-user" role="group" aria-label={lang === "en" ? "Message actions" : "کنش‌های پیام"}>
                              <button
                                type="button"
                                className="message-action"
                                onClick={() => void copyAnswer(message)}
                                title={lang === "en" ? "Copy message" : "کپی پیام"}
                                aria-label={lang === "en" ? "Copy message" : "کپی پیام"}
                              >
                                <Copy size={15} />
                                <span>{lang === "en" ? "Copy" : "کپی"}</span>
                              </button>
                              <button
                                type="button"
                                className="message-action"
                                onClick={() => startEditingMessage(message)}
                                title={lang === "en" ? "Edit message" : "ویرایش پیام"}
                                aria-label={lang === "en" ? "Edit message" : "ویرایش پیام"}
                              >
                                <Pencil size={15} />
                                <span>{lang === "en" ? "Edit" : "ویرایش"}</span>
                              </button>
                            </div>
                          )}
                        </>
                      );
                    })()}
                    {/* Conversion actions and citations share one closing row;
                        the expanded citation list takes a full line of its own. */}
                    <div className="answer-footer">
                    {message.role === "assistant" &&
                      !!message.sources?.length &&
                      (capabilityMenuEnabled("flashcards") ||
                        capabilityMenuEnabled("learning_notebook")) && (
                        <div className="fc-convert-row">
                          {capabilityMenuEnabled("flashcards") && (
                          <button
                            type="button"
                            className="fc-convert-btn"
                            disabled={!activeChatId || flashcardBusyId !== null}
                            onClick={() => void convertMessageToFlashcards(message)}
                            title={
                              activeChatId
                                ? undefined
                                : "برای تبدیل به فلش‌کارت، «ذخیرهٔ تاریخچهٔ گفت‌وگو» را در تنظیمات حریم خصوصی روشن کنید."
                            }
                          >
                            <Layers size={13} />{" "}
                            {flashcardBusyId === message.id
                              ? lang === "en"
                                ? "Creating…"
                                : "در حال ساخت…"
                              : lang === "en"
                              ? "Convert to flashcards"
                              : "تبدیل به فلش‌کارت"}
                          </button>
                          )}
                          {capabilityMenuEnabled("learning_notebook") && (
                          <button
                            type="button"
                            className="fc-convert-btn"
                            disabled={selectedBook === null || notebookBusyId !== null}
                            onClick={() => void convertMessageToNotebook(message)}
                            title={
                              selectedBook
                                ? undefined
                                : lang === "en"
                                  ? "Pick the book of this conversation first."
                                  : "ابتدا کتاب همین گفت‌وگو را انتخاب کن."
                            }
                          >
                            <NotebookPen size={13} />{" "}
                            {notebookBusyId === message.id
                              ? lang === "en"
                                ? "Saving…"
                                : "در حال ذخیره…"
                              : lang === "en"
                                ? "Add to notebook"
                                : "افزودن به دفترچه"}
                          </button>
                          )}
                          {!activeChatId && (
                            <span className="fc-convert-hint">
                              برای این کار «ذخیرهٔ تاریخچهٔ گفت‌وگو» را در تنظیمات حریم خصوصی روشن کنید.
                            </span>
                          )}
                        </div>
                      )}
                    {(() => {
                      // Compact citations: page-first chips, three at a time, the
                      // full citation stays in the tooltip and in «همهٔ منابع».
                      const summary = summarizeSources(message.sources, lang);
                      if (!summary.chips.length) return null;
                      const sourcesOpen = openSourcesId === message.id;
                      return (
                        <div className="source-block">
                          <div className="source-list">
                            <span className="source-list-label">
                              <BookOpen size={13} />{" "}
                              {lang === "en" ? "Sources" : "منابع"}
                            </span>
                            {summary.chips.map((chip, index) => {
                              const key = `${message.id}-${index}`;
                              return chip.href ? (
                                <a
                                  className="source-pill source-chip"
                                  dir="auto"
                                  key={key}
                                  href={chip.href}
                                  title={chip.detail}
                                  aria-label={chip.detail}
                                >
                                  {chip.label}
                                </a>
                              ) : (
                                <div
                                  className="source-pill source-chip"
                                  key={key}
                                  dir="auto"
                                  title={chip.detail}
                                  aria-label={chip.detail}
                                >
                                  {chip.label}
                                </div>
                              );
                            })}
                            {summary.hidden.length > 0 && (
                              <button
                                type="button"
                                className="source-more"
                                aria-expanded={sourcesOpen}
                                onClick={() =>
                                  setOpenSourcesId((current) =>
                                    current === message.id ? null : message.id
                                  )
                                }
                              >
                                {sourcesOpen
                                  ? lang === "en"
                                    ? "Fewer"
                                    : "کمتر"
                                  : lang === "en"
                                    ? `+${summary.hidden.length} more`
                                    : `${formatNumber(message.sources?.length ?? 0, lang)} منبع`}
                              </button>
                            )}
                          </div>
                          {sourcesOpen && (
                            <ul className="source-detail-list">
                              {dedupeSources(message.sources).map((source, index) => {
                                const detail = sourceDetail(source, lang);
                                const href =
                                  source.book_id && source.pdf_page_index
                                    ? `/study/${source.book_id}?page=${source.pdf_page_index}`
                                    : source.book_id
                                      ? `/study/${source.book_id}`
                                      : null;
                                return (
                                  <li key={`${message.id}-detail-${index}`} dir="auto">
                                    {href ? <a href={href}>{detail}</a> : detail}
                                  </li>
                                );
                              })}
                            </ul>
                          )}
                        </div>
                      );
                    })()}
                    </div>

                  </div>
                </article>
              ))}
              {busy && !streamingId && (
                <div className="typing-row">
                  <div className="assistant-avatar">
                    <Sparkles size={15} />
                  </div>
                  <div className="typing-bubble">
                    <span />
                    <span />
                    <span />
                    {lang === "en"
                      ? "Tutor is checking your textbook"
                      : "معلم در حال بررسی کتاب است"}
                  </div>
                </div>
              )}
              <div id="message-end" />
            </div>
          )}
        </section>

        {flashcardNotice && (
          <div className="fc-chat-notice" role="status">
            <span>{flashcardNotice.text}</span>
            {flashcardNotice.deckId !== null && (
              <Link href={`/flashcards`} onClick={() => setFlashcardNotice(null)}>
                مشاهدهٔ فلش‌کارت‌ها
              </Link>
            )}
          </div>
        )}
        {notebookNotice && (
          <div className="fc-chat-notice" role="status">
            <span>{notebookNotice.text}</span>
            {notebookNotice.notebookId !== null && (
              <Link href={`/notebook`} onClick={() => setNotebookNotice(null)}>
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
              rows={2}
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
      </main>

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
                className="primary-button"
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
                  className="outline-button"
                  disabled={sidebarMenuBusy}
                  onClick={() => setRenamingChat(null)}
                >
                  {lang === "en" ? "Cancel" : "انصراف"}
                </button>
                <button
                  type="submit"
                  className="primary-button"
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
              className="primary-button modal-submit"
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
                className="outline-button modal-submit"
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
    </div>
  );
}
