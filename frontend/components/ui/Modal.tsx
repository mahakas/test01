import type { ReactNode } from "react";
import { cx } from "./cx";

/** Lightweight accessible dialog (backdrop + role=dialog + Escape). */
export default function Modal({
  title,
  onClose,
  wide = false,
  actions,
  className,
  children,
}: {
  title: ReactNode;
  onClose: () => void;
  wide?: boolean;
  actions?: ReactNode;
  className?: string;
  children: ReactNode;
}) {
  return (
    <div
      className="ds-modal-backdrop"
      role="presentation"
      onKeyDown={(event) => {
        if (event.key === "Escape") onClose();
      }}
      onClick={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        className={cx("ds-modal", wide && "ds-modal--wide", className)}
      >
        <div className="ds-modal-head">
          <h2>{title}</h2>
          <button type="button" className="outline-button ds-btn ds-btn--sm" onClick={onClose} aria-label="بستن">
            ✕
          </button>
        </div>
        {children}
        {actions ? (
          <div className="dialog-actions-row" style={{ marginTop: 0 }}>
            {actions}
          </div>
        ) : null}
      </div>
    </div>
  );
}
