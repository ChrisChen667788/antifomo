"use client";

import { CommercialIcon } from "./icons";
import { useState } from "react";
import { post, useAuthorizedRead } from "./r8-radar-ui";
import type { IntelligenceProps } from "./source-panels";
import { useCommercialAction, useIdempotency } from "./use-commercial-action";
import {
  buttonClass,
  fieldClass,
  secondaryClass,
  Notice,
  canReview,
} from "./ui";
import styles from "./r17-screening.module.css";

type EventRow = {
  signal_id: string;
  revision_id: string;
  title: string;
  stage: string;
  match: string;
  published: boolean;
  when: string | null;
  deadline: string | null;
  span_id: string | null;
  files: {
    state: string;
    locator?: string;
    term?: string;
    version?: number;
    sha256?: string;
  }[];
};
type Row = {
  ref: string;
  basis: string;
  revision: number;
  queue: string;
  next_step: string;
  deadline: string | null;
  title: string;
  lot: string;
  buyer: string | null;
  number: string | null;
  status: "open" | "claimed" | "verified" | "stale";
  ownership: "mine" | "other" | "none";
  overdue: boolean;
  due: string | null;
  gap: boolean;
  can_finish: boolean;
  scope_warning: string | null;
  terms: string[];
  timeline: EventRow[];
  suggestions: EventRow[];
};
type Queue = { items: Row[]; count: number; truncated: boolean };
const status = {
  open: "待认领",
  claimed: "核读中",
  verified: "已核读",
  stale: "需重核",
};
const time = (v: string | null) => v?.slice(0, 16).replace("T", " ") ?? "待核";
const groups = {
  全部: () => true,
  排除非软件主项: (r: Row) => !r.scope_warning,
  次读: (r: Row) => !!r.scope_warning,
  变更: (r: Row) => r.timeline.some((e) => e.stage === "更正"),
  附件待补: (r: Row) => r.gap,
  附件线索: (r: Row) => !!r.terms.length,
  关联待核: (r: Row) => r.queue === "关联待核" || !!r.suggestions.length,
  我认领的: (r: Row) => r.ownership === "mine",
  到期或重核: (r: Row) => r.overdue || r.status === "stale",
  已核读: (r: Row) => r.status === "verified",
};
const relation: Record<string, string> = {
  current: "本条",
  exact: "同项目同包或明示全包",
  project: "同项目 · 包号待核",
  unscoped: "包号不明",
  similar: "同采购人、标题相近",
};

export function RadarFollowup(
  props: IntelligenceProps & {
    openSignal: (id: string) => void;
    base: string;
    close: () => void;
  },
) {
  const path = props.base + "/followup";
  const list = useAuthorizedRead<Queue>(path, props.token, props);
  const write = useCommercialAction(props);
  const key = useIdempotency();
  const [group, setGroup] = useState<keyof typeof groups>("全部");
  const [term, setTerm] = useState("");
  const [expanded, setExpanded] = useState("");
  const [hours, setHours] = useState("24");
  const review = canReview(props.space.role);
  const items = (list.data?.items ?? []).filter((r) =>
    [r.title, r.buyer, r.number, ...r.terms]
      .join(" ")
      .toLowerCase()
      .includes(term.trim().toLowerCase()),
  );
  const visible = items.filter(groups[group]);
  const busy = write.busy || list.busy;
  async function act(r: Row, action: "claim" | "verify" | "release") {
    const body = {
      ref: r.ref,
      basis: r.basis,
      expected_revision: r.revision,
      hours: Number(hours),
      action,
    };
    const result = await write.perform(() =>
      post(path + "/decision", props.token, {
        ...body,
        idempotency_key: key(body),
      }),
    );
    if (result)
      write.setMessage(
        action === "claim"
          ? "已认领，请留意核读期限。"
          : action === "release"
            ? "已放回待认领。"
            : "已记录本版核读。",
      );
    await list.reload();
  }
  return (
    <section className={styles.screen} aria-label="采购跟进">
      <header className="af-monitor-header">
        <div>
          <h2>采购跟进</h2>
          <p>
            当前可见 {list.data?.count ?? "—"} 份公告 · {visible.length} 条跟进
            · 北京时间。核读记录仅供团队内部使用。
          </p>
        </div>
        <div className="af-monitor-actions">
          <button
            className={secondaryClass}
            onClick={() => void list.reload()}
            disabled={busy}
          >
            刷新时点
          </button>
          <button className={secondaryClass} onClick={props.close}>
            返回监测
          </button>
        </div>
      </header>
      <Notice error={list.error || write.error} message={write.message} />
      {list.data?.truncated && (
        <p className={styles.warning}>
          仅检查最近 150 份可见公告，关联可能缺失，本页暂不可标记核读完成。
        </p>
      )}
      {list.data && (
        <>
          <div className={styles.filters}>
            <input
              className={fieldClass}
              type="search"
              aria-label="检索采购跟进"
              placeholder="采购人、标题、编号或附件线索"
              value={term}
              onChange={(e) => setTerm(e.target.value)}
            />
            <div className={styles.groups}>
              {(Object.keys(groups) as (keyof typeof groups)[]).map((g) => (
                <button
                  key={g}
                  aria-pressed={g === group}
                  onClick={() => {
                    setGroup(g);
                    write.setMessage("");
                    write.setError("");
                  }}
                >
                  {g} · {items.filter(groups[g]).length}
                </button>
              ))}
            </div>
          </div>
          <div className={styles.grid}>
            <div className={styles.heading}>
              <span>项目与标包</span>
              <span>核对重点 / 递交时点</span>
              <span>跟进状态</span>
            </div>
            {!visible.length && <p className="p-4">没有符合当前条件的跟进。</p>}
            {visible.map((r) => {
              const open = expanded === r.ref;
              const mine = r.ownership === "mine";
              return (
                <article key={r.ref} className={styles.record}>
                  <button
                    className={styles.line}
                    aria-expanded={open}
                    onClick={() => setExpanded(open ? "" : r.ref)}
                  >
                    <span>
                      <strong>{r.title}</strong>
                      {r.scope_warning && " · 次读"}{" "}
                      {r.lot && " · " + r.lot + " 包"}
                      <small>
                        {r.buyer || "采购人待核"} · {r.number || "编号待核"} ·{" "}
                        {r.timeline.length} 份公告
                        {r.terms.length ? " · " + r.terms.join("、") : ""}
                      </small>
                    </span>
                    <span>
                      <b
                        data-q={
                          r.queue === "变更待核"
                            ? "change"
                            : r.queue === "停办核对"
                              ? "closed"
                              : r.gap
                                ? "verify"
                                : ""
                        }
                      >
                        {r.queue}
                      </b>
                      <small>
                        {r.deadline ? time(r.deadline) : "暂不排期"}
                      </small>
                    </span>
                    <span>
                      {mine
                        ? "我 · "
                        : r.ownership === "other"
                          ? "同事 · "
                          : ""}
                      {r.overdue ? "核读超时" : status[r.status]}
                      <small>
                        {r.due
                          ? "核读至 " + time(r.due)
                          : r.suggestions.length
                            ? r.suggestions.length + " 条待核关联"
                            : open
                              ? "收起明细"
                              : "核对原文"}
                      </small>
                    </span>
                  </button>
                  {open && (
                    <div className={styles.detail}>
                      <strong>{r.next_step}</strong>
                      {r.scope_warning && (
                        <p className={styles.warning}>
                          建议次读 · {r.scope_warning}
                        </p>
                      )}
                      <div className={styles.evidence}>
                        <div>
                          <strong>公告沿革</strong>
                          {r.timeline.map((e, i) => (
                            <blockquote key={i}>
                              <b>
                                {e.stage} · {relation[e.match]}
                              </b>
                              <small>
                                {time(e.when)} {e.published ? "发布" : "采集"} ·
                                版本 {e.revision_id.slice(0, 8)}
                              </small>
                              {e.deadline && (
                                <div>递交截止 {time(e.deadline)}</div>
                              )}
                              <button
                                className={secondaryClass}
                                onClick={() => props.openSignal(e.signal_id)}
                                aria-label={"查看" + e.title}
                              >
                                查看{e.title}{" "}
                                <CommercialIcon name="arrow" size={15} />
                              </button>
                            </blockquote>
                          ))}
                        </div>
                        <div>
                          <strong>文件及关联</strong>
                          {!r.timeline.some((e) => e.files.length) && (
                            <small>
                              当前正文未识别到文件引用，仍需对读原文。
                            </small>
                          )}
                          {r.timeline.flatMap((e) =>
                            e.files.map((f, i) => (
                              <blockquote key={e.signal_id + "-" + i}>
                                <b>
                                  {e.stage} · {f.state}
                                </b>
                                {f.term && <p>交付线索 · {f.term}</p>}
                                {f.version && (
                                  <small>
                                    {f.locator} · 文件 v{f.version} ·{" "}
                                    {f.sha256?.slice(0, 10)}
                                  </small>
                                )}
                                <button
                                  className={secondaryClass}
                                  onClick={() => props.openSignal(e.signal_id)}
                                >
                                  回原文核附件
                                </button>
                              </blockquote>
                            )),
                          )}
                          {r.suggestions.map((e) => (
                            <blockquote key={e.signal_id}>
                              <small>{relation[e.match]} · 未合并</small>
                              <button
                                className={secondaryClass}
                                onClick={() => props.openSignal(e.signal_id)}
                              >
                                查看{e.title}{" "}
                                <CommercialIcon name="arrow" size={15} />
                              </button>
                            </blockquote>
                          ))}
                          {r.status === "stale" && (
                            <p className={styles.warning}>
                              当前材料、可见范围或时点已变化，请按当前版本重核。
                            </p>
                          )}
                          {review && r.ownership !== "other" && (
                            <div className={styles.filters}>
                              {(r.status === "open" ||
                                r.status === "stale" ||
                                r.overdue) && (
                                <>
                                  <label>
                                    核读期限
                                    <select
                                      className={fieldClass}
                                      value={hours}
                                      onChange={(e) => setHours(e.target.value)}
                                    >
                                      {[4, 24, 48].map((h) => (
                                        <option key={h} value={h}>
                                          {h} 小时
                                        </option>
                                      ))}
                                    </select>
                                  </label>
                                  <button
                                    disabled={busy}
                                    className={buttonClass}
                                    onClick={() => void act(r, "claim")}
                                  >
                                    {mine ? "重新认领" : "认领核读"}
                                  </button>
                                </>
                              )}
                              {mine && r.status === "claimed" && !r.overdue && (
                                <button
                                  disabled={busy || !r.can_finish}
                                  className={buttonClass}
                                  onClick={() => void act(r, "verify")}
                                >
                                  标记本版已核读
                                </button>
                              )}
                              {mine && (
                                <button
                                  disabled={busy}
                                  className={secondaryClass}
                                  onClick={() => void act(r, "release")}
                                >
                                  放回待认领
                                </button>
                              )}
                            </div>
                          )}
                          <small>
                            {r.can_finish
                              ? "核读期限最长至递交截止。"
                              : "需先排除上述问题。"}
                            核读不代表可投标，不会对外发送。
                          </small>
                        </div>
                      </div>
                    </div>
                  )}
                </article>
              );
            })}
          </div>
        </>
      )}
    </section>
  );
}
