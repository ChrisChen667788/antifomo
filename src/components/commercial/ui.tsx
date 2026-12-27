import { CommercialIcon } from "./icons";
import feedback from "./notice.module.css";
import { ReactNode } from "react";
import { SpaceRole } from "@/lib/api/commercial";

export const fieldClass = "cu-field";
export const buttonClass = "cu-button";
export const secondaryClass = "cu-button cu-button-secondary";
export const roleLabel: Record<SpaceRole, string> = {
  viewer: "查看",
  reviewer: "审阅",
  editor: "编辑",
  owner: "空间负责人",
};
export function canEdit(role: SpaceRole) {
  return role === "editor" || role === "owner";
}
export function canReview(role: SpaceRole) {
  return role !== "viewer";
}
export function Field({
  label,
  children,
  requiredMark,
}: {
  label: string;
  children: ReactNode;
  requiredMark?: boolean;
}) {
  return (
    <label className="cu-label" data-required={requiredMark || undefined}>
      <span>{label}</span>
      {children}
    </label>
  );
}
export function Panel({
  title,
  description,
  children,
}: {
  title: string;
  description?: string;
  children: ReactNode;
}) {
  return (
    <section className="cu-panel">
      <h2 className="cu-panel-title">{title}</h2>
      {description && <p className="cu-panel-description">{description}</p>}
      <div className="mt-4">{children}</div>
    </section>
  );
}
export function Notice({
  error,
  message,
}: {
  error?: string;
  message?: string;
}) {
  return (
    <>
      {error && (
        <p
          role="alert"
          aria-atomic="true"
          className={"cu-notice cu-notice-error " + feedback.notice}
        >
          <CommercialIcon name="warning" size={16} />
          {error}
        </p>
      )}
      {message && (
        <p
          role="status"
          aria-atomic="true"
          className={"cu-notice cu-notice-success " + feedback.notice}
        >
          <CommercialIcon name="check" size={16} />
          {message}
        </p>
      )}
    </>
  );
}
export function WorkStatus({
  children,
  tone = "neutral",
}: {
  children: ReactNode;
  tone?: "neutral" | "attention" | "terminal" | "confirmed" | "active";
}) {
  return (
    <span className="cu-work-status" data-tone={tone}>
      {children}
    </span>
  );
}
export function lines(value: string): string[] {
  return value
    .split(/[\n,，]/)
    .map((part) => part.trim())
    .filter(Boolean);
}
