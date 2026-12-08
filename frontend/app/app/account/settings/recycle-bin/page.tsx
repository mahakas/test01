"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import {
  CalendarClock,
  Check,
  ExternalLink,
  LoaderCircle,
  RotateCcw,
  Search,
  ShieldCheck,
  Trash2,
  X,
} from "lucide-react";
import { useAppContext } from "@/components/AppProvider";
import SettingsShell from "@/components/SettingsShell";
import { formatDateTime, formatNumber } from "@/lib/i18n";
import { toast } from "@/lib/toast";
import { buttonClass, cx, cardClass } from "@/components/ui";

type BinnedChat = {
  id: string;
  title: string;
  book_title: string | null;
  book_id: number | null;
  message_count: number;
  deleted_at: string | null;
  purge_at: string | null;
  days_until_purge: number | null;
  match?: { snippet: string; role: string | null } | null;
};

type BinPayload = {
  retention_days: number;
  purged_now: number;
  items: BinnedChat[];
};

function errorMessage(payload: unknown, fallback: string): string {
  if (payload && typeof payload === "object" && "detail" in payload) {
    const detail = (payload as { detail?: unknown }).detail;
    if (typeof detail === "string") return detail;
  }
  return fallback;
}

/** "Today" / "This week" / "Older" runs — a trash reads better than one flat list. */
function groupLabel(deletedAt: string | null, lang: "fa" | "en"): string {
  if (!deletedAt) return lang === "en" ? "Older" : "قدیمی‌تر";
  const days = (Date.now() - Date.parse(deletedAt)) / 86_400_000;
  if (Number.isNaN(days)) return lang === "en" ? "Older" : "قدیمی‌تر";
  if (days < 1) return lang === "en" ? "Today" : "امروز";
  if (days < 7) return lang === "en" ? "This week" : "این هفته";
  return lang === "en" ? "Older" : "قدیمی‌تر";
}

export default function RecycleBinSettingsPage() {
  const { preferences, authFetch } = useAppContext();
  const lang = preferences.general.language === "en" ? "en" : "fa";
  const tz = preferences.general.timezone || "Asia/Tehran";

  const [items, setItems] = useState<BinnedChat[]>([]);
  const [retentionDays, setRetentionDays] = useState(30);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [query, setQuery] = useState("");
  const [debouncedQuery, setDebouncedQuery] = useState("");
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [confirmPurge, setConfirmPurge] = useState<{ ids: string[] | null } | null>(null);
  const [lastRestored, setLastRestored] = useState<{ ids: string[] } | null>(null);
  const searchRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    const timer = window.setTimeout(() => setDebouncedQuery(query.trim()), 250);
    return () => window.clearTimeout(timer);
  }, [query]);

  const loadBin = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const res = await authFetch("/api/v1/tutor/sessions/trash");
      const payload = await res.json().catch(() => ({}));
      if (!res.ok) {
        throw new Error(
          errorMessage(
            payload,
            lang === "en" ? "Could not load the recycle bin." : "سطل بازیافت بارگذاری نشد."
          )
        );
      }
      const data = payload as BinPayload;
      setItems(data.items ?? []);
      setRetentionDays(data.retention_days ?? 30);
      setSelected((prev) => {
        const live = new Set((data.items ?? []).map((item) => item.id));
        return new Set([...prev].filter((id) => live.has(id)));
      });
      if (data.purged_now) {
        toast.info(
          lang === "en"
            ? `${formatNumber(data.purged_now, lang)} chats passed the retention window and were deleted for good.`
            : `${formatNumber(data.purged_now, lang)} گفت‌وگو از بازهٔ نگهداری گذشته بود و برای همیشه حذف شد.`
        );
      }
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : lang === "en"
          ? "Could not load the recycle bin."
          : "سطل بازیافت بارگذاری نشد."
      );
    } finally {
      setLoading(false);
    }
  }, [authFetch, lang]);

  useEffect(() => {
    let active = true;
    void (async () => {
      await Promise.resolve();
      if (active) await loadBin();
    })();
    return () => {
      active = false;
    };
  }, [loadBin]);

  // Server-side search inside the bin keeps snippets accurate for long chats.
  // The query is stored with its results so "no search" needs no extra render:
  // results only ever apply to the query they were fetched for.
  const [remoteSearch, setRemoteSearch] = useState<{ q: string; results: BinnedChat[] } | null>(
    null
  );
  useEffect(() => {
    if (!debouncedQuery) return;
    const queryAtRequest = debouncedQuery;
    let active = true;
    void (async () => {
      try {
        const res = await authFetch(
          `/api/v1/tutor/sessions/trash/search?q=${encodeURIComponent(queryAtRequest)}`
        );
        if (!res.ok) return;
        const payload = (await res.json()) as { results: BinnedChat[] };
        if (active) setRemoteSearch({ q: queryAtRequest, results: payload.results ?? [] });
      } catch {
        if (active) setRemoteSearch({ q: queryAtRequest, results: [] });
      }
    })();
    return () => {
      active = false;
    };
  }, [authFetch, debouncedQuery]);

  const visible = useMemo(() => {
    if (!debouncedQuery) return items;
    if (remoteSearch?.q === debouncedQuery) return remoteSearch.results;
    // Results for this query are still in flight: match locally meanwhile.
    return items.filter((item) =>
      `${item.title} ${item.book_title ?? ""}`.toLowerCase().includes(debouncedQuery.toLowerCase())
    );
  }, [debouncedQuery, items, remoteSearch]);

  const groups = useMemo(() => {
    const buckets = new Map<string, BinnedChat[]>();
    for (const item of visible) {
      const key = groupLabel(item.deleted_at, lang);
      buckets.set(key, [...(buckets.get(key) ?? []), item]);
    }
    return [...buckets.entries()];
  }, [visible, lang]);

  const allSelected = visible.length > 0 && visible.every((item) => selected.has(item.id));

  const toggle = (id: string) => {
    setSelected((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const restore = async (ids: string[] | null) => {
    setBusy(true);
    setError("");
    try {
      const res = await authFetch("/api/v1/tutor/sessions/trash/restore", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(ids ? { ids } : {}),
      });
      const payload = await res.json().catch(() => ({}));
      if (!res.ok) {
        throw new Error(
          errorMessage(payload, lang === "en" ? "Restore failed." : "بازیابی انجام نشد.")
        );
      }
      const restored = (payload as { restored?: string[] }).restored ?? [];
      setLastRestored({ ids: restored });
      setSelected(new Set());
      await loadBin();
      toast.success(
        lang === "en"
          ? `${formatNumber(restored.length, lang)} chat(s) restored to the classroom.`
          : `${formatNumber(restored.length, lang)} گفت‌وگو به کلاس درس برگشت.`
      );
    } catch (err) {
      const message =
        err instanceof Error
          ? err.message
          : lang === "en"
          ? "Restore failed."
          : "بازیابی انجام نشد.";
      setError(message);
      toast.error(message);
    } finally {
      setBusy(false);
    }
  };

  const purge = async (ids: string[] | null) => {
    setBusy(true);
    setError("");
    try {
      const res = await authFetch("/api/v1/tutor/sessions/trash/purge", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(ids ? { ids } : {}),
      });
      const payload = await res.json().catch(() => ({}));
      if (!res.ok) {
        throw new Error(
          errorMessage(payload, lang === "en" ? "Permanent delete failed." : "حذف دائمی انجام نشد.")
        );
      }
      const purged = (payload as { purged?: string[] }).purged ?? [];
      setConfirmPurge(null);
      setSelected(new Set());
      setLastRestored(null);
      await loadBin();
      toast.success(
        lang === "en"
          ? `${formatNumber(purged.length, lang)} chat(s) deleted forever.`
          : `${formatNumber(purged.length, lang)} گفت‌وگو برای همیشه حذف شد.`
      );
    } catch (err) {
      const message =
        err instanceof Error
          ? err.message
          : lang === "en"
          ? "Permanent delete failed."
          : "حذف دائمی انجام نشد.";
      setError(message);
      toast.error(message);
    } finally {
      setBusy(false);
    }
  };

  const selectedIds = [...selected];
  const purgeCount = confirmPurge?.ids?.length ?? items.length;

  return (
    <SettingsShell>
      <div className="settings-stack">
        <section className={cardClass("account", "rb-card")}>
          <div className="account-card-head">
            <div>
              <h2>
                <Trash2 size={16} /> {lang === "en" ? "Recycle Bin" : "سطل بازیافت گفت‌وگوها"}
              </h2>
              <p>
                {lang === "en"
                  ? "Chats you delete from the classroom wait here. Restore them any time, or delete them forever — after the retention window they leave on their own."
                  : "گفت‌وگوهایی که از کلاس درس حذف می‌کنی اینجا می‌مانند؛ هر وقت خواستی به کلاس برمی‌گردان یا برای همیشه پاک کن. بعد از پایان بازهٔ نگهداری، خودکار پاک می‌شوند."}
              </p>
            </div>
            <span className="rb-policy-chip">
              <CalendarClock size={14} />
              {lang === "en"
                ? `Auto-delete after ${formatNumber(retentionDays, lang)} days`
                : `حذف خودکار پس از ${formatNumber(retentionDays, lang)} روز`}
            </span>
          </div>

          {error && <div className="notice-error rb-notice">{error}</div>}

          {/* Toolbar: search + count + bulk actions */}
          <div className="rb-toolbar">
            <label className="rb-search">
              <Search size={15} />
              <input
                ref={searchRef}
                value={query}
                onChange={(event) => setQuery(event.target.value)}
                placeholder={
                  lang === "en" ? "Search the recycle bin…" : "در سطل بازیافت جستجو کن…"
                }
                maxLength={120}
                aria-label={lang === "en" ? "Search the recycle bin" : "جستجو در سطل بازیافت"}
              />
              {query && (
                <button
                  type="button"
                  className="rb-search-clear"
                  onClick={() => {
                    setQuery("");
                    searchRef.current?.focus();
                  }}
                  aria-label={lang === "en" ? "Clear search" : "پاک کردن جستجو"}
                >
                  <X size={14} />
                </button>
              )}
            </label>

            {items.length > 0 && (
              <label className="rb-select-all">
                <input
                  type="checkbox"
                  checked={allSelected}
                  onChange={() => {
                    setSelected(
                      allSelected ? new Set() : new Set(visible.map((item) => item.id))
                    );
                  }}
                />
                <span>
                  {lang === "en"
                    ? `Select all (${formatNumber(visible.length, lang)})`
                    : `انتخاب همه (${formatNumber(visible.length, lang)})`}
                </span>
              </label>
            )}

            <div className="rb-bulk">
              {selectedIds.length > 0 && (
                <button
                  type="button"
                  className={buttonClass("outline")}
                  disabled={busy}
                  onClick={() => void restore(selectedIds)}
                >
                  <RotateCcw size={14} />
                  <span>
                    {lang === "en"
                      ? `Restore (${formatNumber(selectedIds.length, lang)})`
                      : `بازیابی (${formatNumber(selectedIds.length, lang)})`}
                  </span>
                </button>
              )}
              {selectedIds.length > 0 && (
                <button
                  type="button"
                  className={cx(buttonClass("outline"), "danger")}
                  disabled={busy}
                  onClick={() => setConfirmPurge({ ids: selectedIds })}
                >
                  <Trash2 size={14} />
                  <span>
                    {lang === "en"
                      ? `Delete (${formatNumber(selectedIds.length, lang)})`
                      : `حذف (${formatNumber(selectedIds.length, lang)})`}
                  </span>
                </button>
              )}
              {items.length > 0 && (
                <>
                  <button
                    type="button"
                    className={buttonClass("outline")}
                    disabled={busy}
                    onClick={() => void restore(null)}
                  >
                    <RotateCcw size={14} />
                    <span>{lang === "en" ? "Restore all" : "بازیابی همه"}</span>
                  </button>
                  <button
                    type="button"
                    className={cx(buttonClass("outline"), "danger")}
                    disabled={busy}
                    onClick={() => setConfirmPurge({ ids: null })}
                  >
                    <Trash2 size={14} />
                    <span>{lang === "en" ? "Empty bin" : "خالی کردن سطل"}</span>
                  </button>
                </>
              )}
            </div>
          </div>

          {lastRestored && lastRestored.ids.length > 0 && (
            <div className="rb-undo">
              <span>
                {lang === "en"
                  ? `${formatNumber(lastRestored.ids.length, lang)} chat(s) restored and back in your history.`
                  : `${formatNumber(lastRestored.ids.length, lang)} گفت‌وگو بازیابی شد و به تاریخچه برگشت.`}
              </span>
              <Link href="/app" className="rb-undo-link">
                <ExternalLink size={13} />
                {lang === "en" ? "Open classroom" : "رفتن به کلاس درس"}
              </Link>
            </div>
          )}

          {loading ? (
            <div className="account-loading-box">
              <LoaderCircle className="spin" size={20} />
              <span>{lang === "en" ? "Loading the bin…" : "در حال خواندن سطل بازیافت…"}</span>
            </div>
          ) : visible.length === 0 ? (
            <div className="rb-empty">
              <div className="rb-empty-icon">
                {debouncedQuery ? <Search size={22} /> : <ShieldCheck size={22} />}
              </div>
              <b>
                {debouncedQuery
                  ? lang === "en"
                    ? "Nothing in the bin matches that search."
                    : "گفت‌وگویی با این عبارت در سطل بازیافت نیست."
                  : lang === "en"
                  ? "The recycle bin is empty."
                  : "سطل بازیافت خالی است."}
              </b>
              <span>
                {lang === "en"
                  ? "Chats you delete in the classroom appear here for a while, so an accidental delete is never final."
                  : "هر گفت‌وگویی که در کلاس درس حذف کنی، مدتی اینجا می‌ماند تا حذف اشتباهی همیشگی نباشد."}
              </span>
            </div>
          ) : (
            <div className="rb-groups">
              {groups.map(([label, groupItems]) => (
                <div key={label} className="rb-group">
                  <div className="rb-group-head">
                    <span>{label}</span>
                    <small>{formatNumber(groupItems.length, lang)}</small>
                  </div>
                  <ul className="rb-list">
                    {groupItems.map((item) => {
                      const isSelected = selected.has(item.id);
                      const days = item.days_until_purge ?? 0;
                      const urgent = days <= 7;
                      return (
                        <li
                          key={item.id}
                          className={`rb-row${isSelected ? " selected" : ""}`}
                        >
                          <label className="rb-check">
                            <input
                              type="checkbox"
                              checked={isSelected}
                              onChange={() => toggle(item.id)}
                              aria-label={
                                lang === "en"
                                  ? `Select ${item.title}`
                                  : `انتخاب ${item.title}`
                              }
                            />
                          </label>
                          <div className="rb-row-main">
                            <b>{item.title}</b>
                            <div className="rb-row-meta">
                              {item.book_title && <span>{item.book_title}</span>}
                              <span>
                                {lang === "en" ? "Deleted " : "حذف‌شده "}
                                {formatDateTime(item.deleted_at, lang, tz)}
                              </span>
                              {item.message_count > 0 && (
                                <span>
                                  {formatNumber(item.message_count, lang)}{" "}
                                  {lang === "en" ? "messages" : "پیام"}
                                </span>
                              )}
                            </div>
                            {item.match?.snippet && (
                              <em className="rb-snippet">{item.match.snippet}</em>
                            )}
                          </div>
                          <span className={`rb-days${urgent ? " urgent" : ""}`}>
                            {lang === "en"
                              ? `${formatNumber(days, lang)} d left`
                              : `${formatNumber(days, lang)} روز مانده`}
                          </span>
                          <div className="rb-row-actions">
                            <button
                              type="button"
                              className="rb-icon-btn"
                              disabled={busy}
                              onClick={() => void restore([item.id])}
                              title={lang === "en" ? "Restore" : "بازیابی"}
                              aria-label={
                                lang === "en" ? `Restore ${item.title}` : `بازیابی ${item.title}`
                              }
                            >
                              <RotateCcw size={15} />
                            </button>
                            <button
                              type="button"
                              className="rb-icon-btn danger"
                              disabled={busy}
                              onClick={() => setConfirmPurge({ ids: [item.id] })}
                              title={lang === "en" ? "Delete forever" : "حذف دائمی"}
                              aria-label={
                                lang === "en"
                                  ? `Delete ${item.title} forever`
                                  : `حذف دائمی ${item.title}`
                              }
                            >
                              <Trash2 size={15} />
                            </button>
                          </div>
                        </li>
                      );
                    })}
                  </ul>
                </div>
              ))}
            </div>
          )}
        </section>

        <section className={cardClass("account", "rb-hint-card")}>
          <div className="account-card-head">
            <div>
              <h2>
                <ShieldCheck size={16} />{" "}
                {lang === "en" ? "Before you delete forever" : "قبل از حذف دائمی"}
              </h2>
              <p>
                {lang === "en"
                  ? "Restoring puts a chat back in your classroom history with its full messages and citations. Once a chat leaves the bin it cannot be recovered."
                  : "بازیابی، گفت‌وگو را با همهٔ پیام‌ها و منابع به تاریخچهٔ کلاس برمی‌گرداند. بعد از خروج از سطل بازیافت، بازگردانی ممکن نیست."}
              </p>
            </div>
          </div>
          <ul className="rb-hint-list">
            <li>
              <Check size={14} />
              {lang === "en"
                ? "Retention is enforced by the server, not just the label."
                : "بازهٔ نگهداری در سرور اعمال می‌شود، نه فقط در متن رابط."}
            </li>
            <li>
              <Check size={14} />
              {lang === "en"
                ? "Admins see deleted chats in monitoring until they are purged."
                : "مدیر سامانه تا زمان پاک‌سازی نهایی، گفت‌وگوهای حذف‌شده را در پایش می‌بیند."}
            </li>
          </ul>
        </section>
      </div>

      {confirmPurge && (
        <div
          className="modal-backdrop"
          role="presentation"
          onClick={(event) => {
            if (!busy && event.target === event.currentTarget) setConfirmPurge(null);
          }}
        >
          <section className="exam-setup-modal confirm-modal" role="dialog" aria-modal="true">
            <button
              className="modal-close icon-button"
              disabled={busy}
              onClick={() => setConfirmPurge(null)}
              aria-label={lang === "en" ? "Close" : "بستن"}
            >
              <X size={18} />
            </button>
            <div className="modal-icon danger-icon">
              <Trash2 size={22} />
            </div>
            <h2>{lang === "en" ? "Delete forever?" : "حذف دائمی؟"}</h2>
            <p>
              {lang === "en"
                ? `This permanently deletes ${formatNumber(purgeCount, lang)} chat(s) and their messages. It cannot be undone.`
                : `${formatNumber(purgeCount, lang)} گفت‌وگو و همهٔ پیام‌هایش برای همیشه حذف می‌شود. این کار برگشت‌پذیر نیست.`}
            </p>
            <div className="dialog-actions-row">
              <button
                type="button"
                className={buttonClass("outline")}
                disabled={busy}
                onClick={() => setConfirmPurge(null)}
              >
                {lang === "en" ? "Cancel" : "انصراف"}
              </button>
              <button
                type="button"
                className={buttonClass("danger")}
                disabled={busy}
                onClick={() => void purge(confirmPurge.ids)}
              >
                {busy ? <LoaderCircle className="spin" size={15} /> : <Trash2 size={15} />}
                <span>{lang === "en" ? "Delete forever" : "حذف دائمی"}</span>
              </button>
            </div>
          </section>
        </div>
      )}
    </SettingsShell>
  );
}
