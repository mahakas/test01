"use client";

import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { MoreHorizontal, Pencil, Pin, PinOff, Trash2 } from "lucide-react";

type RecentChatMenuProps = {
  chatId: string;
  title: string;
  pinned: boolean;
  lang: "fa" | "en";
  onTogglePin: () => void;
  onRename: () => void;
  onDelete: () => void;
};

type MenuPosition = { top: number; left: number; flipped: boolean };

/**
 * Per-chat actions for the sidebar's recent list — pin, rename, delete.
 *
 * The menu renders in a portal with fixed positioning: the recent list scrolls
 * (`overflow-y` on `.recent-list`), so an absolutely-positioned popover would be
 * clipped by its own container. Placement flips above the row when there is no
 * room below, which is the usual case for the last rows.
 */
export default function RecentChatMenu({
  chatId,
  title,
  pinned,
  lang,
  onTogglePin,
  onRename,
  onDelete,
}: RecentChatMenuProps) {
  const en = lang === "en";
  const [open, setOpen] = useState(false);
  const [position, setPosition] = useState<MenuPosition | null>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const menuRef = useRef<HTMLDivElement>(null);

  const MENU_WIDTH = 208;
  const MENU_HEIGHT = 148;

  const place = useCallback(() => {
    const rect = triggerRef.current?.getBoundingClientRect();
    if (!rect) return;
    const wantsAbove = rect.bottom + MENU_HEIGHT + 8 > window.innerHeight;
    const top = wantsAbove ? rect.top - MENU_HEIGHT - 6 : rect.bottom + 6;
    // Align the menu's start edge to the trigger's start edge (RTL friendly:
    // the trigger sits at the inline-end of the row, so the menu opens inwards).
    const rtl = getComputedStyle(document.documentElement).direction === "rtl";
    const left = rtl ? rect.right - MENU_WIDTH : rect.left;
    setPosition({
      top: Math.max(8, Math.min(top, window.innerHeight - MENU_HEIGHT - 8)),
      left: Math.max(8, Math.min(left, window.innerWidth - MENU_WIDTH - 8)),
      flipped: wantsAbove,
    });
  }, []);

  useLayoutEffect(() => {
    if (open) place();
  }, [open, place]);

  useEffect(() => {
    if (!open) return;
    const onPointerDown = (event: MouseEvent) => {
      const target = event.target as Node;
      if (menuRef.current?.contains(target) || triggerRef.current?.contains(target)) return;
      setOpen(false);
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.stopPropagation();
        setOpen(false);
        triggerRef.current?.focus();
      }
    };
    // Any scroll/resize invalidates the measured position: close rather than drift.
    const onMove = () => setOpen(false);
    document.addEventListener("mousedown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    window.addEventListener("resize", onMove);
    window.addEventListener("scroll", onMove, true);
    return () => {
      document.removeEventListener("mousedown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
      window.removeEventListener("resize", onMove);
      window.removeEventListener("scroll", onMove, true);
    };
  }, [open]);

  const act = (action: () => void) => {
    setOpen(false);
    action();
  };

  return (
    <>
      <button
        ref={triggerRef}
        type="button"
        className={`recent-menu-trigger${open ? " open" : ""}`}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label={
          en ? `Actions for ${title}` : `گزینه‌های بیشتر برای ${title}`
        }
        onPointerDown={(event) => {
          // The row itself is clickable (opens the chat); never let the trigger
          // bubble into it.
          event.stopPropagation();
        }}
        onClick={(event) => {
          event.stopPropagation();
          setOpen((prev) => !prev);
        }}
      >
        <MoreHorizontal size={15} />
      </button>

      {open &&
        position &&
        typeof document !== "undefined" &&
        createPortal(
          <div
            ref={menuRef}
            className={`chat-row-menu${position.flipped ? " flipped" : ""}`}
            role="menu"
            aria-label={en ? "Chat actions" : "گزینه‌های گفت‌وگو"}
            style={{ top: position.top, left: position.left }}
            dir={en ? "ltr" : "rtl"}
            data-chat-id={chatId}
          >
            <button
              type="button"
              role="menuitem"
              className="chat-menu-item"
              onClick={() => act(onTogglePin)}
              data-key="p"
            >
              <span className="chat-menu-icon">
                {pinned ? <PinOff size={15} /> : <Pin size={15} />}
              </span>
              <span>{pinned ? (en ? "Unpin" : "برداشتن سنجاق") : en ? "Pin" : "سنجاق کردن"}</span>
              <kbd className="chat-menu-kbd">P</kbd>
            </button>

            <button
              type="button"
              role="menuitem"
              className="chat-menu-item"
              onClick={() => act(onRename)}
              data-key="r"
            >
              <span className="chat-menu-icon">
                <Pencil size={15} />
              </span>
              <span>{en ? "Rename" : "تغییر نام"}</span>
              <kbd className="chat-menu-kbd">R</kbd>
            </button>

            <div className="chat-menu-divider" role="separator" />

            <button
              type="button"
              role="menuitem"
              className="chat-menu-item danger"
              onClick={() => act(onDelete)}
              data-key="delete"
            >
              <span className="chat-menu-icon">
                <Trash2 size={15} />
              </span>
              <span>{en ? "Delete" : "پاک کردن"}</span>
            </button>
          </div>,
          document.body,
        )}
    </>
  );
}
