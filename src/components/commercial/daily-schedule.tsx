"use client";
import { useMemo, useState } from "react";
import { CommercialIcon } from "./icons";
import {
  schedule,
  type ScheduleInput,
  type ScheduleEntry,
  type Timeline,
} from "./daily-schedule-data";
import { DailyBudget } from "./daily-budget";
import styles from "./daily-schedule.module.css";

export function DailySchedule({
  projects,
  zone,
  now,
  lang,
  open,
}: ScheduleInput) {
  const data = useMemo(
    () => schedule(projects, zone, now),
    [projects, zone, now],
  );
  const en = lang === "en";
  if (!data)
    return (
      <p role="status">
        {en
          ? "Server time unavailable. Refresh to check deadlines."
          : "缺少有效服务器时间，请刷新后核对截止时间。"}
      </p>
    );
  if (!data.rows.length) return null;
  const scope = JSON.stringify([
    data.point.day,
    data.zone,
    data.rows.map((item) => [item.id, item.deadline]),
  ]);
  return (
    <div className={styles.panels} key={scope}>
      <Calendar data={data} lang={lang} open={open} />
      <DailyBudget data={data} lang={lang} open={open} />
    </div>
  );
}

function Calendar({
  data,
  lang,
  open,
}: { data: Timeline } & Pick<ScheduleInput, "open" | "lang">) {
  const [selection, select] = useState<"all" | ScheduleEntry["bucket"]>("all");
  const en = lang === "en";
  const [expanded, setExpanded] = useState(false);
  const { rows, point, zone } = data;
  const filters = [
    ["all", en ? "All" : "全部"],
    ["overdue", en ? "Overdue" : "已逾期"],
    ["today", en ? "Due today" : "今日待办"],
    ["later", en ? "Upcoming" : "后续"],
    ["undated", en ? "Unscheduled" : "未定日期"],
  ] as const;
  const count = (id: typeof selection) =>
    id === "all" ? rows.length : rows.filter((row) => row.bucket === id).length;
  const visible = rows.filter(
    (row) => selection === "all" || row.bucket === selection,
  );
  return (
    <details className={styles.panel} open={expanded}>
      <summary
        aria-expanded={expanded}
        onClick={(e) => {
          e.preventDefault();
          setExpanded(!expanded);
        }}
      >
        <span>
          <CommercialIcon name="calendar" size={18} />
          {en ? "Deadline calendar" : "截止日历"}
        </span>
        {" · "}
        {en ? "Overdue" : "逾期"} {count("overdue")}
      </summary>
      {expanded && (
        <div className={styles.body}>
          <p>
            {en ? "Current page as of" : "本页截至"} {point.day} {point.minute}{" "}
            · {zone}
          </p>
          {data.fallback && (
            <p role="status">
              {en
                ? "Unknown workspace time zone. Showing UTC."
                : "工作区时区无效，已按 UTC 展示。"}
            </p>
          )}
          <div
            className={styles.filters}
            role="group"
            aria-label={en ? "Filter by deadline" : "按截止时间筛选"}
          >
            {filters.map(([id, label]) => (
              <button
                type="button"
                key={id}
                aria-pressed={selection === id}
                onClick={() => select(id)}
              >
                {label} {count(id)}
              </button>
            ))}
          </div>
          <span role="status">
            {visible.length
              ? (en ? "Matching projects" : "匹配项目") + " · " + visible.length
              : en
                ? "No matches. Select All to return."
                : "没有匹配项目，可选「全部」返回。"}
          </span>
          {filters.slice(1).map(([id, label]) => {
            const group = visible.filter((row) => row.bucket === id);
            if (!group.length) return null;
            return (
              <section key={id} aria-label={label} className={styles.group}>
                <strong data-alert={id === "overdue"}>
                  {label} · {group.length}
                </strong>
                <ol>
                  {group.map((row) => (
                    <li key={row.id}>
                      <button type="button" onClick={() => open(row.id)}>
                        <span>{row.title}</span>{" "}
                        {row.due === null ? (
                          <small>
                            {row.deadline
                              ? en
                                ? "Check date or time zone"
                                : "需核对日期或时区"
                              : en
                                ? "No deadline"
                                : "未设期限"}
                          </small>
                        ) : (
                          <time dateTime={row.deadline ?? undefined}>
                            {row.day} · {row.minute}
                          </time>
                        )}
                      </button>
                    </li>
                  ))}
                </ol>
              </section>
            );
          })}
        </div>
      )}
    </details>
  );
}
