import { useEffect, useRef } from "react";
import styles from "./response-collaboration.module.css";

// Compare code points. Treat multiple changes on one side as one conservative span.
export function difference(base: string, revised: string) {
  const a = Array.from(base),
    b = Array.from(revised);
  let start = 0,
    suffix = 0;
  while (start < a.length && start < b.length && a[start] === b[start]) start++;
  while (
    suffix < a.length - start &&
    suffix < b.length - start &&
    a[a.length - 1 - suffix] === b[b.length - 1 - suffix]
  )
    suffix++;
  return {
    start,
    end: a.length - suffix,
    text: b.slice(start, b.length - suffix).join(""),
  };
}

export function combine(base: string, local: string, server: string) {
  if (local === server || base === server) return local;
  if (local === base) return server;
  const [left, right] = [
    difference(base, local),
    difference(base, server),
  ].sort((a, b) => a.start - b.start);
  if (left.end > right.start || left.start === right.start) return null;
  const chars = Array.from(base);
  const value =
    chars.slice(0, left.start).join("") +
    left.text +
    chars.slice(left.end, right.start).join("") +
    right.text +
    chars.slice(right.end).join("");
  return value.length > 2000 || !value.trim() ? null : value;
}

function Revision({
  base,
  value,
  title,
}: {
  base: string;
  value: string;
  title: string;
}) {
  const { start, end, text } = difference(base, value);
  const chars = Array.from(base);
  return (
    <div>
      <b>{title}</b>
      <p>
        {chars.slice(0, start).join("")}
        <del>{chars.slice(start, end).join("")}</del>
        <ins>{text}</ins>
        {chars.slice(end).join("")}
      </p>
    </div>
  );
}

export function Reconcile({
  base,
  local,
  server,
  resolve,
}: {
  base: string;
  local: string;
  server: string;
  resolve: (v: string) => void;
}) {
  const caption = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    caption.current?.focus();
  }, []);
  const merged = combine(base, local, server);
  return (
    <section className={styles.conflict} aria-label="本节并发修改">
      <h5 ref={caption} tabIndex={-1}>
        同一章节已有新稿
      </h5>
      <p>
        {merged === null
          ? "修改位置重叠或合并后超限，请对照后手动整理。"
          : "可将互不冲突的修改合在一起。"}{" "}
        选择后只更新编辑框，保存时会再次核对。
      </p>
      <details>
        <summary>开始编辑时的原文</summary>
        <p>{base}</p>
      </details>
      <div className={styles.compare}>
        <Revision base={base} value={server} title="最新保存" />
        <Revision base={base} value={local} title="我的修改" />
      </div>
      <div className={styles.bar}>
        {merged !== null && merged !== local && merged !== server && (
          <button type="button" onClick={() => resolve(merged)}>
            合并到编辑框
          </button>
        )}
        <button type="button" onClick={() => resolve(local)}>
          保留我的修改继续编辑
        </button>
        <button type="button" onClick={() => resolve(server)}>
          放弃我的修改，采用新稿
        </button>
      </div>
    </section>
  );
}
