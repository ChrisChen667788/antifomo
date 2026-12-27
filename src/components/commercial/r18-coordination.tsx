"use client";
import { useState } from "react";
import {
  caseActions,
  serviceDuration,
  type ServiceCase,
  type InternalRead,
} from "@/lib/api/commercial-service-cases";
import { buttonClass, fieldClass, secondaryClass } from "./ui";
import styles from "./r17-delivery.module.css";

const goals = {
  triage: "故障定位",
  contract: "合同核对",
  retest: "交付复测",
  visit: "回访准备",
};
const labels = {
  request: "待回复",
  confirm: "已回复",
  return: "已退回",
  withdraw: "已撤回",
  stale: "依据已变化",
};
function stamp(d: string) {
  return new Date(d).toLocaleString("zh-CN", {
    timeZone: "Asia/Shanghai",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  });
}

export function ReadStatus({
  value: c,
}: {
  value: ServiceCase["coordination"];
}) {
  const last = c?.history.at(-1);
  if (!c || !last) return null;
  return (
    <div
      className={c.overdue || c.state === "stale" ? styles.late : styles.muted}
    >
      {goals[last.focus]} · {c.overdue ? "协办超期" : labels[c.state]}
      {c.state === "request" && " · " + stamp(last.due_at) + " 前（上海）"}
    </div>
  );
}

export function replyStats(history: InternalRead[]) {
  const requests = new Map(
    history.filter((h) => h.action === "request").map((h) => [h.revision, h]),
  );
  const answered = history.flatMap((h) => {
    const r = requests.get(h.request_revision);
    if (!r || !["confirm", "return"].includes(h.action)) return [];
    const elapsed = Date.parse(h.at) - Date.parse(r.at);
    return elapsed >= 0
      ? [
          {
            elapsed,
            late: Date.parse(h.at) >= Date.parse(r.due_at),
            returned: h.action === "return",
          },
        ]
      : [];
  });
  return {
    requests: requests.size,
    replies: answered.length,
    late: answered.filter((a) => a.late).length,
    returned: answered.filter((a) => a.returned).length,
    longest: answered.length
      ? Math.ceil(Math.max(...answered.map((a) => a.elapsed)) / 60000)
      : null,
  };
}

export function caseTimeline(row: ServiceCase) {
  return [
    ...(row.data.events ?? []).map((e) => ({
      ...e,
      label: caseActions[e.action] ?? "工单记录",
      internal: false,
    })),
    ...(row.coordination?.history ?? []).map((h) => ({
      ...h,
      label:
        goals[h.focus] +
        " · " +
        (h.action === "request" ? "发起" : labels[h.action]) +
        " · 关联第 " +
        h.request_revision +
        " 版",
      internal: true,
    })),
  ].sort((a, b) => Date.parse(a.at) - Date.parse(b.at));
}

type Props = {
  row: ServiceCase;
  userId: string;
  people: { user_id: string; name: string }[];
  manager: boolean;
  writable: boolean;
  busy: boolean;
  save: (endpoint: string, data: Record<string, unknown>) => Promise<boolean>;
};

export function Coordination({
  row,
  userId,
  people,
  manager,
  writable,
  busy,
  save,
}: Props) {
  const [note, setNote] = useState(""),
    [person, choose] = useState(""),
    [when, setWhen] = useState(""),
    [focus, setFocus] = useState("triage"),
    [only, setOnly] = useState(false);
  const c = row.coordination,
    last = c?.history.at(-1);
  const open = writable && row.data.state !== "closed";
  const owner = open && (userId === row.data.owner_id || manager);
  const waiting = c?.state === "request",
    answer = open && waiting && c?.assigned_to_me;
  const options = people.filter(
    (p) => ![row.data.owner_id, userId].includes(p.user_id),
  );
  const name = (id: string) =>
    people.find((p) => p.user_id === id)?.name ?? "成员待核";
  const due = new Date(when + ":00+08:00");
  const ready =
    options.some((p) => p.user_id === person) && Number.isFinite(due.getTime());
  const stats = replyStats(c?.history ?? []);
  if (!last && !owner) return null;
  function send(action: InternalRead["action"]) {
    if (busy || !note.trim() || (action === "request" && !ready)) return;
    void save("coordination", {
      action,
      note: note.trim(),
      ...(action === "request"
        ? { receiver_id: person, due_at: due.toISOString(), focus }
        : { request_revision: last?.request_revision }),
    });
  }
  return (
    <details
      className={styles.panel}
      open={
        answer ||
        !!c?.overdue ||
        (owner && (c?.state === "return" || c?.state === "stale"))
      }
    >
      <summary>
        内部协办{c ? " · " + (c.overdue ? "已超期" : labels[c.state]) : ""}
      </summary>
      <p className={styles.muted}>
        工单可见成员可读。协办不接管值班，不计首响，不暂停合同计时。
      </p>
      {last && c && (
        <div className={styles.line}>
          <ReadStatus value={c} />
          <p>
            协办人 {name(last.receiver_id)} · 请求来自第 {last.request_revision}{" "}
            版
          </p>
          <p>
            原请求 ·{" "}
            {c.history.find((h) => h.revision === last.request_revision)?.note}
          </p>
          {last.action !== "request" && (
            <p>
              {labels[last.action]} · {last.note}
            </p>
          )}
          {c.state === "stale" && (
            <p className={styles.late}>
              {open
                ? "先核对最新事件、合同和成员，再由负责人重派。"
                : "本单已关闭，保留协办历史。"}
            </p>
          )}
        </div>
      )}
      {(owner || answer) && (
        <div className={styles.line}>
          {owner && !waiting && (
            <div className="grid gap-2 sm:grid-cols-3">
              <label className="flex-col">
                核对事项
                <select
                  className={fieldClass}
                  value={focus}
                  onChange={(e) => setFocus(e.target.value)}
                >
                  {Object.entries(goals).map(([k, v]) => (
                    <option key={k} value={k}>
                      {v}
                    </option>
                  ))}
                </select>
              </label>
              <label className="flex-col">
                协办人
                <select
                  className={fieldClass}
                  value={person}
                  onChange={(e) => choose(e.target.value)}
                >
                  <option value="">
                    {options.length ? "选择同事" : "暂无其他成员"}
                  </option>
                  {options.map((p) => (
                    <option key={p.user_id} value={p.user_id}>
                      {p.name}
                    </option>
                  ))}
                </select>
              </label>
              <label className="flex-col">
                回复期限（上海）
                <input
                  className={fieldClass}
                  type="datetime-local"
                  value={when}
                  onChange={(e) => setWhen(e.target.value)}
                />
              </label>
            </div>
          )}
          <label className="flex-col my-2">
            {answer
              ? "核对结论或退回原因"
              : waiting
                ? "撤回原因"
                : "请对方核对什么"}
            <textarea
              className={fieldClass}
              value={note}
              maxLength={600}
              rows={2}
              onChange={(e) => setNote(e.target.value)}
            />
          </label>
          <div className="flex flex-wrap gap-2">
            {answer && (
              <>
                <button
                  type="button"
                  className={buttonClass}
                  disabled={busy || !note.trim()}
                  onClick={() => send("confirm")}
                >
                  提交核对结论
                </button>
                <button
                  type="button"
                  className={secondaryClass}
                  disabled={busy || !note.trim()}
                  onClick={() => send("return")}
                >
                  退回补充
                </button>
              </>
            )}
            {owner && !answer && (
              <button
                type="button"
                className={secondaryClass}
                disabled={busy || !note.trim() || (!waiting && !ready)}
                onClick={() => send(waiting ? "withdraw" : "request")}
              >
                {waiting ? "撤回协办" : last ? "重新发起" : "发起协办"}
              </button>
            )}
          </div>
        </div>
      )}
      {last && (
        <details className={styles.line}>
          <summary>
            回看办理过程 · {stats.requests} 次请求，{stats.replies} 次答复
          </summary>
          <p className={styles.muted}>
            含退回 {stats.returned} 次 · 超期答复 {stats.late} 次 · 最久等待{" "}
            {stats.longest == null
              ? "暂无答复"
              : serviceDuration(stats.longest)}
            。只统计已答复，按自然时间向上取整至分钟。
          </p>
          <label>
            <input
              type="checkbox"
              checked={only}
              onChange={(e) => setOnly(e.target.checked)}
            />
            只看协办
          </label>
          <ol>
            {caseTimeline(row)
              .filter((e) => !only || e.internal)
              .map((e, i) => (
                <li key={i} className={styles.line}>
                  <div className={styles.muted}>
                    {stamp(e.at)}（上海） · {name(e.actor_id)} · {e.label}
                  </div>
                  {e.note}
                </li>
              ))}
          </ol>
        </details>
      )}
    </details>
  );
}
