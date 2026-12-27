"use client";
import { useState, useRef, useEffect } from "react";
import { CommercialApiError, commercialRequest } from "@/lib/api/commercial";
import { useIdempotency } from "./use-commercial-action";
import styles from "./clause-reader.module.css";
import { RuntimeComparison, type Comparison } from "./v4-comparison";

type Job = {
  id: string;
  state: string;
  position?: number;
  wait_seconds?: number[];
  selected: number[];
  metrics?: { cache: boolean; total_ms?: number; reason?: string };
};
type Budget = {
  input: number;
  output: number;
  capacity: number;
  instructions: number;
  template: number;
  excess: number;
  fits: boolean;
};
type Status = {
  runtime?: string;
  comparison?: Comparison;
  can_compare?: boolean;
  can_restore?: boolean;
  revision: number;
  signal_revision: string;
  owner: boolean;
  model?: string;
  digest?: string;
  profile_revision: number;
  enabled: boolean;
  changed: boolean;
  lines: string[];
  verified?: {
    at: string;
    version: string;
    required_mib: number;
    available_mib: number;
  };
  health: { until?: string; failures?: number };
  queue: Job[];
  previous: Job[];
  budget: Budget;
  aggregate?: {
    samples: number;
    failures: number;
    average_ms: Record<string, number>;
  };
};
type Output = {
  reason?: string;
  state?: string;
  verified?: boolean;
  manifest?: { budget: Budget };
  matches?: { line: number; topic: string; rule: boolean; model: boolean }[];
  metrics?: Job["metrics"];
};
type Props = {
  token: string;
  path: string;
  revision: number;
  signal: string;
  en: boolean;
  onAccessError: (e: CommercialApiError) => void;
  onMode: (active: boolean) => void;
};
export function LocalRunner({
  token,
  path,
  revision,
  signal,
  en,
  onAccessError,
  onMode,
}: Props) {
  const [data, set] = useState<Status>();
  const [lines, select] = useState<number[]>([]);
  const [output, result] = useState<Output>();
  const [message, warn] = useState("");
  const [pending, busy] = useState("");
  const [force, setForce] = useState(false);
  const [tool, grant] = useState(false);
  const key = useIdempotency();
  const serial = useRef(0);
  const tr = (cn: string, us: string) => (en ? us : cn);
  useEffect(() => {
    const invalidate = () => {
      serial.current += 1;
    };
    const clear = () => {
      invalidate();
      set(undefined);
      result(undefined);
      busy("");
      warn("");
      select([]);
      grant(false);
      setForce(false);
    };
    document.addEventListener("visibilitychange", clear);
    window.addEventListener("blur", clear);
    return () => {
      invalidate();
      document.removeEventListener("visibilitychange", clear);
      window.removeEventListener("blur", clear);
    };
  }, []);
  async function run(action: string, job?: string) {
    const request = ++serial.current;
    warn("");
    result(undefined);
    busy(action);
    const valid = () => request === serial.current && !document.hidden;
    const body = {
      action,
      job_id: job,
      signal_revision: signal,
      expected_revision: revision,
      profile_revision: data?.profile_revision ?? 0,
      selected: lines,
      tools: tool ? ["read_selected_quote"] : [],
      force,
    };
    try {
      const answer =
        action === "status"
          ? undefined
          : await commercialRequest<Output>(path, token, {
              method: "POST",
              body: JSON.stringify({
                ...body,
                idempotency_key: key({
                  ...body,
                  nonce: action === "queue" ? crypto.randomUUID() : undefined,
                }),
              }),
            });
      if (!valid()) return;
      const status = await commercialRequest<Status>(path, token);
      if (!valid()) return;
      if (status.revision !== revision || status.signal_revision !== signal)
        throw new Error("changed");
      set(status);
      onMode(status.enabled);
      result(answer);
      if (action === "queue" && !answer?.reason) {
        select([]);
        grant(false);
        setForce(false);
      }
    } catch (e) {
      if (!valid()) return;
      if (e instanceof CommercialApiError && [401, 403].includes(e.status))
        onAccessError(e);
      set(undefined);
      warn(
        tr(
          "权限、资料或队列已改变，请刷新核对。",
          "Refresh your source, access and queue status.",
        ),
      );
    } finally {
      if (valid()) busy("");
    }
  }
  const budget = output?.manifest?.budget ?? data?.budget;
  const locked = !!pending;
  return (
    <section aria-label={tr("本机核查队列", "Local review queue")}>
      <button type="button" disabled={locked} onClick={() => run("status")}>
        {tr("本机核查 · 配置与队列", "Local review · setup and queue")}
      </button>
      {message && <p role="alert">{message}</p>}
      {data && (
        <>
          <p>
            {data.model || tr("未配置本机模型", "Local model not configured")} ·{" "}
            {data.enabled
              ? tr("队列模式", "Queue mode")
              : tr("旧版模式", "Legacy mode")}{" "}
            · {tr("配置版本", "Revision")} {data.profile_revision}
          </p>
          {data.changed && (
            <p>
              {tr(
                "配置已改变，需重新迁移和探测。",
                "Configuration changed. Migrate and retest.",
              )}
            </p>
          )}
          {data.verified && (
            <small>
              {data.runtime || "Ollama"} {data.verified.version} ·{" "}
              {data.verified.at} ·{" "}
              {tr("验证时可用 / 所需", "Available / required at verification")}{" "}
              {data.verified.available_mib} / {data.verified.required_mib} MiB
            </small>
          )}
          {data.health.until && (
            <p>
              {tr(
                "暂停推理，冷却后需连续两次探测成功",
                "Paused. Two successful probes required after cooldown.",
              )}{" "}
              · {data.health.until}
            </p>
          )}
          {data.owner && (
            <>
              <small style={{ display: "block", overflowWrap: "anywhere" }}>
                {data.digest}
              </small>
              <div className={styles.tools}>
                {(!data.enabled || data.changed) && (
                  <button
                    type="button"
                    disabled={locked || !data.model}
                    onClick={() => run("migrate")}
                  >
                    {tr(
                      "保存配置快照，启用本项目队列",
                      "Snapshot settings and enable for project",
                    )}
                  </button>
                )}
                {data.enabled && (
                  <>
                    <button
                      type="button"
                      disabled={locked || data.changed || !data.model}
                      onClick={() => run("probe")}
                    >
                      {tr("用合成样本探测", "Probe synthetic sample")}
                    </button>
                    <button
                      type="button"
                      disabled={locked}
                      onClick={() => run("rollback")}
                    >
                      {tr(
                        "回切旧版，保留历史",
                        "Use legacy mode and preserve history",
                      )}
                    </button>
                  </>
                )}
              </div>
              {data.enabled && data.can_compare && (
                <>
                  <p>
                    {tr(
                      "只测试固定合成题，不发送当前项目内容。未通过核验的运行时无法启用。",
                      "Only fixed synthetic cases are tested. No project content is sent. Unverified runtimes cannot be activated.",
                    )}
                  </p>
                  <button
                    type="button"
                    disabled={locked || data.changed}
                    onClick={() => run("compare")}
                  >
                    {tr(
                      "同题对比规则和两个本机运行时",
                      "Compare rules and both local runtimes",
                    )}
                  </button>
                </>
              )}
              {data.enabled && data.can_restore && (
                <button
                  type="button"
                  disabled={locked}
                  onClick={() => run("restore_ollama")}
                >
                  {tr(
                    "恢复此前核验的 Ollama",
                    "Restore the previous verified Ollama profile",
                  )}
                </button>
              )}
              {data.enabled && data.comparison && (
                <RuntimeComparison
                  report={data.comparison}
                  en={en}
                  locked={locked}
                  canActivate={!!data.can_compare && !data.changed}
                  activate={() => run("activate_candidate")}
                />
              )}
              {data.aggregate && (
                <small>
                  {tr("近期开销", "Recent timings")} · {data.aggregate.samples}{" "}
                  {tr("次核查", "checks")} ·{" "}
                  {Object.entries(data.aggregate.average_ms)
                    .map(([k, v]) => k + " " + v + "ms")
                    .join(" · ")}
                </small>
              )}
            </>
          )}
          {data.enabled && data.verified && (
            <fieldset disabled={locked}>
              <legend>
                {tr(
                  "只发送勾选的已提交原句",
                  "Send selected saved sentences only",
                )}
              </legend>
              {data.lines.map((text, i) => (
                <label style={{ display: "block" }} key={i}>
                  <input
                    type="checkbox"
                    checked={lines.includes(i + 1)}
                    onChange={(e) => {
                      result(undefined);
                      select(
                        e.target.checked
                          ? [...lines, i + 1].sort((a, b) => a - b)
                          : lines.filter((n) => n !== i + 1),
                      );
                    }}
                  />{" "}
                  {i + 1}. {text}
                </label>
              ))}
              <label>
                <input
                  type="checkbox"
                  checked={tool}
                  onChange={(e) => grant(e.target.checked)}
                />
                {tr(
                  "授权本任务只读核对所选原句一次，五分钟内有效",
                  "Allow one read of these lines for this task within five minutes",
                )}
              </label>
              <label>
                <input
                  type="checkbox"
                  checked={force}
                  onChange={(e) => setForce(e.target.checked)}
                />
                {tr("跳过短期缓存", "Bypass temporary cache")}
              </label>
              <div className={styles.tools}>
                <button
                  type="button"
                  disabled={!lines.length}
                  onClick={() => run("preview")}
                >
                  {tr("预估选段容量", "Estimate selection")}
                </button>
                <button
                  type="button"
                  disabled={!lines.length || !output?.manifest?.budget.fits}
                  onClick={() => run("queue")}
                >
                  {tr("加入本机队列", "Queue locally")}
                </button>
              </div>
              {budget && (
                <p>
                  {tr(
                    "UTF-8 保守上限 · 输入、指令、模板、输出",
                    "UTF-8 upper bound · input, instructions, template, output",
                  )}{" "}
                  {budget.input} + {budget.instructions} + {budget.template} +{" "}
                  {budget.output} / {budget.capacity} · {tr("超出", "Excess")}{" "}
                  {budget.excess}
                </p>
              )}
            </fieldset>
          )}
          {data.queue.map((j) => (
            <div key={j.id} className={styles.tools}>
              <span>
                {j.state} · {tr("位置", "Position")} {j.position} ·{" "}
                {j.wait_seconds?.join("–")} s · {tr("句号序列", "Lines")}{" "}
                {j.selected.join(", ")}
              </span>
              <button
                type="button"
                disabled={locked || j.state !== "queued"}
                onClick={() => run("run", j.id)}
              >
                {tr("执行本次核查", "Run this check")}
              </button>
              <button
                type="button"
                disabled={!!pending && pending !== "run"}
                onClick={() => run("cancel", j.id)}
              >
                {tr("取消该任务", "Cancel task")}
              </button>
            </div>
          ))}
          <div role="status">
            {pending
              ? tr("正在核对…", "Checking…")
              : output?.reason || output?.metrics?.reason || output?.state}
            {output?.metrics?.cache &&
              tr(" · 已复用短期结果", " · Reused recent result")}
            {output?.matches?.map((m) => (
              <p key={m.line + m.topic}>
                {m.line} · {m.topic} · {m.rule ? tr("规则", "Rules") : ""}{" "}
                {m.model ? tr("本机模型", "Local model") : ""}
              </p>
            ))}
          </div>
          {data.previous.length > 0 && (
            <small>
              {tr("本人最近记录", "Your recent checks")} ·{" "}
              {data.previous
                .map((j) => j.state + " " + (j.metrics?.total_ms ?? 0) + "ms")
                .join(" / ")}
            </small>
          )}
        </>
      )}
    </section>
  );
}
