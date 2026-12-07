import type { ReactNode } from "react";
import { cx } from "./cx";

export default function StatCard({
  label,
  value,
  hint,
  className,
}: {
  label: ReactNode;
  value: ReactNode;
  hint?: ReactNode;
  className?: string;
}) {
  return (
    <div className={cx("ds-stat-card", className)}>
      <span className="ds-stat-label">{label}</span>
      <strong className="ds-stat-value">{value}</strong>
      {hint ? <span className="ds-stat-hint">{hint}</span> : null}
    </div>
  );
}
