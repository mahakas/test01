"use client";

import { useCallback, useState } from "react";
import { errorMessage } from "@/components/student/studentHelpers";
import { buildNotebookBlockFromMessage } from "@/lib/handoffs";
import { formatNumber } from "@/lib/i18n";
import type { BookOption, ChatMessage } from "@/lib/types";

export function useStudentHandoffs({
  activeChatId,
  authFetch,
  lang,
  selectedBook,
}: {
  activeChatId: string | null;
  authFetch: (input: string, init?: RequestInit) => Promise<Response>;
  lang: "fa" | "en";
  selectedBook: BookOption | undefined;
}) {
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


  return {
    flashcardBusyId,
    flashcardNotice,
    setFlashcardNotice,
    convertMessageToFlashcards,
    notebookBusyId,
    notebookNotice,
    setNotebookNotice,
    convertMessageToNotebook,
  };
}
