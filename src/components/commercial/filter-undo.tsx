"use client";

import { useState } from "react";
import { CommercialIcon } from "./icons";
import styles from "./filter-undo.module.css";

export type Cleared = "搜索" | "筛选";

// The snapshot is a single in-memory edit, never a saved view or history entry.
// Back/forward, identity changes and new filters invalidate it synchronously.
export function useFilterUndo<T>(scope: string, criteria: string) {
  const [step, set] = useState<{
    label: Cleared;
    scope: string;
    expected: string;
    previous: T;
  }>();
  if (step && (step.scope !== scope || step.expected !== criteria))
    set(undefined);
  return {
    step,
    remember: (label: Cleared, expected: string, previous: T) =>
      set({ label, scope, expected, previous }),
    discard: () => set(undefined),
  };
}

export function UndoFilter({
  label,
  restore,
  className,
}: {
  label: Cleared;
  restore: () => void;
  className?: string;
}) {
  return (
    <button
      className={[styles.undo, className].filter(Boolean).join(" ")}
      type="button"
      onClick={restore}
      aria-label={"撤销清除" + label}
      title={"恢复刚才的" + label + "条件"}
    >
      <CommercialIcon name="return" size={15} />
      撤销清除
    </button>
  );
}
