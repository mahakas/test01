"use client";

import type { ReactNode } from "react";
import { ArrowDown, ArrowUp, Columns3, EyeOff, Lock, RefreshCw } from "lucide-react";

export type WidgetFrameProps = {
  widgetKey?: string;
  title: string;
  icon: ReactNode;
  badge?: ReactNode;
  headerAction?: ReactNode;
  children: ReactNode;
  className?: string;
  span?: 1 | 2 | 3;
  column?: 1 | 2 | 3;
  isPinned?: boolean;
  editing?: boolean;
  canMoveUp?: boolean;
  canMoveDown?: boolean;
  busy?: boolean;
  lang?: "fa" | "en";
  onMoveUp?: () => void;
  onMoveDown?: () => void;
  onChangeColumn?: (nextColumn: 1 | 2 | 3) => void;
  onHide?: () => void;
};

export default function WidgetFrame({
  widgetKey,
  title,
  icon,
  badge,
  headerAction,
  children,
  className,
  span = 1,
  column,
  isPinned = false,
  editing = false,
  canMoveUp = false,
  canMoveDown = false,
  busy = false,
  lang = "fa",
  onMoveUp,
  onMoveDown,
  onChangeColumn,
  onHide,
}: WidgetFrameProps) {
  const en = lang === "en";
  const spanClass = span === 3 ? "widget-span-3" : span === 2 ? "widget-span-2" : "widget-span-1";

  const cycleColumn = () => {
    if (!onChangeColumn) return;
    const current = column ?? 1;
    const next = ((current % 3) + 1) as 1 | 2 | 3;
    onChangeColumn(next);
  };

  return (
    <section
      className={`home-card widget-card ${spanClass} ${editing ? "widget-editing" : ""} ${className ?? ""}`}
      data-widget-key={widgetKey}
      aria-label={title}
    >
      <div className="home-card-head widget-card-head">
        <div className="widget-card-title">
          {icon}
          <b>{title}</b>
          {badge}
          {isPinned && editing && (
            <span
              className="widget-pin-tag"
              title={en ? "Pinned by administrator" : "قفل‌شده توسط مدیر سامانه"}
            >
              <Lock size={11} />
              {en ? "Pinned" : "ثابت"}
            </span>
          )}
        </div>
        {headerAction && !editing && <div className="widget-head-action">{headerAction}</div>}
        {editing && (
          <div className="widget-edit-controls" role="toolbar" aria-label={en ? "Layout controls" : "تنظیم چیدمان ویجت"}>
            {onMoveUp && (
              <button
                type="button"
                className="widget-ctrl-btn"
                onClick={onMoveUp}
                disabled={busy || !canMoveUp}
                aria-label={en ? `Move ${title} up` : `جابه‌جایی ${title} به بالا`}
                title={en ? "Move up" : "انتقال به بالا"}
              >
                <ArrowUp size={13} />
              </button>
            )}
            {onMoveDown && (
              <button
                type="button"
                className="widget-ctrl-btn"
                onClick={onMoveDown}
                disabled={busy || !canMoveDown}
                aria-label={en ? `Move ${title} down` : `جابه‌جایی ${title} به پایین`}
                title={en ? "Move down" : "انتقال به پایین"}
              >
                <ArrowDown size={13} />
              </button>
            )}
            {onChangeColumn && (
              <button
                type="button"
                className="widget-ctrl-btn"
                onClick={cycleColumn}
                disabled={busy}
                aria-label={en ? `Change column for ${title}` : `تغییر ستون ${title}`}
                title={en ? `Column ${column ?? 1}` : `ستون ${column ?? 1}`}
              >
                <Columns3 size={13} />
                <span className="widget-col-num">{column ?? 1}</span>
              </button>
            )}
            {onHide && (
              <button
                type="button"
                className="widget-ctrl-btn"
                onClick={onHide}
                disabled={busy || isPinned}
                aria-label={en ? `Hide ${title}` : `مخفی‌کردن ${title}`}
                title={
                  isPinned
                    ? en
                      ? "Pinned widget cannot be hidden"
                      : "این ویجت قفل است و قابل مخفی‌سازی نیست"
                    : en
                      ? "Hide widget"
                      : "مخفی‌کردن ویجت"
                }
              >
                <EyeOff size={13} />
              </button>
            )}
          </div>
        )}
      </div>
      <div className="widget-card-body">{children}</div>
    </section>
  );
}

export function WidgetSkeletonGrid({ count = 6 }: { count?: number }) {
  return (
    <div className="widget-grid" aria-busy="true" aria-label="در حال بارگذاری ویجت‌ها">
      {Array.from({ length: count }).map((_, idx) => (
        <div key={idx} className="home-card widget-card widget-skeleton">
          <div className="widget-skel-line widget-skel-title" />
          <div className="widget-skel-line" />
          <div className="widget-skel-line widget-skel-short" />
        </div>
      ))}
    </div>
  );
}

export function WidgetErrorState({
  message,
  onRetry,
  lang = "fa",
}: {
  message: string;
  onRetry?: () => void;
  lang?: "fa" | "en";
}) {
  const en = lang === "en";
  return (
    <div className="widget-error-banner" role="alert">
      <span>{message}</span>
      {onRetry && (
        <button type="button" className="widget-retry-btn" onClick={onRetry}>
          <RefreshCw size={13} />
          {en ? "Retry" : "تلاش مجدد"}
        </button>
      )}
    </div>
  );
}
