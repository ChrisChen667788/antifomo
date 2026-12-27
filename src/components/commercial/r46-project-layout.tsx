"use client";

import { useId, useRef } from "react";
import { CommercialIcon } from "./icons";
import styles from "./r46-project-layout.module.css";

const presets = [
  ["standard", "标准布局", "Standard"],
  ["reading", "专注阅读", "Reading"],
  ["wide", "宽屏核对", "Full width"],
] as const;
export type ProjectLayout = (typeof presets)[number][0];

export function ProjectLayoutPicker({
  value,
  onChange,
  en,
}: {
  value: ProjectLayout;
  onChange: (value: ProjectLayout) => void;
  en: boolean;
}) {
  const control = useRef<HTMLSelectElement>(null);
  const hint = useId();
  const explanation = en
    ? "Reading centres the text. Full width gives tables more room. Both hide the sidebar. Standard restores the previous sidebar."
    : "专注阅读将正文居中，宽屏核对将表格铺满工作区。两者均暂时收起侧栏，标准布局恢复原侧栏。";
  const reset = en ? "Restore standard layout" : "恢复标准布局";
  return (
    <div className={styles.picker}>
      <span id={hint} hidden>{explanation}</span>
      <select
        ref={control}
        value={value}
        aria-label={en ? "Project layout" : "项目布局"}
        aria-controls="r21-queue collaboration-main"
        aria-describedby={hint}
        title={explanation}
        onChange={(event) => onChange(event.currentTarget.value as ProjectLayout)}
      >
        {presets.map(([key, zh, english]) => (
          <option key={key} value={key}>
            {en ? english : zh}
          </option>
        ))}
      </select>
      {value !== "standard" && (
        <button
          type="button"
          title={reset}
          aria-label={reset}
          onClick={() => {
            onChange("standard");
            control.current?.focus({ preventScroll: true });
          }}
        >
          <CommercialIcon name="return" size={16} />
        </button>
      )}
    </div>
  );
}
