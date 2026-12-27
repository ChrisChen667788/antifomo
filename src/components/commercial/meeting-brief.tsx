"use client";
import { useState } from "react";
import type { DecisionView } from "./v3-deals-data";
import type { Room } from "./r22-deals-data";
import css from "./meeting-brief.module.css";

type Task = DecisionView["tasks"][number];
type Receipt = DecisionView["receipts"][number];
type Props = { view: DecisionView; room: Room; english: boolean };

export function verifiedQuote(
  task: Task,
  receipt: Receipt,
  spans: Room["spans"],
) {
  if (
    !receipt.valid ||
    receipt.withdrawn ||
    receipt.historical ||
    !task.supported ||
    task.legacy ||
    receipt.item !== task.id ||
    (receipt.person && receipt.person !== task.person) ||
    !receipt.span_id ||
    !receipt.quote ||
    !Number.isSafeInteger(receipt.offset) ||
    receipt.offset! < 0 ||
    !(
      (task.state === "done" && receipt.opinion === "yes") ||
      (task.state === "block" && receipt.opinion === "no") ||
      (task.state === "pending" && receipt.opinion === "unknown")
    )
  )
    return;
  const original = spans.find((s) => s.id === receipt.span_id);
  if (!original) return;
  // The API counts Unicode code points even when JavaScript uses surrogate pairs.
  const start = receipt.offset!;
  const quote = Array.from(original.text)
    .slice(start, start + Array.from(receipt.quote).length)
    .join("");
  return quote === receipt.quote ? quote : undefined;
}

export function agenda(view: DecisionView, room: Room, mine: boolean) {
  const me = new Set(view.users.filter((u) => u.self).map((u) => u.id));
  const byId = new Map(view.users.map((u) => [u.id, u]));
  return view.tasks
    .filter((t) => !mine || (!!t.assignee && me.has(t.assignee)))
    .map((task) => {
      const user = task.assignee ? byId.get(task.assignee) : undefined;
      const current = view.receipts.filter(
        (r) => r.item === task.id && !r.historical,
      );
      const receipt = current.length === 1 ? current[0] : undefined;
      const quote =
        receipt && !room.changed
          ? verifiedQuote(task, receipt, room.spans)
          : undefined;
      const owner =
        user && (!task.role || user.roles.includes(task.role))
          ? user.name
          : undefined;
      const date = Date.parse(task.due);
      return {
        task,
        owner,
        quote,
        receipt: quote ? receipt : undefined,
        due: Number.isFinite(date) ? date : Infinity,
      };
    })
    .filter((line) => line.task.state !== "done" || !line.quote)
    .sort((a, b) => a.due - b.due || a.task.id.localeCompare(b.task.id));
}

export function MeetingBrief({ view, room, english }: Props) {
  const [mine, limit] = useState(true);
  const [expanded, toggle] = useState(false);
  const t = (zh: string, en: string) => (english ? en : zh);
  if (!view.tasks.length || room.closed || view.simulation) return null;
  const rows = expanded ? agenda(view, room, mine) : [];
  return (
    <section
      className={css.wrap}
      aria-label={t("客户会议", "Customer meeting")}
    >
      <button
        type="button"
        aria-expanded={expanded}
        onClick={() => toggle(!expanded)}
      >
        {t("会前问题清单", "Meeting questions")}
      </button>
      {expanded && (
        <div>
          <label>
            <input
              type="checkbox"
              checked={mine}
              onChange={(e) => limit(e.currentTarget.checked)}
            />
            {t("仅我的行动", "My actions only")}
          </label>
          {!rows.length && (
            <p role="status">
              {mine
                ? t(
                    "当前没有分派给你的待核事项，可切换到团队清单。",
                    "No open actions assigned to you. Clear the filter for the team.",
                  )
                : t("当前没有待核事项。", "No open items.")}
            </p>
          )}
          {rows.map(({ task, owner, quote, receipt, due }) => {
            const question =
              !task.supported || task.state === "waiting"
                ? t(
                    "谁有权确认，前置条件是否齐全？",
                    "Who can confirm this and what is still required?",
                  )
                : task.state === "block"
                  ? t(
                      "未获同意的原因和可接受的替代方案是什么？",
                      "What was declined and which alternative could work?",
                    )
                  : task.state === "recheck" || task.state === "done"
                    ? t(
                        "原依据是否仍然有效？请重新核对。",
                        "Is the previous evidence still valid? Recheck the source.",
                      )
                    : t(
                        "谁将在何时给出书面答复？",
                        "Who will confirm in writing and by when?",
                      );
            return (
              <article key={task.id}>
                <strong>{task.customer_task}</strong>
                <p>
                  {owner ?? t("责任人待核", "Check assignee")} ·{" "}
                  {Number.isFinite(due) ? (
                    <time dateTime={task.due}>
                      {new Intl.DateTimeFormat(english ? "en-GB" : "zh-CN", {
                        dateStyle: "medium",
                        timeStyle: "short",
                        timeZone: "UTC",
                      }).format(due)}{" "}
                      UTC
                    </time>
                  ) : (
                    t("日期待确认", "Check deadline")
                  )}
                </p>
                <p>{question}</p>
                {quote && receipt && (
                  <blockquote>
                    {quote}
                    <small>
                      {" "}
                      · {t("原文位置", "Source position")} {receipt.offset! + 1}
                    </small>
                  </blockquote>
                )}
              </article>
            );
          })}
        </div>
      )}
    </section>
  );
}
