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
