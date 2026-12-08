"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { useAppContext } from "@/components/AppProvider";
import ExamRunner from "@/components/ExamRunner";
import StudentComposer from "@/components/student/StudentComposer";
import StudentCurriculumStrip from "@/components/student/StudentCurriculumStrip";
import StudentMessageList from "@/components/student/StudentMessageList";
import StudentModals from "@/components/student/StudentModals";
import StudentSidebar from "@/components/student/StudentSidebar";
import StudentTopbar from "@/components/student/StudentTopbar";
import StudentWelcomeState from "@/components/student/StudentWelcomeState";
import { useStudentChatTurns } from "@/components/student/useStudentChatTurns";
import { useStudentFeedbackAudio } from "@/components/student/useStudentFeedbackAudio";
import { useStudentHandoffs } from "@/components/student/useStudentHandoffs";
import { useStudentVoiceRecorder } from "@/components/student/useStudentVoiceRecorder";
import { useStudentWorkspaceData } from "@/components/student/useStudentWorkspaceData";
import { shouldHideSuggestions } from "@/lib/chatLayout";
import { useNavDrawer } from "@/lib/useNavDrawer";
import type { ChatMessage, TutorMode } from "@/lib/types";

export default function StudentApp() {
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
  const tz = preferences.general.timezone || "Asia/Tehran";
  const [isThemeDark, setIsThemeDark] = useState(false);

  useEffect(() => {
    const root = document.documentElement;
    const sync = () => setIsThemeDark(root.getAttribute("data-theme") === "dark");
    sync();
    const observer = new MutationObserver(sync);
    observer.observe(root, { attributes: true, attributeFilter: ["data-theme"] });
    return () => observer.disconnect();
  }, []);

  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [activeChatId, setActiveChatId] = useState<string | null>(null);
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
  const [recordedSeconds, setRecordedSeconds] = useState<number | null>(null);
  const [openSourcesId, setOpenSourcesId] = useState<string | null>(null);
  const [editingMessageId, setEditingMessageId] = useState<string | null>(null);
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [autoMode, setAutoMode] = useState(false);
  const [streamingId, setStreamingId] = useState<string | null>(null);

  const sidebarCloseRef = useRef<HTMLButtonElement | null>(null);
  const sidebarRef = useRef<HTMLElement | null>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const imageInputRef = useRef<HTMLInputElement>(null);
  const appliedDefaultModeRef = useRef(false);

  const closeSidebar = useCallback(() => setSidebarOpen(false), []);
  useNavDrawer({ open: sidebarOpen, onClose: closeSidebar, focusRef: sidebarCloseRef, containerRef: sidebarRef });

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

  useEffect(() => {
    if (!appliedDefaultModeRef.current && preferences.general.default_tutor_mode && messages.length === 0) {
      setTutoringMode(preferences.general.default_tutor_mode);
      appliedDefaultModeRef.current = true;
    }
  }, [messages.length, preferences.general.default_tutor_mode]);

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

  const workspace = useStudentWorkspaceData({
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
  });

  const {
    gradeNumber,
    branchCode,
    majorCode,
    isUpperSecondary,
    hasMajor,
    bookId,
    selectedBook,
    visibleMessages,
    lastAssistantId,
    visibleActiveExam,
    setActiveExam,
    loadChatHistory,
    loadExamHistory,
    setExamSetupOpen,
    capabilityMenuEnabled,
  } = workspace;

  const {
    flashcardBusyId,
    flashcardNotice,
    setFlashcardNotice,
    convertMessageToFlashcards,
    notebookBusyId,
    notebookNotice,
    setNotebookNotice,
    convertMessageToNotebook,
  } = useStudentHandoffs({ activeChatId, authFetch, lang, selectedBook });

  const {
    speak,
    feedbackVotes,
    feedbackTarget,
    setFeedbackTarget,
    feedbackBusy,
    copyErrorId,
    copyAnswer,
    readAnswerAloud,
    submitFeedback,
  } = useStudentFeedbackAudio({
    currentUser,
    activeChatId,
    bookId,
    selectedBook,
    tutoringMode,
    lang,
    authFetch,
    openLoginModal,
    setMessageError,
  });

  const {
    recording,
    recordingSeconds,
    recordingStream,
    startRecording,
    stopRecording,
    discardRecording,
  } = useStudentVoiceRecorder({
    lang,
    currentUser,
    getActiveToken,
    openLoginModal,
    inputRef,
    setImageFile,
    setAudioFile,
    setRecordedSeconds,
    setMessageError,
  });

  const {
    stopCurrentTurn,
    startEditingMessage,
    cancelEditing,
    regenerateLastAnswer,
    sendMessage,
    sendQuickFollowUp,
  } = useStudentChatTurns({
    lang,
    preferences,
    currentUser,
    getActiveToken,
    setCurrentUser,
    refreshAccount,
    authFetch,
    openLoginModal,
    loadChatHistory,
    gradeNumber,
    branchCode,
    majorCode,
    isUpperSecondary,
    hasMajor,
    bookId,
    tutoringMode,
    autoMode,
    activeChatId,
    setActiveChatId,
    messages,
    setMessages,
    setHasSentMessageInConversation,
    draft,
    setDraft,
    busy,
    setBusy,
    setMessageError,
    imageFile,
    audioFile,
    clearAttachments,
    editingMessageId,
    setEditingMessageId,
    setOpenSourcesId,
    streamingId,
    setStreamingId,
    inputRef,
  });

  if (visibleActiveExam) {
    return (
      <ExamRunner
        exam={visibleActiveExam}
        authHeaders={workspace.examAuthHeaders}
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
      <StudentSidebar
        lang={lang}
        tz={tz}
        sidebarOpen={sidebarOpen}
        setSidebarOpen={setSidebarOpen}
        sidebarCloseRef={sidebarCloseRef}
        sidebarRef={sidebarRef}
        closeSidebar={closeSidebar}
        resetChat={resetChat}
        capabilityMenuEnabled={capabilityMenuEnabled}
        bookId={bookId}
        setExamSetupOpen={setExamSetupOpen}
        openExamHistory={workspace.openExamHistory}
        visibleExamHistory={workspace.visibleExamHistory}
        currentUser={currentUser}
        historyLoading={workspace.historyLoading}
        visibleChatHistory={workspace.visibleChatHistory}
        activeChatId={activeChatId}
        openChatSession={workspace.openChatSession}
        sidebarMenuBusy={workspace.sidebarMenuBusy}
        toggleChatPin={workspace.toggleChatPin}
        setRenamingChat={workspace.setRenamingChat}
        deleteChatSession={workspace.deleteChatSession}
        openLoginModal={openLoginModal}
      />

      <main
        className={`main-panel${
          hideSuggestions || hasSentMessageInConversation ? " draft-overflow-active" : ""
        }`}
      >
        <StudentTopbar
          lang={lang}
          authReady={authReady}
          isThemeDark={isThemeDark}
          setSidebarOpen={setSidebarOpen}
          selectedBook={selectedBook}
          currentGrade={workspace.currentGrade}
          hasMajor={hasMajor}
          majorCode={majorCode}
          fields={workspace.fields}
          demoMode={workspace.demoMode}
          currentUser={currentUser}
          currentUserId={workspace.currentUserId}
          userTokenState={userTokenState}
          studentQuickCommands={workspace.studentQuickCommands}
          setGradeNumber={workspace.setGradeNumber}
          selectGradeNumber={workspace.selectGradeNumber}
          setBranchCode={workspace.setBranchCode}
          setMajorCode={workspace.setMajorCode}
          setBookId={workspace.setBookId}
          setActiveExam={setActiveExam}
          setExamHistoryOpen={workspace.setExamHistoryOpen}
          setExamSetupOpen={setExamSetupOpen}
          setMessages={setMessages}
          setHasSentMessageInConversation={setHasSentMessageInConversation}
          setActiveChatId={setActiveChatId}
          setMessageError={setMessageError}
          setDraft={setDraft}
          inputRef={inputRef}
          openChatSession={workspace.openChatSession}
          openSavedExam={workspace.openSavedExam}
          updatePreferences={updatePreferences}
          openLoginModal={openLoginModal}
          authFetch={authFetch}
          hydrateAcademicProfile={workspace.hydrateAcademicProfile}
          refreshAccount={refreshAccount}
          messages={messages}
          capabilityMenuEnabled={capabilityMenuEnabled}
          visibleChatHistory={workspace.visibleChatHistory}
          visibleExamHistory={workspace.visibleExamHistory}
        />

        <StudentCurriculumStrip
          lang={lang}
          grades={workspace.grades}
          branches={workspace.branches}
          fields={workspace.fields}
          setFields={workspace.setFields}
          books={workspace.books}
          setBooks={workspace.setBooks}
          gradeNumber={gradeNumber}
          selectGradeNumber={workspace.selectGradeNumber}
          branchCode={branchCode}
          setBranchCode={workspace.setBranchCode}
          majorCode={majorCode}
          setMajorCode={workspace.setMajorCode}
          bookId={bookId}
          setBookId={workspace.setBookId}
          setMessages={setMessages}
          setHasSentMessageInConversation={setHasSentMessageInConversation}
          setActiveChatId={setActiveChatId}
          setMessageError={setMessageError}
          selectedBook={selectedBook}
          isUpperSecondary={workspace.isUpperSecondary}
          hasMajor={workspace.hasMajor}
          branchRequiresField={workspace.branchRequiresField}
          curriculumError={workspace.curriculumError}
        />

        <section className={`conversation ${visibleMessages.length ? "has-messages" : ""}`}>
          {!visibleMessages.length ? (
            <StudentWelcomeState
              lang={lang}
              authReady={authReady}
              plansPayload={workspace.plansPayload}
              selectedBook={selectedBook}
              currentUser={currentUser}
              hideSuggestions={hideSuggestions}
              suggestions={workspace.suggestions}
              setDraft={setDraft}
              inputRef={inputRef}
              openLoginModal={openLoginModal}
            />
          ) : (
            <StudentMessageList
              lang={lang}
              visibleMessages={visibleMessages}
              lastAssistantId={lastAssistantId}
              busy={busy}
              streamingId={streamingId}
              activeChatId={activeChatId}
              bookId={bookId}
              selectedBook={selectedBook}
              currentUser={currentUser}
              openSourcesId={openSourcesId}
              setOpenSourcesId={setOpenSourcesId}
              editingMessageId={editingMessageId}
              speak={speak}
              feedbackVotes={feedbackVotes}
              feedbackTarget={feedbackTarget}
              feedbackBusy={feedbackBusy}
              copyErrorId={copyErrorId}
              flashcardBusyId={flashcardBusyId}
              notebookBusyId={notebookBusyId}
              capabilityMenuEnabled={capabilityMenuEnabled}
              copyAnswer={copyAnswer}
              readAnswerAloud={readAnswerAloud}
              submitFeedback={submitFeedback}
              setFeedbackTarget={setFeedbackTarget}
              regenerateLastAnswer={regenerateLastAnswer}
              sendQuickFollowUp={sendQuickFollowUp}
              startEditingMessage={startEditingMessage}
              convertMessageToFlashcards={convertMessageToFlashcards}
              convertMessageToNotebook={convertMessageToNotebook}
              setDraft={setDraft}
              inputRef={inputRef}
            />
          )}
        </section>

        <StudentComposer
          lang={lang}
          currentUser={currentUser}
          getActiveToken={getActiveToken}
          openLoginModal={openLoginModal}
          setExamSetupOpen={setExamSetupOpen}
          flashcardNotice={flashcardNotice}
          setFlashcardNotice={setFlashcardNotice}
          notebookNotice={notebookNotice}
          setNotebookNotice={setNotebookNotice}
          messageError={messageError}
          setMessageError={setMessageError}
          imageFile={imageFile}
          setImageFile={setImageFile}
          audioFile={audioFile}
          setAudioFile={setAudioFile}
          recordedSeconds={recordedSeconds}
          clearAttachments={clearAttachments}
          editingMessageId={editingMessageId}
          cancelEditing={cancelEditing}
          recording={recording}
          recordingSeconds={recordingSeconds}
          recordingStream={recordingStream}
          startRecording={startRecording}
          stopRecording={stopRecording}
          discardRecording={discardRecording}
          imageInputRef={imageInputRef}
          inputRef={inputRef}
          draft={draft}
          setDraft={setDraft}
          busy={busy}
          canAsk={workspace.canAsk}
          bookId={bookId}
          selectedBook={selectedBook}
          streamingId={streamingId}
          stopCurrentTurn={stopCurrentTurn}
          sendMessage={sendMessage}
          tutoringMode={tutoringMode}
          setTutoringMode={setTutoringMode}
          autoMode={autoMode}
          setAutoMode={setAutoMode}
          capabilityMenuEnabled={capabilityMenuEnabled}
        />
      </main>

      <StudentModals
        lang={lang}
        tz={tz}
        feedbackTarget={feedbackTarget}
        setFeedbackTarget={setFeedbackTarget}
        feedbackBusy={feedbackBusy}
        messages={messages}
        submitFeedback={submitFeedback}
        examHistoryOpen={workspace.examHistoryOpen}
        setExamHistoryOpen={workspace.setExamHistoryOpen}
        visibleExamHistory={workspace.visibleExamHistory}
        openSavedExam={workspace.openSavedExam}
        setExamSetupOpen={setExamSetupOpen}
        renamingChat={workspace.renamingChat}
        setRenamingChat={workspace.setRenamingChat}
        sidebarMenuBusy={workspace.sidebarMenuBusy}
        renameChat={workspace.renameChat}
        examSetupOpen={workspace.examSetupOpen}
        selectedBook={selectedBook}
        currentGrade={workspace.currentGrade}
        examType={workspace.examType}
        setExamType={workspace.setExamType}
        questionCount={workspace.questionCount}
        setQuestionCount={workspace.setQuestionCount}
        timeLimit={workspace.timeLimit}
        setTimeLimit={workspace.setTimeLimit}
        busy={busy}
        historyLoading={workspace.historyLoading}
        messageError={messageError}
        bookId={bookId}
        createExam={workspace.createExam}
        openExamHistory={workspace.openExamHistory}
        currentUser={currentUser}
        plansPayload={workspace.plansPayload}
      />
    </div>
  );
}
