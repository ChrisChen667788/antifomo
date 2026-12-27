"use client";
import { useState } from "react";
import { CommercialIcon } from "./icons";
import type { ScheduleInput, Timeline } from "./daily-schedule-data";
import { allocate, freshDraft, type BudgetDraft } from "./daily-budget-data";
import styles from "./daily-schedule.module.css";

type Props = { data: Timeline } & Pick<ScheduleInput, "open" | "lang">;
export function DailyBudget({ data, lang, open }: Props) {
  const en = lang === "en";
  const [expanded, setExpanded] = useState(false);
  const [draft, set] = useState(() => freshDraft(data));
  const [previous, save] = useState<BudgetDraft>();
  const plan = allocate(data, draft);
  function change(next: BudgetDraft) {
    save(draft);
    set(next);
  }
  function move(id: string, date: string) {
    const later = new Map(draft.later);
    if (date) later.set(id, date);
    else later.delete(id);
    change({ ...draft, later, first: draft.first === id ? null : draft.first });
  }
  const states = {
    allocated: en ? "Fits today" : "今日可排",
    overflow: en ? "Over budget" : "余量不足",
    later: en ? "Rescheduled" : "已改排",
    invalid: en ? "Check minutes" : "核对分钟数",
  };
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
          <CommercialIcon name="clock" size={18} />
          {en ? "Follow-up budget" : "跟进时间预算"}
        </span>
        {" · "}
        {plan.valid
          ? (en ? "Over budget " : "余量不足 ") + plan.overflow
          : states.invalid}
      </summary>
      {expanded && (
        <div className={styles.body}>
          <p>
            {data.point.day} {data.point.minute} · {data.zone}
          </p>
          {data.fallback && (
            <p role="status">
              {en
                ? "Unknown workspace time zone. Using UTC."
                : "工作区时区无效，采用 UTC。"}
            </p>
          )}
          <p>
            {en
              ? "Draft for this page only. Each project starts at 30 minutes. Changing the plan never changes deadlines."
              : "仅本页临时草案，每项预估 30 分钟。改排不会修改实际截止时间。"}
          </p>
          <div className={styles.tools}>
            <label>
              {en ? "Available minutes today" : "今日可用分钟"}
              <input
                type="number"
                min={0}
                max={data.available}
                step={1}
                inputMode="numeric"
                value={draft.capacity}
                aria-invalid={plan.cap === null}
                onChange={(e) => change({ ...draft, capacity: e.target.value })}
              />
            </label>
            <button
              type="button"
              disabled={!previous}
              onClick={() => {
                if (previous) {
                  set(previous);
                  save(undefined);
                }
              }}
            >
              {en ? "Undo" : "撤销"}
            </button>
            <button type="button" onClick={() => change(freshDraft(data))}>
              {en ? "Reset" : "重置"}
            </button>
          </div>
          <p>
            {en
              ? "In deadline order. Work that cannot fit is skipped. Time estimates assume a continuous start now."
              : "按截止先后排入，放不下则尝试下一项。预计超期按现在开始连续跟进估算。"}
          </p>
          <div role="status" className={styles.total}>
            {plan.valid && plan.cap !== null ? (
              <>
                <strong>
                  {en ? "Planned" : "已安排"} {plan.used} / {plan.cap}{" "}
                  {en ? "min" : "分钟"}
                </strong>
                <span>
                  {en ? "Free" : "余量"} {plan.cap - plan.used} ·{" "}
                  {en ? "Unallocated" : "未排入"} {plan.requested - plan.used}{" "}
                  {en ? "min" : "分钟"}
                </span>
                <progress
                  aria-label={en ? "Allocated minutes" : "已安排分钟"}
                  value={plan.used}
                  max={Math.max(plan.cap, 1)}
                />
              </>
            ) : plan.cap === null ? (
              (en
                ? "Enter whole minutes from 0 to "
                : "请输入整数分钟，范围 0 至 ") + data.available
            ) : en ? (
              "Each estimate must be 1–1440 whole minutes."
            ) : (
              "每项请输入 1–1440 的整数分钟。"
            )}
          </div>
          <ol className={styles.tasks}>
            {plan.tasks.map(
              ({ row, duration, cost, exceeds, status, later, atRisk }) => (
                <li key={row.id}>
                  <div className={styles.top}>
                    <button type="button" onClick={() => open(row.id)}>
                      {row.title}
                    </button>
                    <strong
                      data-alert={status === "overflow" || status === "invalid"}
                    >
                      {plan.valid ? states[status] : states.invalid}
                    </strong>
                  </div>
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
                      {en ? "Deadline" : "实际截止"} · {row.day} {row.minute}
                    </time>
                  )}
                  {row.bucket === "overdue" && (
                    <strong data-alert="true">
                      {en ? "Already overdue" : "已逾期"}
                    </strong>
                  )}
                  {plan.valid && exceeds && (
                    <strong data-alert="true">
                      {en
                        ? "Planned after the deadline date"
                        : "改排日期晚于实际截止日"}
                    </strong>
                  )}
                  {plan.valid && atRisk && row.bucket !== "overdue" && (
                    <strong data-alert="true">
                      {en ? "May finish after deadline" : "预计完成时已超期"}
                    </strong>
                  )}
                  <div className={styles.tools}>
                    <label>
                      {en ? "Estimate (min)" : "预估分钟"}
                      <input
                        aria-label={
                          (en ? "Estimate (min) · " : "预估分钟 · ") + row.title
                        }
                        type="number"
                        min={1}
                        max={1440}
                        step={1}
                        inputMode="numeric"
                        value={duration}
                        aria-invalid={cost === null}
                        onChange={(e) =>
                          change({
                            ...draft,
                            durations: new Map(draft.durations).set(
                              row.id,
                              e.target.value,
                            ),
                          })
                        }
                      />
                    </label>
                    {!later && (
                      <button
                        type="button"
                        aria-label={
                          (en ? "Prioritise · " : "优先安排 · ") + row.title
                        }
                        aria-pressed={draft.first === row.id}
                        onClick={() =>
                          change({
                            ...draft,
                            first: draft.first === row.id ? null : row.id,
                          })
                        }
                      >
                        {en ? "Prioritise" : "优先安排"}
                      </button>
                    )}
                    <button
                      type="button"
                      aria-label={
                        (later
                          ? en
                            ? "Today"
                            : "改回今天"
                          : en
                            ? "Tomorrow"
                            : "改排明天") +
                        " · " +
                        row.title
                      }
                      onClick={() => move(row.id, later ? "" : data.tomorrow)}
                    >
                      {later
                        ? en
                          ? "Today"
                          : "改回今天"
                        : en
                          ? "Tomorrow"
                          : "改排明天"}
                    </button>
                  </div>
                  {later && (
                    <label>
                      {en ? "Follow-up date" : "跟进日期"}
                      <input
                        aria-label={
                          (en ? "Follow-up date · " : "跟进日期 · ") + row.title
                        }
                        type="date"
                        min={data.tomorrow}
                        value={later}
                        onChange={(e) => {
                          if (e.currentTarget.validity.valid && e.target.value)
                            move(row.id, e.target.value);
                        }}
                      />
                    </label>
                  )}
                </li>
              ),
            )}
          </ol>
        </div>
      )}
    </details>
  );
}
