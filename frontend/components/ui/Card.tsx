import type { ReactNode } from "react";
import { cx } from "./cx";

export default function Card({
  title,
  subtitle,
  actions,
  className,
  children,
}: {
  title?: ReactNode;
  subtitle?: ReactNode;
  actions?: ReactNode;
  className?: string;
  children: ReactNode;
}) {
  return (
    <section className={cx("ds-card", className)}>
      {title || actions ? (
        <header className="ds-page-header" style={{ marginBottom: 0 }}>
          <div>
            {title ? <h2>{title}</h2> : null}
            {subtitle ? <p className="ds-card-sub">{subtitle}</p> : null}
          </div>
          {actions ? <div style={{ display: "flex", gap: "var(--space-2)" }}>{actions}</div> : null}
        </header>
      ) : null}
      {children}
    </section>
  );
}
