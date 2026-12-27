"use client";

import { useState } from "react";
import type { MethodChoice, RecallResult } from "@/lib/api/commercial-memory";
import styles from "./r19-memory.module.css";

export function MethodFollowup({
  result,
  busy,
  choose,
  reset,
}: {
  result: RecallResult;
  busy: boolean;
  choose: (choice: MethodChoice) => void;
  reset: () => void;
}) {
  if (result.method_mode !== "task") return null;
  const selected = result.method_selected;
  const offers = result.method_options ?? [];
  if (!selected && !offers.length) return null;
  return (
    <section aria-label="补充核验方向" className={styles.followup}>
      <div className={styles.bar}>
        <strong>{selected ? "本次只查核验方法" : "你要核对哪一步？"}</strong>
        <button disabled={busy} type="button" onClick={reset}>
          返回修改原问题
        </button>
      </div>
      {selected ? (
        <div role="status">
          <strong>{selected.title}</strong>
          <p>{selected.limit}</p>
        </div>
      ) : (
        offers.map((item) => (
          <div className={styles.pick} key={item.choice.focus}>
            <p>{item.limit}</p>
            <button
              type="button"
              disabled={busy}
              onClick={() => choose(item.choice)}
            >
              {item.title}
            </button>
          </div>
        ))
      )}
      {!selected && (
        <span>保留原问题，只在本地查已审方法。你也可以返回原件核验。</span>
      )}
    </section>
  );
}

export function RoleTransfer({
  item,
}: {
  item: RecallResult["items"][number];
}) {
  const role = item.method_evidence?.role_match;
  if (!item.skill_fields || !role || role === "unknown") return null;
  const fields = item.skill_fields;
  if (role === "same")
    return <p className={styles.same}>适用当前岗位 · {fields.role}</p>;
  return (
    <details className={styles.transfer}>
      <summary>跨岗参考 · 请与{fields.role}核对交接</summary>
      <div>
        先确认对方可提供「{fields.handoff}」。{fields.stop}。
      </div>
      <p>仅供了解前后工序，不能代替责任岗判断。</p>
    </details>
  );
}

export interface EvidenceSpan {
  revision_id: string;
  text: string;
  char_start: number;
  char_end: number;
  page_no?: number | null;
}
export interface SourceBody {
  space_id: string;
  revision_id: string;
  content_digest: string;
  raw_text: string;
  spans?: EvidenceSpan[];
}

export function passages(body: SourceBody, markers: string[]) {
  // Anchors are suggestions only. Do not imply a page if raw offsets do not match.
  const terms = Array.from(
    new Set(markers.filter((t) => t.trim().length >= 2)),
  ).slice(0, 10);
  const raw = body.raw_text;
  if (!terms.length || raw.length > 2_000_000) return [];
  const chars = Array.from(raw);
  const anchors = new Map<
    number,
    {
      start: number;
      end: number;
      page: number | null;
      text: string;
      hits: string[];
    }
  >();
  for (const span of body.spans?.slice(0, 256) ?? []) {
    const { char_start: a, char_end: b } = span;
    if (
      span.revision_id !== body.revision_id ||
      !Number.isSafeInteger(a) ||
      !Number.isSafeInteger(b) ||
      a < 0 ||
      b <= a ||
      b > chars.length ||
      b - a > 16000
    )
      continue;
    if (chars.slice(a, b).join("") !== span.text) continue;
    const hits = terms.filter((t) => span.text.includes(t));
    if (!hits.length) continue;
    const page =
      span.page_no && Number.isSafeInteger(span.page_no) && span.page_no > 0
        ? span.page_no
        : null;
    const center = Math.min(...hits.map((t) => span.text.indexOf(t)));
    const offset = Array.from(span.text.slice(0, center)).length;
    const left = Math.max(a, a + offset - 48),
      right = Math.min(b, left + 170);
    const text = chars.slice(left, right).join("");
    anchors.set(a, {
      start: left,
      end: right,
      page,
      text,
      hits: hits.filter((t) => text.includes(t)),
    });
  }
  return [...anchors.values()]
    .sort((a, b) => b.hits.length - a.hits.length || a.start - b.start)
    .slice(0, 3);
}

export function SourceCheck({
  body,
  markers,
}: {
  body: SourceBody;
  markers?: string[];
}) {
  const [selected, set] = useState<number | null>(null);
  const [reviewed, setReviewed] = useState(false);
  if (!markers?.length) return null;
  const rows = passages(body, markers);
  const active = rows.find((r) => r.start === selected) ?? rows[0];
  return (
    <section className={styles.proof} aria-label="定位核验原句">
      <strong>在已核对版本中定位相关段落</strong>
      {active ? (
        <>
          <div className={styles.bar}>
            {rows.map((r, i) => (
              <button
                type="button"
                key={r.start}
                aria-pressed={r === active}
                onClick={() => {
                  set(r.start);
                  setReviewed(false);
                }}
              >
                {r.page ? "第 " + r.page + " 页 · " : ""}片段 {i + 1}
              </button>
            ))}
          </div>
          <p>
            第 {active.start + 1}–{active.end} 字 · {active.hits.join("、")}
          </p>
          <blockquote>{active.text}</blockquote>
          <label>
            <input
              type="checkbox"
              checked={reviewed}
              onChange={(e) => setReviewed(e.target.checked)}
            />{" "}
            已对照下方原文阅读此段
          </label>
          <p>勾选仅用于此次阅读。关键词重合不能证明本条方法适用。</p>
        </>
      ) : (
        <p>
          找不到能在当前原文核实位置的相关片段。请阅读下方原文，缺少依据时向责任人补证。
        </p>
      )}
    </section>
  );
}
