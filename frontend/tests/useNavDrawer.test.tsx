import { act, fireEvent, render } from "@testing-library/react";
import { createElement, useRef } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { useNavDrawer } from "@/lib/useNavDrawer";

afterEach(() => {
  document.body.classList.remove("nav-drawer-open");
});

/** Override jsdom's matchMedia polyfill so `scrollLockQuery` matches (overlay viewport). */
function withOverlayViewport(run: () => void) {
  const original = window.matchMedia;
  window.matchMedia = ((query: string) => ({
    matches: query === "(max-width: 767px)",
    media: query,
    onchange: null,
    addListener: () => {},
    removeListener: () => {},
    addEventListener: () => {},
    removeEventListener: () => {},
    dispatchEvent: () => false,
  })) as typeof window.matchMedia;
  try {
    run();
  } finally {
    window.matchMedia = original;
  }
}

function renderDrawer(open: boolean, opts: { scrollLockQuery?: string } = {}) {
  const onClose = vi.fn();
  const Harness = () => {
    const closeBtn = useRef<HTMLButtonElement | null>(null);
    const container = useRef<HTMLDivElement | null>(null);
    useNavDrawer({
      open,
      onClose,
      focusRef: closeBtn,
      containerRef: container,
      scrollLockQuery: opts.scrollLockQuery,
    });
    return createElement(
      "div",
      { ref: container, "data-testid": "drawer-container", tabIndex: -1 },
      createElement("button", { ref: closeBtn, "data-testid": "drawer-close", type: "button" }),
      createElement("a", { href: "/inside", "data-testid": "drawer-last" }, "آخرین لینک"),
      createElement(
        "div",
        { "aria-hidden": "true" },
        createElement("button", { type: "button", "data-testid": "aria-hidden-control" }),
      ),
    );
  };
  const view = render(createElement(Harness));
  const closeBtn = document.querySelector<HTMLElement>("[data-testid=drawer-close]")!;
  const last = document.querySelector<HTMLElement>("[data-testid=drawer-last]")!;
  return { onClose, closeBtn, last, view };
}

describe("useNavDrawer", () => {
  it("does nothing while closed", () => {
    renderDrawer(false);
    expect(document.body.classList.contains("nav-drawer-open")).toBe(false);
  });

  it("focuses the drawer close button while open", () => {
    const { closeBtn } = renderDrawer(true);
    expect(document.activeElement).toBe(closeBtn);
  });

  it("closes on Escape while open", () => {
    const { onClose } = renderDrawer(true);
    act(() => {
      document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
    });
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("wraps Tab and Shift+Tab inside the drawer", () => {
    const { closeBtn, last } = renderDrawer(true);
    fireEvent.keyDown(last, { key: "Tab" });
    expect(document.activeElement).toBe(closeBtn);
    fireEvent.keyDown(closeBtn, { key: "Tab", shiftKey: true });
    expect(document.activeElement).toBe(last);
  });

  it("moves focus back inside when it escapes the drawer", () => {
    const outside = document.createElement("button");
    document.body.append(outside);
    const { closeBtn } = renderDrawer(true);
    outside.focus();
    fireEvent.keyDown(outside, { key: "Tab" });
    expect(document.activeElement).toBe(closeBtn);
    outside.remove();
  });

  it("does not restart the open effect when the onClose callback identity changes", () => {
    const onCloseA = vi.fn();
    const onCloseB = vi.fn();
    const Harness = ({ callback }: { callback: () => void }) => {
      const closeBtn = useRef<HTMLButtonElement | null>(null);
      const container = useRef<HTMLDivElement | null>(null);
      useNavDrawer({ open: true, onClose: callback, focusRef: closeBtn, containerRef: container });
      return createElement(
        "div",
        { ref: container },
        createElement("button", { ref: closeBtn, type: "button" }),
      );
    };
    const view = render(createElement(Harness, { callback: onCloseA }));
    const button = view.container.querySelector("button")!;
    button.focus();
    view.rerender(createElement(Harness, { callback: onCloseB }));
    expect(document.activeElement).toBe(button);
    fireEvent.keyDown(button, { key: "Escape" });
    expect(onCloseA).not.toHaveBeenCalled();
    expect(onCloseB).toHaveBeenCalledTimes(1);
  });

  it("removes the scroll lock and restores focus on close/unmount", () => {
    const trigger = document.createElement("button");
    document.body.append(trigger);
    trigger.focus();
    let view!: ReturnType<typeof renderDrawer>["view"];
    withOverlayViewport(() => {
      view = renderDrawer(true).view;
      expect(document.body.classList.contains("nav-drawer-open")).toBe(true);
    });
    view.unmount();
    expect(document.body.classList.contains("nav-drawer-open")).toBe(false);
    expect(document.activeElement).toBe(trigger);
    trigger.remove();
  });

  it("does not lock body scroll on viewports where the drawer is static", () => {
    renderDrawer(true, { scrollLockQuery: "(max-width: 1023px)" });
    expect(document.body.classList.contains("nav-drawer-open")).toBe(false);
  });

  it("locks body scroll when the media query matches (overlay viewport)", () => {
    withOverlayViewport(() => {
      renderDrawer(true, { scrollLockQuery: "(max-width: 767px)" });
      expect(document.body.classList.contains("nav-drawer-open")).toBe(true);
    });
  });
});
