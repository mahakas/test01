/**
 * Darsyar shared UI primitives — کامپوننت‌های مشترک سیستم طراحی.
 * همه از app/tokens.css + app/ds-components.css تغذیه می‌شوند.
 */
export { default as Badge } from "./Badge";
export type { BadgeTone } from "./Badge";
export { default as Button, ButtonLink, buttonClass } from "./Button";
export type { ButtonProps, ButtonLinkProps, ButtonVariant, ButtonSize } from "./Button";
export { default as Card, cardClass } from "./Card";
export type { CardKind } from "./Card";
export { default as Field } from "./Field";
export { default as Modal } from "./Modal";
export { default as PageHeader } from "./PageHeader";
export { default as StatCard } from "./StatCard";
export { default as Table, tableClass } from "./Table";
export type { Column, TableProps, TableKind } from "./Table";
export { EmptyState, ErrorState, LoadingState, Skeleton, Spinner } from "./States";
export { cx } from "./cx";
