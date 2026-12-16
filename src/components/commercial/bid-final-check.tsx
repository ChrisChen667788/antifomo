"use client";
import { useRef, useState } from "react";
import { buttonClass } from "./ui";
import type { Book, Send } from "./r12-bid-editor";
import styles from "./bid-final-check.module.css";

// Split only at the canonical Markdown headings produced by public_doc.
// Rejoining these exact strings preserves the signed text, including newlines.
function FullText({ book }: { book: Book }) {
  const parts = book.document.split(/(?=^## )/m);
  const marks = useRef<(HTMLSpanElement | null)[]>([]);
  const [chosen, select] = useState(0);
  if (parts.length !== book.sections.length + 2 || !book.sections.length)
    return (
      <pre className="whitespace-pre-wrap break-words">{book.document}</pre>
    );
  const names = [
    "标包与标题",
    ...book.sections.map((s, i) => i + 1 + " · " + s.heading),
    "引用目录",
  ];
  function go(n: number) {
    select(n);
    const mark = marks.current[n];
    const pane = mark?.parentElement;
    if (mark && pane) {
      pane.scrollTop +=
        mark.getBoundingClientRect().top -
        pane.getBoundingClientRect().top -
        pane.clientTop;
    }
  }
  return (
    <div className={styles.reading}>
      <div className={styles.jump}>
        <label>
          核读定位
          <select
            aria-label="跳转至正文或引用目录"
            className="cu-field"
            value={chosen}
            onChange={(event) => go(Number(event.target.value))}
          >
            {names.map((title, i) => (
              <option key={i} value={i}>
                {title}
              </option>
            ))}
          </select>
        </label>
        <button
          type="button"
          className="cu-button cu-button-secondary"
          disabled={!chosen}
          onClick={() => go(chosen - 1)}
        >
          上一段
        </button>
        <button
          type="button"
          className="cu-button cu-button-secondary"
          disabled={chosen === parts.length - 1}
          onClick={() => go(chosen + 1)}
        >
          下一段
        </button>
      </div>
      <pre tabIndex={0} aria-label="当前正文全文" className={styles.document}>
        {parts.map((text, i) => (
          <span
            key={i}
            ref={(el) => {
              marks.current[i] = el;
            }}
            data-current={chosen === i}
          >
            {text}
          </span>
        ))}
      </pre>
    </div>
  );
}

export function BidFinalCheck({
  book,
  editor,
  busy,
  send,
  actor,
  member,
}: {
  book: Book;
  editor: boolean;
  busy: boolean;
  send: Send;
  actor?: string;
  member: (id: string) => string;
}) {
  const [confirmed, set] = useState("");
  const version = JSON.stringify([
    book.package_key,
    book.bid_revision,
    book.revision,
    book.sha256,
    actor,
  ]);
  const checked = confirmed === version;
  const reviewers = [
    ...new Set(
      book.criteria.flatMap((c) =>
        c.review?.decision === "accept" && c.review.by ? [c.review.by] : [],
      ),
    ),
  ];
  const authored =
    book.sections.some((s) => s.author === actor) || book.order_by === actor;
  const signed = book.receipts.some((r) => r.valid);
  const pending = editor && !book.blockers.length && !signed;
  return (
    <section className={styles.panel} aria-label="本版签发检查">
      <h4>
        标包 {book.package_key ?? book.impact?.package_key ?? "待确认"} · 标包第{" "}
        {book.bid_revision} 版 · 响应簿第 {book.revision} 版
      </h4>
      <p>条款审阅人　{reviewers.map(member).join("、") || "待独立审阅"}</p>
      <p>
        全文引用 {book.citation_count} 条 · 正文 {book.sections.length} 段
      </p>
      <details open={pending}>
        <summary>
          {signed
            ? "核读已签正文"
            : book.blockers.length
              ? "查看当前草稿"
              : "核对待签正文"}
        </summary>
        <FullText key={book.sha256} book={book} />
        <small className="break-all">SHA-256 {book.sha256}</small>
      </details>
      {pending &&
        (authored ? (
          <p>本版撰写或编排人须交由其他成员签发。</p>
        ) : (
          <>
            <label>
              <input
                type="checkbox"
                checked={checked}
                onChange={(e) => set(e.target.checked ? version : "")}
              />{" "}
              已核对本包全文、独立审阅人及文件版次
            </label>
            <button
              type="button"
              className={buttonClass}
              disabled={busy || !checked || !reviewers.length}
              onClick={() =>
                void send({ action: "sign", expected_sha256: book.sha256 })
              }
            >
              按当前正文指纹签发
            </button>
          </>
        ))}
    </section>
  );
}
