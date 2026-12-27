"use client";

import { revealFocusedItem } from "./horizontal-focus";
import { useEffect, useRef, type KeyboardEvent } from "react";
import type { IntelligenceSignal } from "@/lib/api/intelligence";
import { CommercialIcon } from "./icons";
import styles from "./radar-navigation.module.css";

// Keep inspection labels separate from the set of fields supported by attachment actions.
const additionalFacts: Record<string, string> = {
  agency: "采购代理机构",
  issued_date: "成文日期",
  first_notice_date: "首次公告日期",
  correction_date: "更正日期",
  deposit_deadline: "保证金缴纳截止时间",
};
export function fieldName(labels: Record<string, string>, key: string) {
  return Object.hasOwn(labels, key)
    ? labels[key]
    : Object.hasOwn(additionalFacts, key)
      ? additionalFacts[key]
      : "其他字段";
}
export function ChangeFields({
  signal,
  labels,
}: {
  signal: IntelligenceSignal;
  labels: Record<string, string>;
}) {
  const initial = signal.version === 1;
  const keys = signal.changed_fields;
  if (!keys.length) return null;
  const supported = keys.filter(
    (key) => signal.facts[key]?.status === "supported",
  ).length;
  const names = keys.map((key) => fieldName(labels, key));
  return (
    <details className={styles.changes}>
      <summary>
        {initial ? "首次收录" : "本版变化"}
        <span>
          {initial
            ? `登记 ${keys.length} 个字段，${supported} 项有原文定位`
            : names.slice(0, 3).join("、") +
              (keys.length > 3 ? ` 等 ${keys.length} 项` : "")}
        </span>
      </summary>
      <p>
        {initial
          ? "首次收录的字段清单。是否有原文定位请逐项核对。"
          : "与上一版对照，字段变化需结合原文确认。"}
      </p>
      <dl>
        {keys.map((key, i) => (
          <div key={key}>
            <dt>{names[i]}</dt>
            <dd>
              <code>{key}</code>
            </dd>
          </div>
        ))}
      </dl>
    </details>
  );
}

export function RadarHint({ title, children, action, onAction }: {
  title: string;
  children: React.ReactNode;
  action: string;
  onAction?: () => void;
}) {
  return <div className={styles.hint}>
    <CommercialIcon name="radar" size={20} />
    <div><strong>{title}</strong><p>{children}</p></div>
    {onAction && <button type="button" className="cu-button" onClick={onAction}>{action}</button>}
  </div>;
}

const areas = [
  ["signals", "雷达收件箱", "radar"],
  ["search", "信号检索"],
  ["tracks", "赛道监测"],
  ["changes", "公告更正"],
  ["inbox", "机会分派", "people"],
  ["work", "岗位协作"],
  ["sources", "来源与健康", "folder"],
  ["operations", "来源运营"],
  ["coverage", "覆盖运营"],
  ["cycles", "连续采集"],
  ["watchlists", "订阅"],
  ["settings", "关注配置"],
] as const;
export type Area = (typeof areas)[number][0];

export function moveButton(
  event: KeyboardEvent<HTMLElement>,
  direction: "horizontal" | "vertical",
) {
  if (
    !(event.target instanceof HTMLButtonElement) ||
    event.altKey ||
    event.metaKey ||
    event.ctrlKey ||
    event.shiftKey ||
    event.nativeEvent.isComposing
  )
    return;
  const next = direction === "horizontal" ? "ArrowRight" : "ArrowDown";
  const prev = direction === "horizontal" ? "ArrowLeft" : "ArrowUp";
  if (!["Home", "End", next, prev].includes(event.key)) return;
  const all = Array.from(
    event.currentTarget.querySelectorAll<HTMLButtonElement>(
      "button:not(:disabled)",
    ),
  );
  const n = all.indexOf(event.target);
  if (n < 0) return;
  const index =
    event.key === "Home"
      ? 0
      : event.key === "End"
        ? all.length - 1
        : Math.min(
            all.length - 1,
            Math.max(0, n + (event.key === next ? 1 : -1)),
          );
  event.preventDefault();
  all[index]?.focus();
}
export function RadarNavigation({
  teamRadar,
  redesign,
  modern,
  current,
  choose,
}: {
  teamRadar: boolean;
  redesign: boolean;
  modern: boolean;
  current: Area;
  choose: (key: Area) => void;
}) {
  const options = areas.filter(
    ([key]) =>
      (key !== "changes" || (teamRadar && redesign)) &&
      (key !== "settings" || modern) &&
      (teamRadar || ["signals", "sources", "watchlists"].includes(key)),
  );
  const bar = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const box = bar.current,
      item = box?.querySelector<HTMLButtonElement>("[aria-pressed=true]");
    if (!box || !item) return;
    const rect = box.getBoundingClientRect(),
      active = item.getBoundingClientRect();
    // Keep the tab visible without pulling the user back to the page header.
    if (active.left < rect.left) box.scrollLeft += active.left - rect.left;
    if (active.right > rect.right) box.scrollLeft += active.right - rect.right;
  }, [current]);
  return (
    <nav aria-label="情报功能" className={styles.navigation}>
      <div
        className={"cu-radar-destinations " + styles.links}
        ref={bar}
        onFocus={revealFocusedItem}
        onKeyDown={(e) => moveButton(e, "horizontal")}
      >
        {options.map(([key, name, icon]) => (
          <button
            key={key}
            type="button"
            aria-pressed={current === key}
            data-group={icon}
            onClick={() => choose(key)}
          >
            {icon && <CommercialIcon name={icon} size={16} />}
            {key === "operations" && !modern ? "雷达运营" : name}
          </button>
        ))}
      </div>
      {options.length > 3 && (
        <label className={styles.jump}>
          <CommercialIcon name="menu" size={16} />
          <select
            aria-label="切换情报功能"
            value={current}
            onChange={(e) => choose(e.target.value as Area)}
          >
            {options.map(([key, name]) => (
              <option key={key} value={key}>
                {key === "operations" && !modern ? "雷达运营" : name}
              </option>
            ))}
          </select>
        </label>
      )}
    </nav>
  );
}
