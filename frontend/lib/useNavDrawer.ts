"use client";

import { useEffect, useRef, type RefObject } from "react";

type NavDrawerOptions = {
  open: boolean;
  onClose: () => void;
  /** Element to focus once the drawer is mounted (usually its close button). */
  focusRef?: RefObject<HTMLElement | null>;
  /** Root element whose focusable descendants are kept inside the open drawer. */
  containerRef?: RefObject<HTMLElement | null>;
  /**
   * Body scroll is locked only while this media query matches, so a drawer that is
   * static (always visible) on desktop never freezes the page scroll.
   */
  scrollLockQuery?: string;
};

/**
 * Shared behaviour for off-canvas navigation drawers (student sidebar, admin sidenav):
 * Escape closes, Tab is trapped inside the open drawer, focus returns to its trigger
 * on close, and body scroll is locked only on viewport widths where the drawer overlays.
 */
export function useNavDrawer({
  open,
  onClose,
  focusRef,
  containerRef,
  scrollLockQuery = "(max-width: 767px)",
}: NavDrawerOptions) {
  const restoreFocusRef = useRef<HTMLElement | null>(null);
  const onCloseRef = useRef(onClose);

  useEffect(() => {
    onCloseRef.current = onClose;
  }, [onClose]);

  useEffect(() => {
    if (!open) return;
    restoreFocusRef.current =
      document.activeElement instanceof HTMLElement ? document.activeElement : null;

    document.body.classList.add("nav-drawer-open");
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        onCloseRef.current();
        return;
      }

      if (event.key !== "Tab") return;
      const container = containerRef?.current;
      if (!container) return;

      const focusable = Array.from(
        container.querySelectorAll<HTMLElement>(
          'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])',
        ),
      ).filter((element) =>
        !element.hidden &&
        !element.closest('[hidden], [aria-hidden="true"]') &&
        element.getAttribute("tabindex") !== "-1",
      );

      if (focusable.length === 0) {
        event.preventDefault();
        container.focus();
        return;
      }

      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      const active = document.activeElement;
      if (!container.contains(active)) {
        event.preventDefault();
        (event.shiftKey ? last : first).focus();
      } else if (event.shiftKey && (active === first || active === container)) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && active === last) {
        event.preventDefault();
        first.focus();
      }
    };
    document.addEventListener("keydown", onKeyDown);

    const lockQuery = window.matchMedia(scrollLockQuery);
    if (!lockQuery.matches) document.body.classList.remove("nav-drawer-open");

    const focusTarget = focusRef?.current ?? null;
    focusTarget?.focus();

    return () => {
      document.removeEventListener("keydown", onKeyDown);
      document.body.classList.remove("nav-drawer-open");
      const restore = restoreFocusRef.current;
      if (restore && restore.isConnected) restore.focus();
    };
  }, [open, focusRef, containerRef, scrollLockQuery]);
}
