import type { ButtonHTMLAttributes, HTMLAttributes, ReactNode } from "react";
import { SfIcon, type SfIconName } from "./Icons";

export type ButtonVariant = "primary" | "secondary" | "accent" | "ghost" | "danger";
export type ButtonSize = "sm" | "md";

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
  size?: ButtonSize;
  icon?: SfIconName;
}

export function Button({
  variant = "secondary",
  size = "md",
  icon,
  className = "",
  children,
  type = "button",
  ...rest
}: ButtonProps) {
  const classes = [
    "sf-btn",
    `sf-btn-${variant}`,
    size === "sm" ? "sf-btn-sm" : "",
    className,
  ]
    .filter(Boolean)
    .join(" ");

  return (
    <button type={type} className={classes} {...rest}>
      {icon && <SfIcon name={icon} size={size === "sm" ? 15 : 16} />}
      <span>{children}</span>
    </button>
  );
}

export type SemanticTone = "neutral" | "info" | "success" | "warning" | "danger";

export function statusTone(rawStatus: string): SemanticTone {
  switch (rawStatus.toLowerCase()) {
    case "confirmed":
    case "in_progress":
    case "in_production":
    case "processing":
    case "reserved":
    case "unread":
      return "info";
    case "completed":
    case "delivered":
    case "ready_for_delivery":
    case "published":
    case "active":
    case "available":
    case "processed":
    case "sent":
    case "resolved":
    case "done":
      return "success";
    case "draft":
    case "ready_for_review":
    case "pending":
    case "cleaning":
    case "maintenance":
    case "failed_retryable":
    case "medium":
    case "warning":
      return "warning";
    case "cancelled":
    case "dead_letter":
    case "failed":
    case "damaged":
    case "lost":
    case "high":
    case "critical":
    case "overdue":
      return "danger";
    default:
      return "neutral";
  }
}

interface StatusBadgeProps extends HTMLAttributes<HTMLSpanElement> {
  tone?: SemanticTone;
  dot?: boolean;
  children: ReactNode;
}

export function StatusBadge({
  tone = "neutral",
  dot = true,
  className = "",
  children,
  ...rest
}: StatusBadgeProps) {
  return (
    <span
      className={`sf-status-badge sf-tone-${tone}${className ? ` ${className}` : ""}`}
      {...rest}
    >
      {dot && <span className="sf-status-dot" aria-hidden="true" />}
      <span>{children}</span>
    </span>
  );
}

interface CardProps extends HTMLAttributes<HTMLDivElement> {
  subtle?: boolean;
  children: ReactNode;
}

export function Card({ subtle = false, className = "", children, ...rest }: CardProps) {
  return (
    <div
      className={`sf-card${subtle ? " sf-card-subtle" : ""}${className ? ` ${className}` : ""}`}
      {...rest}
    >
      {children}
    </div>
  );
}

interface SectionHeaderProps {
  title: string;
  count?: number;
  subtitle?: string;
  action?: ReactNode;
}

export function SectionHeader({ title, count, subtitle, action }: SectionHeaderProps) {
  return (
    <div className="sf-section-header">
      <div className="sf-section-header-text">
        <h3 className="sf-section-heading">
          <span>{title}</span>
          {typeof count === "number" && (
            <>
              {" "}
              <span className="sf-count-pill">{count}</span>
            </>
          )}
        </h3>
        {subtitle && <p className="sf-section-subtitle">{subtitle}</p>}
      </div>
      {action && <div className="sf-section-header-action">{action}</div>}
    </div>
  );
}

interface EmptyStateProps {
  icon?: SfIconName;
  title: string;
  description?: string;
  action?: ReactNode;
}

export function EmptyState({
  icon = "inbox",
  title,
  description,
  action,
}: EmptyStateProps) {
  return (
    <div className="sf-empty-state">
      <div className="sf-empty-icon" aria-hidden="true">
        <SfIcon name={icon} size={22} />
      </div>
      <p className="sf-empty-title">{title}</p>
      {description && <p className="sf-empty-desc">{description}</p>}
      {action && <div className="sf-empty-action">{action}</div>}
    </div>
  );
}

interface SkeletonLinesProps {
  rows?: number;
  label?: string;
}

export function SkeletonLines({ rows = 3, label = "Đang tải dữ liệu…" }: SkeletonLinesProps) {
  return (
    <div className="sf-skeleton-group" role="status" aria-busy="true" aria-label={label}>
      {Array.from({ length: rows }).map((_, idx) => (
        <div className="sf-skeleton-row" key={idx}>
          <div className="sf-skeleton-bar sf-skeleton-title" />
          <div className="sf-skeleton-bar sf-skeleton-meta" />
        </div>
      ))}
    </div>
  );
}

interface AlertBannerProps {
  tone?: "danger" | "info" | "success" | "warning";
  message: string;
  action?: ReactNode;
  testId?: string;
}

export function AlertBanner({
  tone = "info",
  message,
  action,
  testId,
}: AlertBannerProps) {
  const isError = tone === "danger";
  return (
    <div
      className={`sf-banner sf-banner-${tone}`}
      role={isError ? "alert" : "status"}
      aria-live={isError ? "assertive" : "polite"}
      data-testid={testId}
    >
      <div className="sf-banner-content">
        <SfIcon
          name={tone === "danger" || tone === "warning" ? "alert" : "checkCircle"}
          size={16}
          className="sf-banner-icon"
        />
        <span>{message}</span>
      </div>
      {action && <div className="sf-banner-action">{action}</div>}
    </div>
  );
}
