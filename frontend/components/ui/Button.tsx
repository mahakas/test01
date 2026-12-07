import Link from "next/link";
import type { AnchorHTMLAttributes, ButtonHTMLAttributes, ReactNode } from "react";
import { cx } from "./cx";

export type ButtonVariant = "primary" | "outline" | "quiet" | "danger";
export type ButtonSize = "md" | "sm";

const VARIANT_CLASS: Record<ButtonVariant, string> = {
  primary: "primary-button ds-btn",
  outline: "outline-button ds-btn",
  quiet: "quiet-button ds-btn",
  danger: "danger-button ds-btn",
};

export function buttonClass(
  variant: ButtonVariant = "primary",
  size: ButtonSize = "md",
  block?: boolean
): string {
  return cx(VARIANT_CLASS[variant], size === "sm" && "ds-btn--sm", block && "ds-btn--block");
}

type CommonProps = {
  variant?: ButtonVariant;
  size?: ButtonSize;
  block?: boolean;
  loading?: boolean;
  children: ReactNode;
};

export type ButtonProps = CommonProps &
  Omit<ButtonHTMLAttributes<HTMLButtonElement>, "children">;

export default function Button({
  variant = "primary",
  size = "md",
  block,
  loading = false,
  disabled,
  className,
  children,
  type = "button",
  ...rest
}: ButtonProps) {
  return (
    <button
      {...rest}
      type={type}
      disabled={disabled || loading}
      aria-busy={loading || undefined}
      className={cx(buttonClass(variant, size, block), className)}
    >
      {loading ? <span className="ds-spinner" aria-hidden="true" /> : null}
      {children}
    </button>
  );
}

export type ButtonLinkProps = CommonProps &
  Omit<AnchorHTMLAttributes<HTMLAnchorElement>, "children"> & { href: string };

/** Anchor/link styled exactly like Button (for navigation actions). */
export function ButtonLink({
  variant = "primary",
  size = "md",
  block,
  className,
  children,
  href,
  ...rest
}: ButtonLinkProps) {
  return (
    <Link {...rest} href={href} className={cx(buttonClass(variant, size, block), className)}>
      {children}
    </Link>
  );
}
