import type { ReactNode } from "react";
import { cx } from "./cx";

/** Label + control + error line, reusing the shared .form-field look. */
export default function Field({
  label,
  htmlFor,
  error,
  className,
  children,
}: {
  label: ReactNode;
  htmlFor?: string;
  error?: string | null;
  className?: string;
  children: ReactNode;
}) {
  return (
    <label className={cx("form-field", className)} htmlFor={htmlFor}>
      <span>{label}</span>
      {children}
      {error ? <p className="ds-field-error">{error}</p> : null}
    </label>
  );
}
