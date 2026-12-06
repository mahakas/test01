"use client";

import type React from "react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { toast } from "@/lib/toast";
import { buildUserAuthHeaders } from "@/components/AppProvider";
import type { SearchItem } from "@/components/GlobalSearch";
import { fetchMyCapabilities } from "@/lib/capabilities";
import { errorMessage } from "@/components/student/studentHelpers";
import type {
  BookOption,
  BranchOption,
  ChatMessage,
  ChatSessionDetail,
  ChatSessionSummary,
  Exam,
  ExamSummary,
  FieldOption,
  GradeOption,
  PublicPlansPayload,
  StudentUser,
  TutorMode,
  UserPreferences,
} from "@/lib/types";

export function useStudentWorkspaceData({
  currentUser,
  userTokenState,
  authReady,
  preferences,
  lang,
  getActiveToken,
  setCurrentUser,
  refreshAccount,
  authFetch,
  openLoginModal,
  messages,
  setMessages,
  setHasSentMessageInConversation,
  activeChatId,
  setActiveChatId,
  setTutoringMode,
  setDraft,
  busy,
  setBusy,
  setMessageError,
  setSidebarOpen,
  clearAttachments,
  resetChat,
  inputRef,
}: {
  currentUser: StudentUser | null;
  userTokenState: string | null;
  authReady: boolean;
  preferences: UserPreferences;
  lang: "fa" | "en";
  getActiveToken: () => string | null;
  setCurrentUser: React.Dispatch<React.SetStateAction<StudentUser | null>>;
  refreshAccount: () => Promise<StudentUser | null>;
  authFetch: (input: string, init?: RequestInit) => Promise<Response>;
  openLoginModal: (notice?: string) => void;
  messages: ChatMessage[];
  setMessages: React.Dispatch<React.SetStateAction<ChatMessage[]>>;
  setHasSentMessageInConversation: React.Dispatch<React.SetStateAction<boolean>>;
  activeChatId: string | null;
  setActiveChatId: React.Dispatch<React.SetStateAction<string | null>>;
  setTutoringMode: React.Dispatch<React.SetStateAction<TutorMode>>;
  setDraft: React.Dispatch<React.SetStateAction<string>>;
  busy: boolean;
  setBusy: React.Dispatch<React.SetStateAction<boolean>>;
  setMessageError: React.Dispatch<React.SetStateAction<string>>;
  setSidebarOpen: React.Dispatch<React.SetStateAction<boolean>>;
  clearAttachments: () => void;
  resetChat: () => void;
  inputRef: React.RefObject<HTMLTextAreaElement | null>;
}) {
  const router = useRouter();
  const [grades, setGrades] = useState<GradeOption[]>([]);
  const [branches, setBranches] = useState<BranchOption[]>([]);
  const [fields, setFields] = useState<FieldOption[]>([]);
  const [books, setBooks] = useState<BookOption[]>([]);
  const [gradeNumber, setGradeNumber] = useState<number | null>(null);
  const [branchCode, setBranchCode] = useState("");
  const [majorCode, setMajorCode] = useState("");
  const [bookId, setBookId] = useState("");
  const [curriculumError, setCurriculumError] = useState("");
  const [demoMode, setDemoMode] = useState(false);
  const [plansPayload, setPlansPayload] = useState<PublicPlansPayload | null>(null);
  const [chatHistory, setChatHistory] = useState<ChatSessionSummary[]>([]);
  const [renamingChat, setRenamingChat] = useState<{ id: string; title: string; draft: string } | null>(null);
  const [sidebarMenuBusy, setSidebarMenuBusy] = useState(false);
  const [examHistory, setExamHistory] = useState<ExamSummary[]>([]);
  const [historyLoading, setHistoryLoading] = useState(false);
  const [enabledCapabilities, setEnabledCapabilities] = useState<Set<string> | null>(null);
  const [examSetupOpen, setExamSetupOpen] = useState(false);
  const [examHistoryOpen, setExamHistoryOpen] = useState(false);
  const [examType, setExamType] = useState<"konkoor" | "final">("konkoor");
  const [questionCount, setQuestionCount] = useState(5);
  const [timeLimit, setTimeLimit] = useState(15);
  const [activeExam, setActiveExam] = useState<Exam | null>(null);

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

  const selectedBook = books.find((book) => String(book.id) === bookId);
  const currentGrade = grades.find((grade) => grade.number === gradeNumber);
  const isUpperSecondary = gradeNumber !== null && gradeNumber >= 10;
  const hasMajor = Boolean(majorCode);
  const branchRequiresField = isUpperSecondary && (branchCode === "theoretical" || fields.length > 0);
  const canAsk = Boolean(bookId && !busy);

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
      router.replace(`/app/account/upgrade${window.location.search}`);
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
    [
      authFetch,
      clearAttachments,
      getActiveToken,
      lang,
      openLoginModal,
      selectGradeNumber,
      setActiveChatId,
      setHasSentMessageInConversation,
      setMessageError,
      setMessages,
      setSidebarOpen,
      setTutoringMode,
    ]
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
  }, [currentUser, getActiveToken, lang, loadExamHistory, openLoginModal, setSidebarOpen]);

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
    [authFetch, getActiveToken, lang, openLoginModal, setBusy, setMessageError]
  );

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
        router.replace("/app");
      }, 0);
      return () => window.clearTimeout(timer);
    }
    if (jumpChatId && currentUser) {
      handledDeepLinkRef.current = true;
      const timer = window.setTimeout(() => {
        setActiveExam(null);
        void openChatSession(jumpChatId);
        router.replace("/app");
      }, 0);
      return () => window.clearTimeout(timer);
    }
    if (jumpExamId && currentUser) {
      handledDeepLinkRef.current = true;
      const timer = window.setTimeout(() => {
        void openSavedExam(jumpExamId);
        router.replace("/app");
      }, 0);
      return () => window.clearTimeout(timer);
    }
    if (jumpAction === "new-exam") {
      handledDeepLinkRef.current = true;
      const timer = window.setTimeout(() => {
        setActiveExam(null);
        setExamSetupOpen(true);
        router.replace("/app");
      }, 0);
      return () => window.clearTimeout(timer);
    }
    if (jumpAction === "exams" && currentUser) {
      handledDeepLinkRef.current = true;
      const timer = window.setTimeout(() => {
        setActiveExam(null);
        void openExamHistory();
        router.replace("/app");
      }, 0);
      return () => window.clearTimeout(timer);
    }
    if (jumpAction === "new-chat") {
      handledDeepLinkRef.current = true;
      const timer = window.setTimeout(() => {
        setActiveExam(null);
        resetChat();
        router.replace("/app");
      }, 0);
      return () => window.clearTimeout(timer);
    }
  }, [currentUser, lang, openChatSession, openExamHistory, openSavedExam, resetChat, router, selectGradeNumber, setDraft]);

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
        onSelect: () => router.push("/app/account/settings/storage"),
      },
      {
        id: "st-cmd-appearance",
        category: "commands",
        title: lang === "en" ? "Appearance & Theme Settings" : "تنظیمات ظاهر، تم و فونت",
        subtitle: lang === "en" ? "Light/Dark mode, colors, contrast" : "حالت روشن/تاریک، رنگ‌ها و کنتراست",
        badge: lang === "en" ? "Settings" : "تنظیمات",
        icon: "appearance",
        onSelect: () => router.push("/app/account/settings/appearance"),
      },
      {
        id: "st-cmd-upgrade",
        category: "commands",
        title: lang === "en" ? "Plans & Token Balance" : "ارتقای پلن و موجودی توکن",
        subtitle: lang === "en" ? "Compare plans & usage history" : "مقایسه پلن‌ها و گزارش مصرف",
        badge: lang === "en" ? "Billing" : "اشتراک",
        icon: "plan",
        onSelect: () => router.push("/app/account/upgrade"),
      },
      {
        id: "st-cmd-profile",
        category: "commands",
        title: lang === "en" ? "User Profile & Phone" : "پروفایل کاربری و تغییر شماره",
        subtitle: lang === "en" ? "Name, email, avatar & phone OTP" : "نام، ایمیل، تصویر پروفایل",
        badge: lang === "en" ? "Account" : "حساب",
        icon: "nav",
        onSelect: () => router.push("/app/account/profile"),
      },
      {
        id: "st-cmd-help",
        category: "commands",
        title: lang === "en" ? "Help & Keyboard Shortcuts" : "راهنما و کلیدهای میانبر",
        subtitle: lang === "en" ? "Documentation and FAQ" : "پرسش‌های متداول و مستندات",
        badge: lang === "en" ? "Help" : "راهنما",
        icon: "help",
        onSelect: () => router.push("/app/account/help"),
      },
    ],
    [lang, openExamHistory, resetChat, router]
  );

  const examAuthHeaders = useMemo(() => buildUserAuthHeaders(userTokenState), [userTokenState]);

  return {
    grades,
    branches,
    fields,
    setFields,
    books,
    setBooks,
    gradeNumber,
    setGradeNumber,
    selectGradeNumber,
    branchCode,
    setBranchCode,
    majorCode,
    setMajorCode,
    bookId,
    setBookId,
    curriculumError,
    demoMode,
    plansPayload,
    chatHistory,
    renamingChat,
    setRenamingChat,
    sidebarMenuBusy,
    examHistory,
    historyLoading,
    enabledCapabilities,
    examSetupOpen,
    setExamSetupOpen,
    examHistoryOpen,
    setExamHistoryOpen,
    examType,
    setExamType,
    questionCount,
    setQuestionCount,
    timeLimit,
    setTimeLimit,
    activeExam,
    setActiveExam,
    hydrateAcademicProfile,
    selectedBook,
    currentGrade,
    isUpperSecondary,
    hasMajor,
    branchRequiresField,
    canAsk,
    currentUserId,
    visibleMessages,
    lastAssistantId,
    visibleChatHistory,
    visibleExamHistory,
    visibleActiveExam,
    suggestions,
    capabilityMenuEnabled,
    studentQuickCommands,
    examAuthHeaders,
    loadChatHistory,
    loadExamHistory,
    openChatSession,
    deleteChatSession,
    toggleChatPin,
    renameChat,
    openExamHistory,
    openSavedExam,
    createExam,
  };
}
