import type { ReactNode } from "react";
import css from "./classic.module.css";

/** Keep form state and the browser's find-in-page support while reducing scroll. */
export function ClassicSection({
  label,
  hint,
  children,
}: {
  label: string;
  hint?: string | number;
  children: ReactNode;
}) {
  return (
    <details className={css.disclosure}>
      <summary>
        <span>{label}</span>
        {hint !== undefined && <span>{hint}</span>}
      </summary>
      <div className="min-w-0 space-y-3">{children}</div>
    </details>
  );
}
