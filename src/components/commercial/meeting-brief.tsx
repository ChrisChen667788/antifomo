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
    typeof receipt.person !== "string" ||
    !receipt.person.trim() ||
    receipt.person !== task.person ||
    typeof receipt.matter !== "string" ||
    !receipt.matter.trim() ||
    receipt.matter !== task.matter ||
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

// Compare the server's interpretation history. A withdrawn or superseded answer
// never becomes active again, even when the later interpretation is missing.
export function answerChanges(view: DecisionView, room: Room) {
  return view.tasks.flatMap((task) => {
    const all = view.receipts.filter((r) => r.item === task.id);
    if (!all.length) return [];
    const active = all.filter((r) => !r.historical);
    const current = active.length === 1 ? active[0] : undefined;
    const older = all.filter((r) => r.historical);
    const quote =
      current && !room.changed
        ? verifiedQuote(task, current, room.spans)
        : undefined;
    const status = !current
      ? "recheck"
      : current.withdrawn
        ? "withdrawn"
        : !quote
          ? "recheck"
          : current.opinion === "unknown"
            ? "pending"
            : current.opinion === "no"
              ? "declined"
              : "acknowledged";
    return [{ task, older, quote, status }];
  });
}

export function AnswerReview({ view, room, english }: Props) {
  const [expanded, toggle] = useState(false);
  const [onlyOpen, filter] = useState(false);
  const t = (cn: string, en: string) => (english ? en : cn);
  if (!view.receipts.length || room.closed || view.simulation) return null;
  const changes = expanded ? answerChanges(view, room) : [];
  const visible = changes.filter(
    (c) => !onlyOpen || c.status !== "acknowledged",
  );
  const labels: Record<string, string> = {
    recheck: t("重新核对授权及原文", "Recheck authority and source"),
    withdrawn: t("已撤回，需再次确认", "Withdrawn, ask again"),
    pending: t("答复待确认", "Awaiting confirmation"),
    declined: t("客户未同意", "Declined"),
    acknowledged: t("已有肯定答复", "Affirmative response"),
  };
  return (
    <section
      aria-label={t("会后核对", "After the meeting")}
      className={css.wrap}
    >
      <button
        type="button"
        aria-expanded={expanded}
        onClick={() => toggle(!expanded)}
      >
        {t("会后答复变化", "Review reply changes")}
      </button>
      {expanded && (
        <div>
          <p>
            {t(
              "按行动比较历次回执。答复只供复核，承诺仍需走正式审批。",
              "Compare recorded replies by action. Commitments still require separate approval.",
            )}
          </p>
          <label>
            <input
              type="checkbox"
              checked={onlyOpen}
              onChange={(e) => filter(e.currentTarget.checked)}
            />
            {t("只看待跟进", "Follow-up only")}
          </label>
          <p role="status">
            {visible.length} / {changes.length} {t("项行动", "actions")}
          </p>
          {visible.map(({ task, older, quote, status }) => (
            <article key={task.id}>
              <strong>{task.customer_task}</strong>
              <p>
                {t("历史回执", "Prior replies")} · {older.length}
              </p>
              {older.length > 0 && (
                <details>
                  <summary>
                    {t("查看旧答复状态", "Earlier reply status")}
                  </summary>
                  {older.map((r) => (
                    <p key={r.id}>
                      {r.withdrawn
                        ? labels.withdrawn
                        : !r.valid
                          ? t("旧授权已失效", "Past authority expired")
                          : r.opinion === "yes"
                            ? t("曾同意", "Previously agreed")
                            : r.opinion === "no"
                              ? t("曾拒绝", "Previously declined")
                              : t("当时待定", "Previously undecided")}
                    </p>
                  ))}
                </details>
              )}
              <strong>{labels[status]}</strong>
              {quote && <blockquote>{quote}</blockquote>}
            </article>
          ))}
        </div>
      )}
    </section>
  );
}
