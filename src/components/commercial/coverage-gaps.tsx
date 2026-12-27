"use client";
import { useState } from "react";
import { fieldClass } from "./ui";

import styles from "./manifest-actions.module.css";
const buckets: Record<string, string> = {
  read: "已读",
  missed: "漏读",
  duplicate: "重复",
  expired: "失效",
  pending: "待处理",
};
const categories: Record<string, string> = {
  policy: "政策",
  intention: "采购意向",
  invitation: "招标",
  unknown: "类别待核",
};
const stages: Record<string, string> = {
  not_queued: "未排队",
  queued: "待扫",
  failed: "读取失败",
  unmatched: "已读未命中",
  unverified: "正文待复核",
  matched: "已命中",
  unknown: "队列证据待核",
};
export const categoryKeys = Object.fromEntries(
  Object.entries(categories).map(([key, value]) => [value, key]),
);
type Task = {
  url: string;
  run_id?: string;
  track_id?: string;
  first_queued_at?: string;
};
type ManifestRow = Task & {
  status: "covered" | "late" | "missing";
  stage?: string;
  category?: string;
  manual?: boolean;
  expired?: boolean;
  revision_id?: string;
  captured_at?: string;
  last_attempt_at?: string;
  error_code?: string;
  audit_bucket?: string;
  duplicate_of?: string;
  current_revision_id?: string;
  current_capture_at?: string;
  event?: string;
};
export interface GapSummary {
  audit?: {
    counts: Record<string, number>;
    last_read_at: string | null;
    frozen_reason: string | null;
    manual_allowed: boolean;
  };
  coverage_ratio?: number | null;
  source_owner_id?: string;
  source_owner_name?: string;
  manual_count?: number;
  categories?: Record<
    string,
    { covered: number; expected: number; expired: number }
  >;
  pending?: { lists: Task[]; details: Task[] };
  rows: ManifestRow[];
}

function stamp(value: string) {
  return new Date(value).toLocaleString("zh-CN", { timeZone: "Asia/Shanghai" });
}
function TaskInfo({ row }: { row: Task }) {
  return (
    <>
      {row.first_queued_at && <p>首次排队 {stamp(row.first_queued_at)}</p>}
      {row.run_id && (
        <details>
          <summary className="cursor-pointer">
            查看任务 {row.run_id.slice(0, 8)}
          </summary>
          <p>运行编号 {row.run_id}</p>
          <p>订阅编号 {row.track_id}</p>
        </details>
      )}
    </>
  );
}
export function CoverageGaps({
  item,
  complete,
}: {
  item: GapSummary;
  complete: boolean;
}) {
  const [filter, setFilter] = useState("");
  const [bucket, setBucket] = useState("");
  const visible = item.rows
    .filter((r) => !bucket || r.audit_bucket === bucket)
    .filter(
      (r) => !filter || (filter === "manual" ? r.manual : r.stage === filter),
    )
    .sort(
      (a, b) =>
        ["missing", "late", "covered"].indexOf(a.status) -
        ["missing", "late", "covered"].indexOf(b.status),
    );
  return (
    <>
      <p>
        {!complete
          ? "目录未核全，仅列已知缺口，不计算覆盖率。"
          : !item.rows.length
            ? "已核对目录，本周期零公告。"
            : item.coverage_ratio != null
              ? "按期覆盖 " + (100 * item.coverage_ratio).toFixed(1) + "%"
              : ""}{" "}
        {item.manual_count != null && "人工补录 " + item.manual_count + " 条"}
      </p>
      {item.source_owner_id && (
        <p className="break-all">
          来源负责人 {item.source_owner_name ?? item.source_owner_id}
        </p>
      )}
      {item.categories && (
        <ul className="my-2">
          {Object.entries(item.categories).map(([key, value]) => (
            <li key={key}>
              {categories[key]} · 按期 {value.covered} / 应收 {value.expected} ·
              已过截止 {value.expired}
            </li>
          ))}
        </ul>
      )}
      {item.pending && (
        <section
          aria-label="本窗最近队列"
          className="my-3 grid gap-2 sm:grid-cols-2"
        >
          {(["lists", "details"] as const).map((k) => (
            <details key={k} className="min-w-0 rounded border p-2">
              <summary className="cursor-pointer">
                {k === "lists" ? "列表页积压" : "详情页积压"}{" "}
                {item.pending![k].length}
              </summary>
              {item.pending![k].length ? (
                <ul className="space-y-1">
                  {item.pending![k].map((t) => (
                    <li key={t.url} className="break-all">
                      {t.url}
                      <TaskInfo row={t} />
                    </li>
                  ))}
                </ul>
              ) : (
                <p>本窗口未记录此类积压。</p>
              )}
            </details>
          ))}
        </section>
      )}
      {item.audit && (
        <>
          <p>
            按最新正文归类。同标题且正文完全一致计重复，终止或过截止计失效。
          </p>
          <div className={styles.filters}>
            {Object.entries(buckets).map(([k, label]) => (
              <button
                type="button"
                key={k}
                aria-pressed={bucket === k}
                onClick={() => {
                  setBucket(bucket === k ? "" : k);
                  setFilter("");
                }}
              >
                {label} {item.audit!.counts[k]}
              </button>
            ))}
          </div>
        </>
      )}
      <label>
        按环节筛选
        <select
          className={fieldClass}
          value={filter}
          onChange={(e) => setFilter(e.target.value)}
        >
          <option value="">全部公告</option>
          {Object.entries({ ...stages, manual: "人工补录" }).map(
            ([stage, title]) => (
              <option value={stage} key={stage}>
                {title}
              </option>
            ),
          )}
        </select>
      </label>
      {!visible.length && !!(filter || bucket) && <p>该环节没有记录。</p>}
      <ol className="divide-y">
        {visible.map((row) => (
          <li key={row.url} className="py-2 break-all">
            {!row.stage ? (
              <p>
                {
                  {
                    covered: "按期已收录",
                    late: "逾期补录",
                    missing: "待补采",
                  }[row.status]
                }{" "}
                · {row.url}
              </p>
            ) : (
              <>
                <p>
                  {
                    {
                      covered: "按期已收录",
                      late: "逾期补录",
                      missing: "待补采",
                    }[row.status]
                  }{" "}
                  {row.category && categories[row.category]} ·{" "}
                  {stages[row.stage ?? "unknown"]}
                  {row.manual && " · 人工补录"}
                  {row.expired &&
                    (row.event === "termination" ? " · 已终止" : " · 已过截止")}
                </p>
                <p>{row.url}</p>
              </>
            )}
            {row.captured_at && <p>首采 {stamp(row.captured_at)}</p>}
            {row.last_attempt_at && (
              <p>
                最后尝试 {stamp(row.last_attempt_at)} {row.error_code}
              </p>
            )}
            {row.duplicate_of && (
              <p>与下列目录项正文重复 · {row.duplicate_of}</p>
            )}
            {row.current_revision_id &&
              row.current_revision_id !== row.revision_id && (
                <p>
                  最近修订{" "}
                  {row.current_capture_at && stamp(row.current_capture_at)} ·{" "}
                  {row.current_revision_id}
                </p>
              )}
            <TaskInfo row={row} />
            {row.revision_id && (
              <details>
                <summary className="cursor-pointer">正文版本</summary>
                {row.revision_id}
              </details>
            )}
          </li>
        ))}
      </ol>
    </>
  );
}
