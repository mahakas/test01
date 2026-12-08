import Link from "next/link";
import type { AnchorHTMLAttributes, ButtonHTMLAttributes, MouseEventHandler, ReactNode } from "react";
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
  Omit<AnchorHTMLAttributes<HTMLAnchorElement>, "children"> & {
    href: string;
    /** Prevents navigation while an action is unavailable or in progress. */
    disabled?: boolean;
  };

/** Anchor/link styled exactly like Button (for navigation actions). */
export function ButtonLink({
  variant = "primary",
  size = "md",
  block,
  loading = false,
  disabled = false,
  className,
  children,
  href,
  onClick,
  tabIndex,
  ...rest
}: ButtonLinkProps) {
  const isDisabled = disabled || loading;
  const handleClick: MouseEventHandler<HTMLAnchorElement> = (event) => {
    if (isDisabled) {
      event.preventDefault();
      event.stopPropagation();
      return;
    }
    onClick?.(event);
  };

  return (
    <Link
      {...rest}
      href={href}
      onClick={handleClick}
      tabIndex={isDisabled ? -1 : tabIndex}
      aria-disabled={isDisabled || undefined}
      aria-busy={loading || undefined}
      className={cx(buttonClass(variant, size, block), className)}
    >
      {loading ? <span className="ds-spinner" aria-hidden="true" /> : null}
      {children}
    </Link>
  );
}
