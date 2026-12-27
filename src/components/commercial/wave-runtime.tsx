"use client";
import { useEffect, useEffectEvent, useRef, useState } from "react";
import { CommercialApiError, commercialRequest } from "@/lib/api/commercial";
import { projectPath, sendJSON } from "@/lib/api/commercial-project";
import type { ReviewProps } from "./wave-lab";
import { buttonClass, canReview, secondaryClass } from "./ui";
import { CommercialIcon } from "./icons";
import { BudgetPanel, type Lot } from "./wave-runtime-budget";
import styles from "./wave-lab.module.css";

type Metrics = {
  elapsed_ms: number;
  exact: number;
  answered: number;
  samples: number;
  unavailable: number;
  critical_misses: number;
};
type Observation = {
  kind: string;
  runtime: string;
  state: string;
  reason?: string;
  pin?: string;
  token: string;
  at: string;
  baseline: Metrics;
  model: Metrics | null;
  total_ms: number;
  input_upper_bound: number;
};
type History = {
  revision: number;
  profile: string;
  history: Observation[];
  can_rollback: boolean;
};
type Overview = {
  lots: Lot[];
  owner: boolean;
  capacity: number;
  runtimes: string[];
  status: History;
};
type Profile = {
  reason: string;
  ready: boolean;
  capacity: number;
  required_mib?: number;
  available_mib?: number;
  max_context?: number;
  format?: string;
};
type Run = { status: History; state: string; record?: Observation };
const reasons: Record<string, [string, string]> = {
  done: ["已完成", "Complete"],
  running: ["同一任务运行中", "Already running"],
  replayed: ["已复用上次记录", "Replayed saved result"],
  fallback: ["回退本地规则", "Native rules retained"],
  busy: ["推理席已占用，请先使用原生规则", "Model busy. Use native rules."],
  restored: ["已恢复试验配置", "Trial profile restored"],
  ready: ["预检通过", "Ready"],
  disabled: ["未配置已固定版本的模型", "No pinned model"],
  invalid: ["模型信息异常", "Invalid metadata"],
  unavailable: ["模型不可用", "Model unavailable"],
  budget: ["上下文不足", "Context too short"],
  low_memory: ["可用内存不足", "Low memory"],
  not_verified: ["未通过身份与输出复核", "Could not verify identity or output"],
  timeout: ["预检超时", "Timeout"],
  model_changed: ["模型已变更", "Model changed"],
  mismatch: ["题目未全部命中", "Not all cases matched"],
  verified: ["八题全部命中", "All eight cases matched"],
};
const message = (code: string, en: boolean) =>
  reasons[code]?.[en ? 1 : 0] ?? (en ? "Review required" : "请人工核查");

function Report({ item, en }: { item: Observation; en: boolean }) {
  const line = (label: string, m: Metrics) => (
    <p>
      <b>{label}</b> · {m.exact}/{m.samples} · {m.answered} · {m.unavailable} ·{" "}
      {m.critical_misses} · {m.elapsed_ms} ms
    </p>
  );
  return (
    <div className={styles.card}>
      <h3>
        {message(item.state, en)}{" "}
        {item.reason && " · " + message(item.reason, en)}
      </h3>
      <small>
        {en
          ? "Exact / total · answered · unavailable · critical omissions · elapsed"
          : "全对 / 总数 · 有效应答 · 无可用结果 · 关键漏项 · 耗时"}
      </small>
      {line(en ? "Native rules" : "原生规则", item.baseline)}
      {item.model && line(item.runtime, item.model)}
      <small>
        {en ? "Input upper bound" : "输入上界"} {item.input_upper_bound} B ·{" "}
        {en ? "Total" : "总计"} {item.total_ms} ms
      </small>
    </div>
  );
}

export function WaveRuntime(props: ReviewProps) {
  if (
    !canReview(props.space.role) ||
    props.opportunity.space_id !== props.space.space_id
  )
    return (
      <p role="status">
        {props.language === "en"
          ? "Project review access required."
          : "需具备本项目审阅权限。"}
      </p>
    );
  return (
    <RuntimeDesk
      key={JSON.stringify([
        props.userId,
        props.token,
        props.space.space_id,
        props.space.role,
        props.opportunity.id,
        props.opportunity.revision,
      ])}
      {...props}
    />
  );
}
function RuntimeDesk(props: ReviewProps) {
  const en = props.language === "en";
  const [overview, setOverview] = useState<Overview | null>(null);
  const [status, setStatus] = useState<Run | null>(null);
  const [profile, setProfile] = useState<Profile | null>(null);
  const [runtime, setRuntime] = useState("ollama");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(0);
  const [epoch, setEpoch] = useState(0);
  const [retry, setRetry] = useState<Record<string, unknown> | null>(null);
  const pending = useRef<AbortController | null>(null);
  async function request<T>(body: Record<string, unknown>) {
    pending.current?.abort();
    const call = new AbortController();
    pending.current = call;
    setBusy(true);
    setError(0);
    try {
      const res = await commercialRequest<T>(
        projectPath(props.opportunity.id) + "/review-lab/runtime",
        props.token,
        { ...sendJSON(body), signal: call.signal },
      );
      return call.signal.aborted ? null : res;
    } catch (err) {
      if (call.signal.aborted) return null;
      const code = err instanceof CommercialApiError ? err.status : 500;
      setError(code);
      if (code !== 422 && code < 500) {
        setOverview(null);
        setStatus(null);
        setProfile(null);
        setRetry(null);
      }
      if (code >= 500 && body.request_key) setRetry(body);
      if (code === 401) props.onExpired();
      if (code === 403) props.onForbidden();
      return null;
    } finally {
      if (!call.signal.aborted) setBusy(false);
    }
  }
  async function load() {
    setStatus(null);
    setProfile(null);
    setRetry(null);
    const view = await request<Overview>({});
    setOverview(view);
    if (view) setRuntime(view.runtimes[0] ?? "ollama");
    setEpoch((e) => e + 1);
  }
  const init = useEffectEvent(() => {
    void load();
  });
  useEffect(() => {
    init();
    return () => pending.current?.abort();
  }, []);
  async function submit(action: string, repeat?: Record<string, unknown>) {
    if (!overview) return;
    setStatus(null);
    setRetry(null);
    if (action === "probe") {
      setProfile(await request<Profile>({ action, runtime }));
      return;
    }
    const body = repeat ?? {
      action,
      runtime,
      revision: overview.status.revision,
      request_key: crypto.randomUUID(),
    };
    const result = await request<Run>(body);
    if (!result) return;
    if (["busy", "running"].includes(result.state)) setRetry(body);
    setStatus(result);
    setOverview({ ...overview, status: result.status });
  }
  return (
    <section className={styles.panel}>
      <div className={styles.line}>
        <h2>{en ? "Local inference checks" : "本地推理预检"}</h2>
        <button
          type="button"
          disabled={busy}
          className={secondaryClass}
          onClick={() => void load()}
        >
          <CommercialIcon name="refresh" size={16} />
          {en ? "Refresh" : "刷新"}
        </button>
      </div>
      <p className={styles.muted}>
        {en
          ? "The model receives eight built-in synthetic sentences only. Project text stays out of inference and metrics. No approvals or changes to deployment."
          : "模型仅接收内置的 8 条合成语句。项目正文不进模型或指标日志。不执行审批，不修改部署配置。"}
      </p>
      {busy && <p role="status">{en ? "Checking…" : "正在核对…"}</p>}
      {!!error && (
        <p role="alert" className={styles.warn}>
          {error === 422
            ? en
              ? "Check the amounts and limits."
              : "请核对金额与预算上限。"
            : en
              ? "Connection or scope changed. Retry or refresh."
              : "连接或可见范围发生变化，请重试或刷新。"}
        </p>
      )}
      {retry && (
        <button
          type="button"
          disabled={busy}
          className={secondaryClass}
          onClick={() => void submit(String(retry.action), retry)}
        >
          {en ? "Retry original request" : "使用原请求重试"}
        </button>
      )}
      {overview && (
        <>
          <div className={styles.line}>
            <p>
              {en ? "Trial profile" : "试验配置"} ·{" "}
              {overview.status.profile === "native_rules"
                ? en
                  ? "Native rules"
                  : "原生规则"
                : overview.status.profile.slice(0, 12)}
            </p>
            <button
              type="button"
              className={secondaryClass}
              disabled={busy}
              onClick={() => void submit("baseline")}
            >
              {en ? "Run rules baseline" : "运行规则基线"}
            </button>
          </div>
          {overview.owner ? (
            <div className={styles.card}>
              <label>
                {en ? "Pinned local runtime" : "已固定版本的本地推理服务"}
                <select
                  value={runtime}
                  disabled={busy || !overview.runtimes.length}
                  onChange={(e) => {
                    setRuntime(e.target.value);
                    setProfile(null);
                    setStatus(null);
                  }}
                >
                  {!overview.runtimes.length && (
                    <option value="ollama">{message("disabled", en)}</option>
                  )}
                  {overview.runtimes.map((r) => (
                    <option key={r} value={r}>
                      {r}
                    </option>
                  ))}
                </select>
              </label>
              <div className={styles.actions}>
                <button
                  type="button"
                  className={secondaryClass}
                  disabled={busy}
                  onClick={() => void submit("probe")}
                >
                  {en ? "Check readiness" : "预检环境"}
                </button>
                <button
                  type="button"
                  className={buttonClass}
                  disabled={busy || !profile?.ready || !!retry}
                  onClick={() => void submit("compare")}
                >
                  {en ? "Compare eight cases" : "对照八道合成题"}
                </button>
                {overview.status.can_rollback && (
                  <button
                    type="button"
                    className={secondaryClass}
                    disabled={busy || !!retry}
                    onClick={() => void submit("rollback")}
                  >
                    {en ? "Restore previous trial" : "恢复上一试验配置"}
                  </button>
                )}
              </div>
              {profile && (
                <div role="status">
                  <p>
                    {message(profile.reason, en)} · {profile.format ?? "—"} ·{" "}
                    {en ? "Context" : "上下文"} {profile.capacity} /{" "}
                    {profile.max_context ?? "—"}
                  </p>
                  <p>
                    {en ? "Required / available memory" : "所需 / 可用内存"} ·{" "}
                    {profile.required_mib ?? "—"} /{" "}
                    {profile.available_mib ?? "—"} MiB
                  </p>
                </div>
              )}
            </div>
          ) : (
            <small>
              {en
                ? "Only the space owner can run a model check."
                : "仅空间负责人可进行模型预检。"}
            </small>
          )}
          {status && (
            <div role="status">
              {status.record ? (
                <>
                  <p>{message(status.state, en)}</p>
                  <Report item={status.record} en={en} />
                </>
              ) : (
                message(status.state, en)
              )}
            </div>
          )}
          {!!overview.status.history.length && (
            <details>
              <summary>
                {en ? "Recent measurements" : "最近试验记录"} ·{" "}
                {overview.status.history.length}
              </summary>
              {overview.status.history.map((item) => (
                <details key={item.token} className={styles.item}>
                  <summary>
                    {new Date(item.at).toLocaleString(en ? "en" : "zh")} ·{" "}
                    {item.kind === "baseline"
                      ? en
                        ? "Rules"
                        : "规则"
                      : item.runtime}{" "}
                    · {item.token.slice(0, 8)}
                  </summary>
                  <Report item={item} en={en} />
                </details>
              ))}
            </details>
          )}
          <BudgetPanel
            key={epoch}
            en={en}
            lots={overview.lots}
            capacity={overview.capacity}
            run={request}
            busy={busy}
          />
        </>
      )}
    </section>
  );
}
