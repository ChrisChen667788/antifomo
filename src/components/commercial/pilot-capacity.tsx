type Endpoint = {
  requests: number;
  unexpected_failures: number;
  p95_ms: number;
  concurrency: number;
  passed: boolean;
};
type Rehearsal = {
  status: string;
  passed?: boolean;
  scope_sha?: string;
  tested_at?: string;
  attachment_bytes?: number;
  target?: number;
  requests_per_endpoint?: number;
  budget_p95_ms?: number;
  rounds?: {
    passed: boolean;
    endpoints: Record<string, Endpoint>;
    rss_peak_mb: number;
    cpu_seconds: number;
  }[];
  restore?: {
    passed: boolean;
    rto_s: number;
    rpo_s: number;
    checks: Record<string, boolean>;
    pending: number;
    readable: number;
    revoked_visible: number;
    resends: number;
  };
};
export type Capacity = {
  ready: boolean;
  checks: Record<
    string,
    {
      status: string;
      continuous_seconds?: number;
      observed_max_gap_seconds?: number;
      breakpoint?: { cycle: number; reason: string } | null;
    }
  >;
  rehearsal?: Rehearsal;
};
const titles: Record<string, string> = {
  "service-cases": "工单",
  quality: "质量看板",
  search: "本地检索",
  mixed: "混合读取",
  batch: "批量下载",
};
const status = (value: string) =>
  value === "passed" ? "已核对" : value === "invalid" ? "回执不符" : "缺回执";
export function PilotCapacity({ data }: { data: Capacity }) {
  const r = data.rehearsal;
  const restore = r?.restore;
  return (
    <section className="grid gap-2 border-y py-3 text-sm" aria-label="容量与恢复">
      <p>
        <strong>正式目标环境</strong> · {status(data.checks.target?.status)}
      </p>
      <p>
        原生隔离短测 ·{" "}
        {r?.status === "passed"
          ? r.passed
            ? "本档通过"
            : "有项目未达标"
          : status(r?.status ?? "missing")}{" "}
        · 仅限当前负载，不作为扩围凭据
      </p>
      {r?.rounds && (
        <>
          <p>
            候选版 {r.scope_sha?.slice(0, 12)} ·{" "}
            {r.tested_at ? new Date(r.tested_at).toLocaleString() : "待核"} · 附件{" "}
            {r.attachment_bytes} 字节 · 目标 {r.target} 人，每项 {r.requests_per_endpoint} 次，P95
            上限 {r.budget_p95_ms} 毫秒
          </p>
          {r.rounds.map((round, i) => (
            <details key={i} open={!round.passed}>
              <summary className="cursor-pointer">
                第 {i + 1} 轮 · {round.passed ? "通过" : "未达标"} · 进程内存峰值{" "}
                {round.rss_peak_mb} MB · CPU {round.cpu_seconds} 秒
              </summary>
              {Object.entries(round.endpoints).map(([name, e]) => (
                <p key={name}>
                  {titles[name]} · {e.requests} 次 · 峰值 {e.concurrency} 人 · P95 {e.p95_ms} 毫秒 ·
                  错误 {e.unexpected_failures} 次
                  {!e.passed &&
                    " · " +
                      [
                        e.p95_ms > (r.budget_p95_ms ?? 0) && "超时延预算",
                        e.requests < (r.requests_per_endpoint ?? 0) && "样本不足",
                        e.concurrency < (r.target ?? 0) && "并发不足",
                        e.unexpected_failures > 0 && "响应或内容异常",
                      ]
                        .filter(Boolean)
                        .join("、")}
                </p>
              ))}
            </details>
          ))}
        </>
      )}
      {restore && (
        <p>
          恢复演练 · {restore.passed ? "通过" : "未达标"} · 恢复 {restore.rto_s} 秒 · 数据窗口{" "}
          {restore.rpo_s} 秒 · 获准可读 {restore.readable} 份 · 撤权后可读 {restore.revoked_visible}{" "}
          份 · 待核 {restore.pending} 项 · 重发 {restore.resends} 次
          {!restore.checks.rto && " · 恢复超时"}
          {!restore.checks.rpo && " · 数据窗口超限"}
          {!restore.checks.authorization && " · 权限或文件核验失败"}
        </p>
      )}
      {["2.20", "2.21"].map((version) => {
        const row = data.checks[version];
        const gap = row?.breakpoint;
        const reasons: Record<string, string> = {
          heartbeat_gap: "心跳中断",
          different_segment: "切换运行段",
          missing_cycle: "周期缺号",
          reversed: "时钟倒序",
          segment_origin: "起点不符",
        };
        return (
          <p key={version}>
            {version} 连续 24 小时 ·{" "}
            {row?.status === "deferred" ? "已延期，未安排恢复" : status(row?.status)} · 连续{" "}
            {row?.continuous_seconds ?? "待核"} 秒 · 最大间隔{" "}
            {row?.observed_max_gap_seconds ?? "待核"} 秒，允许 125 秒
            {gap && " · 第 " + gap.cycle + " 周期" + (reasons[gap.reason] ?? "待核")}
          </p>
        );
      })}
    </section>
  );
}
