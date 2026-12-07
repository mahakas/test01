import type { ReactNode } from "react";
import { cx } from "./cx";

export function Spinner({ className }: { className?: string }) {
  return <span className={cx("ds-spinner", className)} role="status" aria-label="در حال بارگذاری" />;
}

export function LoadingState({ label = "در حال بارگذاری…", className }: { label?: string; className?: string }) {
  return (
    <div className={cx("ds-loading", className)} role="status">
      <span className="ds-spinner" aria-hidden="true" />
      <span>{label}</span>
    </div>
  );
}

export function EmptyState({
  title,
  description,
  action,
  className,
}: {
  title: ReactNode;
  description?: ReactNode;
  action?: ReactNode;
  className?: string;
}) {
  return (
    <div className={cx("ds-empty", className)}>
      <strong>{title}</strong>
      {description ? <p>{description}</p> : null}
      {action}
    </div>
  );
}

export function ErrorState({
  message,
  onRetry,
  className,
}: {
  message: ReactNode;
  onRetry?: () => void;
  className?: string;
}) {
  return (
    <div className={cx("ds-error", className)} role="alert">
      <strong>خطایی رخ داد</strong>
      <p>{message}</p>
      {onRetry ? (
        <button type="button" className="outline-button ds-btn ds-btn--sm" onClick={onRetry}>
          تلاش دوباره
        </button>
      ) : null}
    </div>
  );
}

export function Skeleton({
  width = "100%",
  height = 16,
  className,
}: {
  width?: string | number;
  height?: string | number;
  className?: string;
}) {
  return (
    <span
      className={cx("ds-skeleton", className)}
      style={{ display: "block", width, height }}
      aria-hidden="true"
    />
  );
}
