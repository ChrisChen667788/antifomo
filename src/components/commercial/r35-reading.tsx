"use client";

import { CommercialIcon } from "./icons";
import styles from "./r35-reading.module.css";

const chapters = [
  ["all", "menu", "全部", "All"],
  ["decision", "network", "决策链", "Network"],
  ["contacts", "people", "角色", "Roles"],
  ["steps", "milestones", "行动", "Actions"],
  ["outlook", "compare", "预测", "Outlook"],
] as const;
export type Chapter = (typeof chapters)[number][0];

export function ReadingSwitch({
  value,
  en,
  network,
  choose,
}: {
  value: Chapter;
  en: boolean;
  network: boolean;
  choose: (value: Chapter) => void;
}) {
  return (
    <div
      className={styles.index}
      data-reading-switch=""
      role="group"
      aria-label={en ? "Plan reading view" : "计划阅读范围"}
    >
      {chapters.map(([id, icon, zh, eng]) =>
        id === "decision" && !network ? null : (
          <button
            type="button"
            key={id}
            data-chapter={id}
            aria-label={en ? "Show " + eng : "显示" + zh}
            aria-pressed={value === id}
            onKeyDown={(e) => {
              if (
                e.altKey ||
                e.ctrlKey ||
                e.metaKey ||
                e.shiftKey ||
                e.nativeEvent.isComposing
              )
                return;
              const row = e.currentTarget.parentElement;
              if (!row) return;
              const options = Array.from(
                row.querySelectorAll<HTMLButtonElement>("button[data-chapter]"),
              );
              const index = options.indexOf(e.currentTarget);
              const target = {
                ArrowLeft: index - 1,
                ArrowRight: index + 1,
                Home: 0,
                End: options.length - 1,
              }[e.key];
              if (target === undefined) return;
              e.preventDefault();
              options[(target + options.length) % options.length].focus();
            }}
            onClick={(e) => {
              choose(id);
              e.currentTarget.parentElement?.scrollIntoView?.({
                block: "nearest",
              });
            }}
          >
            <CommercialIcon name={icon} size={16} />
            {en ? eng : zh}
          </button>
        ),
      )}
    </div>
  );
}

// A way out at the far end of a long chapter. Change the filter only on
// activation, and return focus to the matching button in the original index.
export function ChapterFooter({
  value,
  en,
  network,
  go,
}: {
  value: Chapter;
  en: boolean;
  network: boolean;
  go: (next: Chapter) => void;
}) {
  const order = chapters.filter(([key]) => key !== "decision" || network);
  const at = order.findIndex(([key]) => key === value);
  if (at <= 0) return null;
  const links = [order[at - 1], order[at + 1] ?? order[0]];
  return (
    <nav
      className={styles.footer}
      data-reading-footer=""
      aria-label={en ? "Continue reading" : "继续阅读"}
    >
      {links.map(([id, , zh, eng], index) => (
        <button key={id} type="button" onClick={() => go(id)}>
          <CommercialIcon
            name={id === "all" ? "menu" : "arrow"}
            size={16}
            style={
              index === 0 && id !== "all"
                ? { transform: "rotate(180deg)" }
                : undefined
            }
          />
          {en ? eng : zh}
        </button>
      ))}
    </nav>
  );
}
