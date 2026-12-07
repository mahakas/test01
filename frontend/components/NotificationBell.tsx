"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { Bell, CheckCheck, Settings } from "lucide-react";
import { useAppContext } from "@/components/AppProvider";

type BellNotification = {
  id: string;
  category: string;
  title: string;
  body: string;
  severity: string;
  action_url: string | null;
  is_read: boolean;
  created_at: string | null;
};

export default function NotificationBell() {
  const { user, authFetch } = useAppContext();
  const [open, setOpen] = useState(false);
  const [unreadCount, setUnreadCount] = useState(0);
  const [items, setItems] = useState<BellNotification[]>([]);
  const [loading, setLoading] = useState(false);
  const containerRef = useRef<HTMLDivElement | null>(null);

  const loadUnread = useCallback(async () => {
    if (!user) return;
    try {
      const res = await authFetch("/api/v1/notifications/unread-count", { method: "GET" });
      if (!res.ok) return;
      const data = (await res.json()) as { unread_count?: number };
      setUnreadCount(Number(data.unread_count ?? 0));
    } catch {
      // Quietly ignore transient header poll failures.
    }
  }, [authFetch, user]);

  const loadPreview = useCallback(async () => {
    if (!user) return;
    setLoading(true);
    try {
      const res = await authFetch("/api/v1/notifications?limit=6", { method: "GET" });
      if (!res.ok) return;
      const data = (await res.json()) as {
        unread_count?: number;
        items?: BellNotification[];
      };
      setUnreadCount(Number(data.unread_count ?? 0));
      setItems(Array.isArray(data.items) ? data.items : []);
    } finally {
      setLoading(false);
    }
  }, [authFetch, user]);

  useEffect(() => {
    if (!user) return;
    let cancelled = false;
    void Promise.resolve().then(() => {
      if (!cancelled) void loadUnread();
    });
    const timer = window.setInterval(() => {
      if (!cancelled) void loadUnread();
    }, 60_000);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [loadUnread, user]);

  useEffect(() => {
    if (!open) return;
    const onOutside = (event: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(event.target as Node)) {
        setOpen(false);
      }
    };
    document.addEventListener("mousedown", onOutside);
    return () => document.removeEventListener("mousedown", onOutside);
  }, [open]);

  if (!user) return null;

  const handleToggle = () => {
    const next = !open;
    setOpen(next);
    if (next) {
      void loadPreview();
    }
  };

  const handleMarkRead = async (id: string) => {
    const res = await authFetch(`/api/v1/notifications/${encodeURIComponent(id)}/read`, {
      method: "POST",
    });
    if (res.ok) {
      setItems((prev) => prev.map((it) => (it.id === id ? { ...it, is_read: true } : it)));
      setUnreadCount((c) => Math.max(0, c - 1));
    }
  };

  const handleMarkAllRead = async () => {
    const res = await authFetch("/api/v1/notifications/read-all", { method: "POST" });
    if (res.ok) {
      setItems((prev) => prev.map((it) => ({ ...it, is_read: true })));
      setUnreadCount(0);
    }
  };

  return (
    <div ref={containerRef} style={{ position: "relative", display: "inline-flex" }}>
      <button
        type="button"
        className="icon-button"
        aria-label="مرکز اعلان‌ها"
        aria-expanded={open}
        onClick={handleToggle}
        style={{
          position: "relative",
          display: "inline-flex",
          alignItems: "center",
          justifyContent: "center",
          width: 38,
          height: 38,
          borderRadius: 10,
          border: "1px solid var(--border-subtle, rgba(0,0,0,0.12))",
          background: "var(--surface-card, rgba(255,255,255,0.75))",
          cursor: "pointer",
        }}
      >
        <Bell size={18} />
        {unreadCount > 0 ? (
          <span
            data-testid="notification-unread-badge"
            style={{
              position: "absolute",
              top: -4,
              right: -4,
              minWidth: 18,
              height: 18,
              padding: "0 4px",
              borderRadius: 999,
              background: "var(--color-danger)",
              color: "#fff",
              fontSize: 11,
              fontWeight: 700,
              display: "inline-flex",
              alignItems: "center",
              justifyContent: "center",
            }}
          >
            {unreadCount > 99 ? "99+" : unreadCount}
          </span>
        ) : null}
      </button>

      {open ? (
        <div
          role="dialog"
          aria-label="فهرست اعلان‌های اخیر"
          dir="rtl"
          style={{
            position: "absolute",
            top: 44,
            left: 0,
            width: 340,
            maxWidth: "90vw",
            borderRadius: 14,
            background: "var(--surface-elevated, #ffffff)",
            border: "1px solid var(--border-subtle, rgba(0,0,0,0.12))",
            boxShadow: "0 16px 40px rgba(0,0,0,0.14)",
            zIndex: 60,
            overflow: "hidden",
          }}
        >
          <div
            style={{
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
              padding: "10px 14px",
              borderBottom: "1px solid var(--border-subtle, rgba(0,0,0,0.08))",
            }}
          >
            <strong style={{ fontSize: 14 }}>اعلان‌ها ({unreadCount})</strong>
            <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
              {unreadCount > 0 ? (
                <button
                  type="button"
                  onClick={() => void handleMarkAllRead()}
                  style={{
                    fontSize: 12,
                    display: "inline-flex",
                    alignItems: "center",
                    gap: 4,
                    background: "none",
                    border: 0,
                    color: "var(--color-info)",
                    cursor: "pointer",
                  }}
                >
                  <CheckCheck size={14} /> خواندن همه
                </button>
              ) : null}
              <Link
                href="/app/account/settings/notifications"
                title="تنظیمات اعلان‌ها"
                onClick={() => setOpen(false)}
                style={{ color: "inherit", opacity: 0.75 }}
              >
                <Settings size={15} />
              </Link>
            </div>
          </div>

          <div style={{ maxHeight: 320, overflowY: "auto" }}>
            {loading ? (
              <div style={{ padding: 16, fontSize: 13, opacity: 0.7 }}>در حال بارگذاری…</div>
            ) : items.length === 0 ? (
              <div style={{ padding: 18, fontSize: 13, opacity: 0.7, textAlign: "center" }}>
                اعلان جدیدی ندارید.
              </div>
            ) : (
              items.map((item) => (
                <div
                  key={item.id}
                  style={{
                    padding: "10px 14px",
                    borderBottom: "1px solid rgba(0,0,0,0.05)",
                    background: item.is_read ? "transparent" : "rgba(37,99,235,0.06)",
                  }}
                >
                  <div style={{ display: "flex", justifyContent: "space-between", gap: 8 }}>
                    <span style={{ fontSize: 13, fontWeight: item.is_read ? 500 : 700 }}>
                      {item.title}
                    </span>
                    {!item.is_read ? (
                      <button
                        type="button"
                        onClick={() => void handleMarkRead(item.id)}
                        style={{
                          fontSize: 11,
                          background: "none",
                          border: 0,
                          color: "var(--color-info)",
                          cursor: "pointer",
                          flexShrink: 0,
                        }}
                      >
                        خواندم
                      </button>
                    ) : null}
                  </div>
                  <p style={{ margin: "4px 0 0", fontSize: 12, opacity: 0.85, lineHeight: 1.6 }}>
                    {item.body}
                  </p>
                  {item.action_url ? (
                    <Link
                      href={item.action_url}
                      onClick={() => {
                        if (!item.is_read) void handleMarkRead(item.id);
                        setOpen(false);
                      }}
                      style={{ display: "inline-block", marginTop: 4, fontSize: 11, color: "var(--color-info)" }}
                    >
                      مشاهده ←
                    </Link>
                  ) : null}
                </div>
              ))
            )}
          </div>

          <div
            style={{
              padding: "9px 14px",
              textAlign: "center",
              borderTop: "1px solid var(--border-subtle, rgba(0,0,0,0.08))",
            }}
          >
            <Link
              href="/app/notifications"
              onClick={() => setOpen(false)}
              style={{ fontSize: 12.5, fontWeight: 600, color: "var(--color-info)" }}
            >
              باز کردن مرکز کامل اعلان‌ها
            </Link>
          </div>
        </div>
      ) : null}
    </div>
  );
}
