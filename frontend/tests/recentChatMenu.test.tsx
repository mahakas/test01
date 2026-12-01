import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import RecentChatMenu from "@/components/RecentChatMenu";

function renderMenu(overrides: Partial<React.ComponentProps<typeof RecentChatMenu>> = {}) {
  const props = {
    chatId: "chat-1",
    title: "حرکت بر خط راست",
    pinned: false,
    lang: "fa" as const,
    onTogglePin: vi.fn(),
    onRename: vi.fn(),
    onDelete: vi.fn(),
    ...overrides,
  };
  render(<RecentChatMenu {...props} />);
  return props;
}

afterEach(() => {
  cleanup();
  document.body.innerHTML = "";
});

describe("RecentChatMenu", () => {
  it("stays closed until the trigger is used and offers exactly three actions", async () => {
    const user = userEvent.setup();
    renderMenu();
    expect(screen.queryByRole("menu")).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /گزینه‌های بیشتر برای حرکت بر خط راست/ }));
    const menu = await screen.findByRole("menu");
    // The owner asked for these three and nothing else (no share/lock/export).
    const labels = Array.from(menu.querySelectorAll(".chat-menu-item")).map((el) =>
      el.textContent?.replace(/[A-Z]/g, "").trim()
    );
    expect(labels).toEqual(["سنجاق کردن", "تغییر نام", "پاک کردن"]);
    expect(menu.querySelectorAll('[data-key]')).toHaveLength(3);
  });

  it("portals the menu to <body> so a scrolling recent list cannot clip it", async () => {
    const user = userEvent.setup();
    renderMenu();
    await user.click(screen.getByRole("button", { name: /گزینه‌های بیشتر/ }));
    const menu = await screen.findByRole("menu");
    expect(menu.parentElement).toBe(document.body);
    expect(menu.className).toContain("chat-row-menu");
  });

  it("runs pin, rename and delete and closes after each", async () => {
    const user = userEvent.setup();
    const props = renderMenu();
    const trigger = screen.getByRole("button", { name: /گزینه‌های بیشتر/ });

    await user.click(trigger);
    await user.click(screen.getByRole("menuitem", { name: /سنجاق کردن/ }));
    expect(props.onTogglePin).toHaveBeenCalledTimes(1);
    await waitFor(() => expect(screen.queryByRole("menu")).not.toBeInTheDocument());

    await user.click(trigger);
    await user.click(screen.getByRole("menuitem", { name: /تغییر نام/ }));
    expect(props.onRename).toHaveBeenCalledTimes(1);

    await user.click(trigger);
    await user.click(screen.getByRole("menuitem", { name: /پاک کردن/ }));
    expect(props.onDelete).toHaveBeenCalledTimes(1);
  });

  it("switches the pin row to \"unpin\" when the chat is already pinned", async () => {
    const user = userEvent.setup();
    renderMenu({ pinned: true });
    await user.click(screen.getByRole("button", { name: /گزینه‌های بیشتر/ }));
    expect(screen.getByRole("menuitem", { name: /برداشتن سنجاق/ })).toBeInTheDocument();
    expect(screen.queryByRole("menuitem", { name: /^سنجاق کردن/ })).not.toBeInTheDocument();
  });

  it("closes on Escape and on an outside click", async () => {
    const user = userEvent.setup();
    renderMenu();
    const trigger = screen.getByRole("button", { name: /گزینه‌های بیشتر/ });

    await user.click(trigger);
    await screen.findByRole("menu");
    await user.keyboard("{Escape}");
    await waitFor(() => expect(screen.queryByRole("menu")).not.toBeInTheDocument());

    await user.click(trigger);
    await screen.findByRole("menu");
    await user.click(document.body);
    await waitFor(() => expect(screen.queryByRole("menu")).not.toBeInTheDocument());
  });

  it("speaks English in the English UI", async () => {
    const user = userEvent.setup();
    renderMenu({ lang: "en" });
    await user.click(screen.getByRole("button", { name: /Actions for/ }));
    for (const label of ["Pin", "Rename", "Delete"]) {
      expect(screen.getByRole("menuitem", { name: new RegExp(label) })).toBeInTheDocument();
    }
  });
});
