"use client";
import { useState } from "react";
import {
  compareBatches,
  pageDigest,
  statuses,
  type Difference,
  type TedBatch,
} from "./ted-review";
import { fieldClass, secondaryClass } from "./ui";
import styles from "./ted-search.module.css";

function range(batch: TedBatch) {
  const count = batch.pages.reduce((n, p) => n + p.retrieved, 0);
  return (
    count +
    " / " +
    batch.pages[0].total +
    " 条 · " +
    new Date(batch.pages[0].receivedAt).toLocaleString("zh-CN")
  );
}
function Evidence({
  label,
  item,
  batch,
}: {
  label: string;
  item: Difference["before"];
  batch: TedBatch;
}) {
  if (!item)
    return (
      <div>
        <strong>{label}</strong>
        <p>已读范围内未见此编号</p>
      </div>
    );
  const source = batch.pages[item.sourcePage - 1];
  const digest = pageDigest(source.response_sha256);
  return (
    <div>
      <strong>
        {label} · 第 {item.sourcePage} 页
      </strong>
      <p dir="auto">{item.title}</p>
      {Array.from(item.title).length >= 420 && (
        <small>标题可能已截断，请核对原文。</small>
      )}
      <small>
        {item.published} · {item.language.toUpperCase()}
      </small>
      <small>
        CPV {item.codes.join(" / ")} ·{" "}
        {item.match === "category"
          ? "分类相符"
          : item.match === "mixed"
            ? "混合分类"
            : "需核实"}
      </small>
      <small>
        浏览器收到于 {new Date(source.receivedAt).toLocaleString("zh-CN")}
      </small>
      {digest ? (
        <details>
          <summary>整页响应 SHA-256</summary>
          <code>{digest}</code>
        </details>
      ) : (
        <small>本页无可核对的摘要</small>
      )}
    </div>
  );
}
function ReviewList({
  baseline,
  current,
  rows,
}: {
  baseline: TedBatch;
  current: TedBatch;
  rows: Difference[];
}) {
  const [selected, select] = useState("");
  const [reviewed, mark] = useState(new Set<string>());
  const [pending, onlyPending] = useState(false);
  const [tag, setTag] = useState("");
  const open = rows.filter((row) => !reviewed.has(row.number));
  const list = (pending ? open : rows).filter(
    (row) => !tag || row.changes.some((t) => t === tag),
  );
  const row = list.find((r) => r.number === selected) ?? list[0];
  return (
    <>
      <div className={styles.scope}>
        <label>
          差异类型
          <select
            className={fieldClass}
            value={tag}
            onChange={(e) => setTag(e.target.value)}
          >
            <option value="">全部差异</option>
            {Object.entries(statuses).map(([v, text]) => (
              <option key={v} value={v}>
                {text}
              </option>
            ))}
          </select>
        </label>
        <button
          type="button"
          className={secondaryClass}
          aria-pressed={pending}
          onClick={() => onlyPending(!pending)}
        >
          仅看待复核
        </button>
        <small role="status">
          待复核 {open.length} / {rows.length} 条
        </small>
      </div>
      {!row ? (
        <p>当前筛选没有待显示的差异。</p>
      ) : (
        <>
          <label>
            对照公告
            <select
              className={fieldClass}
              value={row.number}
              onChange={(e) => select(e.target.value)}
            >
              {list.map((item) => (
                <option key={item.number} value={item.number}>
                  {item.number} · {statuses[item.changes[0]]}
                  {reviewed.has(item.number) ? " · 已比对" : ""}
                </option>
              ))}
            </select>
          </label>
          <p role="status">
            {row.number} · {row.changes.map((t) => statuses[t]).join("、")}
          </p>
          <div className={styles.evidence} key={row.number}>
            <Evidence label="基线" item={row.before} batch={baseline} />
            <Evidence label="本次" item={row.after} batch={current} />
          </div>
          <div className={styles.actions}>
            <button
              className={secondaryClass}
              type="button"
              onClick={() => {
                const next = new Set(reviewed);
                if (next.has(row.number)) next.delete(row.number);
                else next.add(row.number);
                mark(next);
              }}
            >
              {reviewed.has(row.number) ? "撤销比对标记" : "标记已比对"}
            </button>
            <a
              href={
                "https://ted.europa.eu/en/notice/-/detail/" +
                encodeURIComponent(row.number)
              }
              target="_blank"
              rel="noreferrer noopener"
            >
              核实公告原文（新窗口）
            </a>
          </div>
          <small>
            标记仅留在此次对照中，继续读取新页会重新计算。切出页面会清空全部对照。
          </small>
        </>
      )}
    </>
  );
}
export function TedReview({
  baseline,
  current,
  setBaseline,
  busy,
}: {
  baseline?: TedBatch;
  current?: TedBatch;
  setBaseline: (batch?: TedBatch) => void;
  busy: boolean;
}) {
  if (!baseline) {
    if (!current || current.stale) return null;
    return (
      <div className={styles.actions}>
        <small>
          保留所有已读页，重新查询相同条件后逐条对照。仅保留在本页内存。
        </small>
        <button
          type="button"
          className={secondaryClass}
          disabled={busy}
          onClick={() => setBaseline(current)}
        >
          保留本次基线
        </button>
      </div>
    );
  }
  const result = current && compareBatches(baseline, current);
  return (
    <section aria-label="公告跨次对照" className={styles.review}>
      <div className={styles.actions}>
        <small role="status">基线已读 {range(baseline)}</small>
        <button
          type="button"
          className={secondaryClass}
          onClick={() => setBaseline(undefined)}
        >
          清除基线
        </button>
      </div>
      {!current || baseline.id === current.id ? (
        <small>
          再次确认相同条件并查询首页即可比较。保留基线后追加的页不会改变基线。
        </small>
      ) : !result ? (
        <small>当前结果不适合比较，请按原条件重新查询。</small>
      ) : (
        <>
          <small role="status">
            本次已读 {range(current)} · 同号字段一致 {result.unchanged} 条 ·
            差异 {result.rows.length} 条
          </small>
          {result.limited && (
            <p>
              两次覆盖范围可能不同，或存在重复和异常记录。请优先核对同号差异。
            </p>
          )}
          <small>
            仅比较已读字段，标题最长 420
            字符。不同编号不自动关联，未见不代表撤回，文字或语种变化不能证明官方更正。摘要对应原始响应整页。
          </small>
          {result.rows.length > 0 && (
            <ReviewList
              key={current.pages.length}
              baseline={baseline}
              current={current}
              rows={result.rows}
            />
          )}
        </>
      )}
    </section>
  );
}
