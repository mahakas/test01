import type { ReactNode } from "react";
import { cx } from "./cx";

export default function PageHeader({
  title,
  description,
  actions,
  className,
}: {
  title: ReactNode;
  description?: ReactNode;
  actions?: ReactNode;
  className?: string;
}) {
  return (
    <header className={cx("ds-page-header", className)}>
      <div>
        <h1>{title}</h1>
        {description ? <p>{description}</p> : null}
      </div>
      {actions ? <div style={{ display: "flex", gap: "var(--space-2)", flexWrap: "wrap" }}>{actions}</div> : null}
    </header>
  );
}
