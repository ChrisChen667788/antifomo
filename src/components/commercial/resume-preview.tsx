"use client";
import { useState } from "react";
import { formatTime } from "./source-panels";
import { buttonClass } from "./ui";
export type ResumePreviewData = {
  token: string;
  items: {
    source_id: string;
    name: string;
    reason: string | null;
    remaining: number;
    removed: number;
    retry_count: number;
    next_allowed_at: string | null;
    oldest: string;
    max_bytes: number;
    max_items: number;
    max_pages: number;
    interval_minutes: number;
  }[];
};
const blocks: Record<string, string> = {
  backoff: "等待允许采集时间",
  paused: "来源已暂停",
  access_blocked: "网站拒绝访问，自动采集已冻结",
  track_paused: "赛道已暂停",
  source_changed: "来源已修订，请核对权限",
  busy: "有任务尚未结束",
};
export function ResumePreview({
  data,
  busy,
  submit,
}: {
  data: ResumePreviewData;
  busy: boolean;
  submit: (ids: string[]) => void;
}) {
  const [checked, setChecked] = useState<string[]>([]);
  const selected = data.items.filter(
    (it) => !it.reason && it.remaining > 0 && checked.includes(it.source_id),
  );
  if (!data.items.length) return null;
  return (
    <fieldset className="rounded border p-3" disabled={busy}>
      <legend>选择本次续扫来源</legend>
      {data.items.map((item) => (
        <label className="my-2 block" key={item.source_id}>
          <input
            type="checkbox"
            disabled={!!item.reason || !item.remaining}
            checked={checked.includes(item.source_id)}
            onChange={(e) =>
              setChecked(
                e.target.checked
                  ? [...checked, item.source_id]
                  : checked.filter((id) => id !== item.source_id),
              )
            }
          />{" "}
          {item.name} · 剩余 {item.remaining} 条 · 待重试 {item.retry_count} 条{" "}
          {item.removed > 0 && " · 已失权 " + item.removed + " 条"}
          <span className="block pl-5">
            {item.reason ? blocks[item.reason] : "可续扫"} · 最早可采{" "}
            {item.reason && item.reason !== "backoff"
              ? "待重新核准"
              : item.next_allowed_at
                ? formatTime(item.next_allowed_at)
                : "当前"}{" "}
            · 最早等待 {formatTime(item.oldest)}
          </span>
          <span className="block pl-5">
            每轮最多 {item.max_pages} 个列表页、{item.max_items} 篇详情、
            {item.max_bytes} 字节，最短间隔 {item.interval_minutes} 分钟
          </span>
        </label>
      ))}
      <button
        type="button"
        className={buttonClass}
        disabled={!selected.length}
        onClick={() => submit(selected.map((item) => item.source_id))}
      >
        确认续扫 {selected.length} 个来源
      </button>
    </fieldset>
  );
}
