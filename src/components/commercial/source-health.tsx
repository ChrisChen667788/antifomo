import { formatTime } from "./source-panels";
export type SourceStatus = {
  source_id: string;
  source_name: string;
  run_id: string;
  state: string;
  responsible: string;
  pending: number;
  heartbeat_at: string | null;
  last_progress_at: string | null;
  last_success_at: string | null;
  oldest_pending_at: string | null;
};
const labels: Record<string, string> = {
  no_match: "本轮无匹配，可调整订阅条件",
  matched: "本轮有匹配",
  backlog: "仍有积压，等待续采",
  stalled: "任务停滞，请检查租约",
  source_failure: "来源连续失败，请检查可用性",
  running: "采集中，尚未扫完",
  incomplete: "覆盖未确认，需核查来源",
};
const roles: Record<string, string> = {
  collector: "采集任务",
  operator: "栏目值班",
  sales: "销售",
};
const stamp = (date: string | null) => (date ? formatTime(date) : "暂无");
export function SourceHealth({ rows }: { rows: SourceStatus[] }) {
  return (
    <section aria-label="来源进展" className="divide-y rounded-lg border px-3 text-sm">
      {rows.map((row) => (
        <article key={row.source_id} className="grid gap-1 py-2">
          <p>
            <strong>{row.source_name}</strong> · {labels[row.state] ?? "待核查"} ·{" "}
            {roles[row.responsible] ?? "栏目值班"}
          </p>
          <p>
            心跳 {stamp(row.heartbeat_at)} · 最后进展 {stamp(row.last_progress_at)} · 最后成功{" "}
            {stamp(row.last_success_at)}
          </p>
          {row.pending > 0 && (
            <p>
              等待 {row.pending} 项 · 最老等待 {stamp(row.oldest_pending_at)}
            </p>
          )}
          <small className="break-all">任务号 {row.run_id}</small>
        </article>
      ))}
    </section>
  );
}
