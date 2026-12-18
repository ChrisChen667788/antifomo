"use client";
import { RadarFollowup } from "./r19-radar";
import { PublicNoticePreview } from "./r18-fts";
import { TrackScreening } from "./r17-screening";
import { SectorRules } from "./sector-rules";
import { useEffect, useState } from "react";
import { TrackReasons, type ExplainedCandidate } from "./track-reasons";
import { commercialRequest } from "@/lib/api/commercial";
import type { IntelligenceSource } from "@/lib/api/intelligence";
import { formatTime, type IntelligenceProps } from "./source-panels";
import { Disclosure, useAuthorizedRead, post } from "./r8-radar-ui";
import { useCommercialAction, useIdempotency } from "./use-commercial-action";
import {
  buttonClass,
  secondaryClass,
  fieldClass,
  canEdit,
  Field,
  Notice,
  lines,
  WorkStatus,
} from "./ui";
import { SafeSourceLink } from "./source-link";

type Config = {
  name: string;
  terms: string[];
  stages?: string[];
  aliases: string[];
  regions: string[];
  exclude_terms: string[];
  title_exclusions?: string[];
  synonym_groups?: string[];
  subject_exclusions?: string[];
  implementation_exclusions?: string[];
  buyer_exclusions?: string[];
  source_ids: string[];
  index_domains: string[];
  max_queries: number;
  interval_minutes: number;
  timezone: string;
  enabled: boolean;
  schedule_enabled: boolean;
};
type Track = {
  id: string;
  revision: number;
  data: Config;
  next_due_at?: string | null;
};
type Candidate = ExplainedCandidate & {
  candidate_key: string;
  title: string;
  url: string;
  stage: string;
  disposition: string;
  run_disposition?: string;
  source_id?: string;
  first_seen_at?: string;
  term_locations?: {term: string; fields: string[]}[];
  stage_basis?: string;
  purchaser?: string;
  related_changes?: { signal_id: string; revision_id: string; stage: string }[];
  reason: string;
  fit_reason: string;
  matched_terms: string[];
  signal_id?: string;
  project_id?: string;
  package_id?: string;
  deadline?: string;
  evidence: {
    level: string;
    quote: string;
    deadline_quote?: string;
    fit_quote?: string;
  };
  related_urls?: string[];
};
type Receipt = {
  source_id: string;
  name: string;
  status: string;
  captured: number;
  attachment_count?: number;
  attachment_network_bytes?: number;
  cached_documents?: number;
  cached_at?: string;
  coverage_reason?: string;
  observed_at?: string;
  elapsed_ms?: number;
  error_code?: string;
  cursor?: { pending?: unknown[] } | null;
  review?: { url: string; error_code: string; at?: string }[];
};
type Query = {
  domain: string;
  query: string;
  status: string;
  count: number;
  elapsed_ms?: number;
  attempts?: {
    provider: string;
    status: string;
    error?: string;
    http_status?: number;
  }[];
};
type Run = {
  track_revision?: number;
  frozen_config?: Config | null;
  id: string;
  status: string;
  created_at?: string;
  started_at?: string;
  queries: Query[];
  candidates: Candidate[];
  sources: Receipt[];
  skipped_domains?: string[];
  errors?: string[];
  coverage?: string;
  error_code?: string;
};
const stages: Record<string, string> = {
  termination: "终止",
  correction: "更正",
  result: "采购结果",
  intention: "采购意向",
  invitation: "采购公告",
  policy: "政策",
  unknown: "阶段待核",
};
const dispositions: Record<string, string> = {
  priority_review: "优先研判",
  review_change: "核对变更",
  track_intention: "跟踪意向",
  verify_deadline: "核实截止",
  verify_source: "核实原文",
  manual_review: "人工研判",
  policy_watch: "跟踪政策",
  market_intelligence: "市场情报",
  archived: "已归档",
};
const matchFields: Record<string, string> = {
  purchaser: "采购人名称", subject: "采购标的", title: "公告标题", body: "正文",
};
const outcomes: Record<string, string> = {
  unavailable: "不可访问",
  empty: "本次无新文",
  success: "成功",
  reconcile_required: "待核对",
  queued: "已排队",
  pending: "待执行",
  running: "执行中",
  succeeded: "成功",
  ok: "成功",
  completed: "已完成",
  partial: "部分完成",
  no_results: "无结果",
  failed: "失败",
  timeout: "超时",
  skipped: "未扫描",
  cancelled: "已取消",
  interrupted: "已中断",
};
const wordFields = [
  ["terms", "赛道关键词"],
  ["aliases", "同义词"],
  ["synonym_groups", "同义词组（示例：数字化=数智化|数字转型）"],
  ["buyer_exclusions", "采购人排除词"],
  ["subject_exclusions", "标的排除词"],
  ["implementation_exclusions", "实施要求排除词"],
  ["regions", "地区"],
  ["exclude_terms", "排除词"],
  ["title_exclusions", "仅在公告标题中排除"],
  ["index_domains", "公开索引域名"],
] as const;
const fresh: Config = {
  name: "",
  terms: [],
  aliases: [],
  regions: [],
  exclude_terms: [],
  source_ids: [],
  index_domains: [],
  max_queries: 4,
  interval_minutes: 1440,
  timezone: "Asia/Shanghai",
  enabled: true,
  schedule_enabled: false,
};
const pending = (status: string) =>
  ["queued", "pending", "running"].includes(status);
const enc = encodeURIComponent;

export function TrackMonitor(
  props: IntelligenceProps & {
    openSignal: (id: string) => void;
    openWork: (id: string) => void;
  },
) {
  const base = `/api/commercial/spaces/${enc(props.space.space_id)}/tracks`;
  const list = useAuthorizedRead<{ items: Track[] }>(base, props.token, props);
  const [selected, setSelected] = useState("");
  const [screening, setScreening] = useState(false);
  const [followup, setFollowup] = useState(false);
  const [publicPreview, setPublicPreview] = useState(false);
  const [editing, setEditing] = useState<"new" | "edit" | null>(null);
  const current =
    list.data?.items.find((t) => t.id === selected) ?? list.data?.items[0];
  const editor = canEdit(props.space.role);
  if (followup) return (
    <section className="af-monitor" aria-label="赛道监测">
      <RadarFollowup key={props.space.space_id} {...props} base={base} close={() => setFollowup(false)} />
    </section>
  );
  if (publicPreview && editor) return (
    <section className="af-monitor" aria-label="赛道监测">
      <PublicNoticePreview key={props.space.space_id} close={() => setPublicPreview(false)} />
    </section>
  );
  if (screening && list.data?.items.length) {
    return (
      <section className="af-monitor" aria-label="赛道监测">
        <TrackScreening
          key={props.space.space_id}
          {...props}
          base={base}
          tracks={list.data.items}
          initial={current?.id}
          close={() => setScreening(false)}
        />
      </section>
    );
  }
  return (
    <section className="af-monitor" aria-label="赛道监测">
      <header className="af-monitor-header">
        <div>
          <h2>赛道监测</h2>
          <p>按行业关键词查找项目，从检索摘要追到公告原文。</p>
        </div>
        <div className="af-monitor-actions">
          {!editing && (
            <button className={secondaryClass} onClick={() => setFollowup(true)}>
              采购跟进
            </button>
          )}
          {!editing && editor && (
            <button className={secondaryClass} onClick={() => setPublicPreview(true)}>
              英国公告预检
            </button>
          )}
          {!editing && !!list.data?.items.length && (
            <button className={secondaryClass} onClick={() => setScreening(true)}>
              跨订阅核读
            </button>
          )}
          {editor && (
            <button className={buttonClass} onClick={() => setEditing("new")}>
              新建订阅
            </button>
          )}
        </div>
      </header>
      <Notice error={list.error} />
      {list.error && (
        <button className={secondaryClass} onClick={() => void list.reload()}>
          重试读取订阅
        </button>
      )}
      {list.data && (
        <div className="af-monitor-layout">
          <aside className="af-monitor-card">
            <h3>
              团队订阅 <small>{list.data.items.length}</small>
            </h3>
            {list.data.items.map((t) => (
              <button
                key={t.id}
                className="af-monitor-item"
                aria-pressed={editing !== "new" && current?.id === t.id}
                onClick={() => {
                  setSelected(t.id);
                  setEditing(null);
                }}
              >
                <strong>{t.data.name}</strong>
                <small>
                  {t.data.enabled
                    ? t.data.schedule_enabled
                      ? "定时监测"
                      : "手动运行"
                    : "已暂停"}{" "}
                  · {t.data.terms.join(" / ")}
                </small>
              </button>
            ))}
            {!list.data.items.length && (
              <p className="af-monitor-empty">尚未建立赛道订阅。</p>
            )}
          </aside>
          {editing && editor ? (
            <TrackForm
              key={editing === "new" ? "new" : current?.id}
              {...props}
              base={base}
              track={editing === "edit" ? current : undefined}
              onCancel={() => setEditing(null)}
              onSave={async (id) => {
                setSelected(id);
                setEditing(null);
                await list.reload();
              }}
            />
          ) : current ? (
            <TrackResults
              key={current.id}
              {...props}
              track={current}
              base={base}
              onEdit={() => setEditing("edit")}
            />
          ) : (
            <div className="af-monitor-card">
              <p className="af-monitor-empty">
                {editor
                  ? "新建订阅后可立即试搜并核对各渠道的回执。"
                  : "团队建立订阅后，可在此查看结果。"}
              </p>
            </div>
          )}
        </div>
      )}
    </section>
  );
}

function TrackForm(
  props: IntelligenceProps & {
    base: string;
    track?: Track;
    onCancel: () => void;
    onSave: (id: string) => Promise<void>;
  },
) {
  const start = props.track?.data ?? fresh;
  const [config, setConfig] = useState<Config>(start);
  const [words, setWords] = useState(() =>
    Object.fromEntries(wordFields.map(([k]) => [k, (start[k] ?? []).join("，")])),
  );
  const [sources, setSources] = useState<IntelligenceSource[]>([]);
  const body = useCommercialAction(props);
  const getKey = useIdempotency();
  const { api, token, space } = props;
  const { perform } = body;
  useEffect(() => {
    let alive = true;
    void perform(() => api.sources(token, space.space_id)).then((r) => {
      if (alive && r)
        setSources(
          r.value.filter(
            (s) =>
              s.status === "active" &&
              !s.access_revoked &&
              s.config.audience === "space" &&
              s.config.collection_method !== "authorized_import",
          ),
        );
    });
    return () => {
      alive = false;
    };
  }, [api, token, space.space_id, perform]);
  return (
    <form
      className="af-monitor-card af-monitor-pad"
      onSubmit={async (e) => {
        e.preventDefault();
        const fields = Object.fromEntries(
          wordFields.map(([k]) => [k, [...new Set(lines(words[k]))]]),
        );
        const payload = {
          ...config,
          name: config.name.trim(),
          ...fields,
          ...(props.track ? { expected_revision: props.track.revision } : {}),
        };
        if (!fields.terms.length || !config.name.trim()) {
          body.setError("请填写订阅名称和至少一个赛道关键词。");
          return;
        }
        if (!config.source_ids.length && !fields.index_domains.length) {
          body.setError("请选择登记栏目或填写公开索引域名。");
          return;
        }
        const result = await perform(() =>
          commercialRequest<Track>(
            props.track ? `${props.base}/${enc(props.track.id)}` : props.base,
            token,
            {
              method: props.track ? "PUT" : "POST",
              body: JSON.stringify({
                ...payload,
                idempotency_key: getKey([props.track?.id, payload]),
              }),
            },
          ),
        );
        if (result) await props.onSave(result.value.id);
      }}
    >
      <h3>{props.track ? "编辑订阅" : "新建赛道订阅"}</h3>
      <SectorRules words={words} change={setWords}/>
      <Field label="订阅名称">
        <input
          className={fieldClass}
          required
          maxLength={120}
          value={config.name}
          onChange={(e) => setConfig({ ...config, name: e.target.value })}
        />
      </Field>
      <div className="af-monitor-fields">
        {wordFields.map(([key, label]) => (
          <Field key={key} label={label}>
            <input
              required={key === "terms"}
              className={fieldClass}
              value={words[key]}
              placeholder={
                key === "index_domains"
                  ? "例如 ccgp.gov.cn"
                  : key === "terms"
                    ? "多个词用逗号分隔"
                    : undefined
              }
              onChange={(e) => setWords({ ...words, [key]: e.target.value })}
            />
          </Field>
        ))}
        <Field label="单次查询预算">
          <input
            className={fieldClass}
            type="number"
            min={1}
            max={12}
            required
            value={config.max_queries}
            onChange={(e) =>
              setConfig({ ...config, max_queries: e.target.valueAsNumber || 0 })
            }
          />
        </Field>
      </div>
      <fieldset>
        <legend>关注阶段</legend>
        <p>未选时覆盖全部公告阶段。</p>
        {Object.entries(stages).map(([key, label]) => (
          <label className="af-monitor-check" key={key}>
            <input
              type="checkbox"
              checked={(config.stages ?? []).includes(key)}
              onChange={(e) =>
                setConfig({
                  ...config,
                  stages: e.target.checked
                    ? [...(config.stages ?? []), key]
                    : (config.stages ?? []).filter((x) => x !== key),
                })
              }
            />
            {label}
          </label>
        ))}
      </fieldset>
      <fieldset>
        <legend>登记栏目</legend>
        {sources.length ? (
          sources.map((s) => (
            <label className="af-monitor-check" key={s.id}>
              <input
                type="checkbox"
                checked={config.source_ids.includes(s.id)}
                onChange={(e) =>
                  setConfig({
                    ...config,
                    source_ids: e.target.checked
                      ? [...config.source_ids, s.id]
                      : config.source_ids.filter((v) => v !== s.id),
                  })
                }
              />
              {s.name}
            </label>
          ))
        ) : (
          <p>暂无可选栏目，可填写公开索引域名查询摘要。</p>
        )}
      </fieldset>
      <div className="af-monitor-fields">
        <Field label="采集间隔（分钟）">
          <input
            className={fieldClass}
            type="number"
            required
            min={5}
            max={10080}
            value={config.interval_minutes}
            onChange={(e) =>
              setConfig({
                ...config,
                interval_minutes: e.target.valueAsNumber || 0,
              })
            }
          />
        </Field>
        <Field label="时区">
          <input
            className={fieldClass}
            required
            value={config.timezone}
            onChange={(e) => setConfig({ ...config, timezone: e.target.value })}
          />
        </Field>
      </div>
      <div className="af-monitor-actions">
        <label className="af-monitor-check">
          <input
            type="checkbox"
            checked={config.enabled}
            onChange={(e) =>
              setConfig({ ...config, enabled: e.target.checked })
            }
          />
          启用订阅
        </label>
        <label className="af-monitor-check">
          <input
            type="checkbox"
            checked={config.schedule_enabled}
            onChange={(e) =>
              setConfig({ ...config, schedule_enabled: e.target.checked })
            }
          />
          定时监测
        </label>
      </div>
      <Notice error={body.error} />
      <div className="af-monitor-actions">
        <button type="submit" className={buttonClass} disabled={body.busy}>
          保存订阅
        </button>
        <button
          type="button"
          className={secondaryClass}
          onClick={props.onCancel}
        >
          取消
        </button>
      </div>
    </form>
  );
}

function TrackResults(
  props: IntelligenceProps & {
    base: string;
    track: Track;
    onEdit: () => void;
    openSignal: (id: string) => void;
    openWork: (id: string) => void;
  },
) {
  const { track, token } = props;
  const path = `${props.base}/${enc(track.id)}/runs`;
  const runs = useAuthorizedRead<{ items: Run[] }>(path, token, props);
  const command = useCommercialAction(props);
  const getKey = useIdempotency();
  const [attempt, setAttempt] = useState(0);
  const [chosen, setChosen] = useState("");
  const active = runs.data?.items.some((r) => pending(r.status));
  const { reload } = runs;
  useEffect(() => {
    if (!active) return;
    const timer = setTimeout(() => void reload(), 2500);
    return () => clearTimeout(timer);
  }, [active, reload, runs.data]);
  const run =
    runs.data?.items.find((r) => r.id === chosen) ?? runs.data?.items[0];
  return (
    <article className="af-monitor-card af-monitor-pad">
      <header className="af-monitor-header">
        <div>
          <h3>{track.data.name}</h3>
          <p>
            {track.data.terms.join(" / ")} ·{" "}
            {track.data.regions.join(" / ") || "全部地区"}
          </p>
        </div>
        <div className="af-monitor-actions">
          {canEdit(props.space.role) && (
            <>
              <button className={secondaryClass} onClick={props.onEdit}>
                编辑订阅
              </button>
              <button
                className={buttonClass}
                disabled={
                  command.busy || active || !track.data.enabled || !runs.data
                }
                onClick={async () => {
                  const r = await command.perform(() =>
                    post<Run>(path, token, {
                      idempotency_key: getKey([track.id, attempt]),
                    }),
                  );
                  if (r) {
                    setAttempt((n) => n + 1);
                    setChosen(r.value.id);
                    await reload();
                  }
                }}
              >
                立即试搜
              </button>
            </>
          )}
        </div>
      </header>
      <p>
        {track.data.enabled
          ? track.data.schedule_enabled
            ? `每 ${track.data.interval_minutes} 分钟 · ${track.data.timezone}`
            : "按需手动运行"
          : "订阅已暂停"}
        {track.next_due_at && ` · 下次 ${formatTime(track.next_due_at)}`}
      </p>
      <TrackHealth
        {...props}
        path={props.base + "/" + enc(track.id) + "/health"}
      />
      <Notice error={command.error || runs.error} />
      <div className="af-monitor-actions">
        {!!runs.data?.items.length && (
          <Field label="监测记录">
            <select
              className={fieldClass}
              value={run?.id}
              onChange={(e) => setChosen(e.target.value)}
            >
              {runs.data.items.map((r) => (
                <option key={r.id} value={r.id}>
                  {formatTime(r.created_at ?? r.started_at)} ·{" "}
                  {outcomes[r.status] ?? r.status}
                </option>
              ))}
            </select>
          </Field>
        )}
        <button
          className={secondaryClass}
          disabled={runs.busy}
          onClick={() => void reload()}
        >
          刷新记录
        </button>
      </div>
      {run ? (
        <RunDetails
          auth={props}
          run={run}
          openSignal={props.openSignal}
          openWork={props.openWork}
        />
      ) : (
        <p role="status">
          {runs.data ? "暂无监测记录。" : "正在读取监测记录…"}
        </p>
      )}
    </article>
  );
}

const candidateGroups = {
  all: "全部候选",
  needs_review: "全部待核事项",
  verify_source: "待核原文",
  track_intention: "跟踪意向",
  priority_review: "优先核查",
  policy_watch: "政策跟踪",
  market_intelligence: "市场情报",
  review_change: "审阅变更",
  manual_review: "人工研判",
  verify_deadline: "核实截止",
  archived: "已归档",
};
export function RunDetails({
  auth,
  run,
  openSignal,
  openWork,
}: {
  auth?: IntelligenceProps;
  run: Run;
  openSignal: (id: string) => void;
  openWork: (id: string) => void;
}) {
  const [group, setGroup] = useState("all");
  const candidates = run.candidates ?? [];
  const inGroup = (candidate: Candidate, key: string) => key === "all" ||
    (key === "needs_review"
      ? ["verify_source", "manual_review", "verify_deadline", "review_change", "priority_review"].includes(candidate.disposition)
      : candidate.disposition === key);
  const visible = candidates.filter(candidate => inGroup(candidate, group));
  const channels = [...(run.sources ?? []), ...(run.queries ?? [])];
  const noneCovered =
    !candidates.length &&
    !(run.sources ?? []).some((s) => s.cached_documents) &&
    channels.length > 0 &&
    channels.every((c) => ["failed", "timeout", "skipped"].includes(c.status));
  return (
    <>
      {run.frozen_config && (
        <details className="af-monitor-record">
          <summary>当次订阅条件 · 第 {run.track_revision} 版</summary>
          <div className="af-monitor-record-body">
            <strong>{run.frozen_config.name}</strong>
            <dl className="af-monitor-facts">
              {wordFields.map(([field, label]) => (
                <div className="contents" key={field}>
                  <dt>{label}</dt>
                  <dd>{run.frozen_config?.[field]?.join(" / ") || "未指定"}</dd>
                </div>
              ))}
              <dt>关注阶段</dt>
              <dd>
                {run.frozen_config.stages
                  ?.map((s) => stages[s] ?? s)
                  .join(" / ") || "全部"}
              </dd>
              <dt>查询预算</dt>
              <dd>{run.frozen_config.max_queries} 次</dd>
            </dl>
          </div>
        </details>
      )}
      <div className="af-monitor-subhead">
        <h4>渠道回执</h4>
        <WorkStatus>
          {run.status === "succeeded"
            ? "任务已结束"
            : (outcomes[run.status] ?? run.status)}
        </WorkStatus>
      </div>
      {run.coverage === "restricted" && (
        <p role="status">来源授权已变更，当前账号无法读取此次运行的内容。</p>
      )}
      {noneCovered && (
        <p role="status">
          所有已尝试的渠道均未取得有效回执，当前结果无法判断有无商机。
        </p>
      )}
      {run.coverage === "covered" && <p>本次已覆盖所选渠道。</p>}
      {!noneCovered && run.coverage === "partial" && (
        <p>本次仅覆盖部分渠道，待续页或失败项见下表。</p>
      )}
      {run.error_code && <p role="status">运行错误　{run.error_code}</p>}
      <ul className="af-monitor-receipts">
        {(run.sources ?? []).map((s) => (
          <li key={s.source_id}>
            <strong>{s.name || "登记栏目"}</strong>
            {s.review?.map((r, i) => (
              <div key={i}>
                <strong>待补证　{r.error_code}</strong>{" "}
                <SafeSourceLink url={r.url} label="核查失败页面" />
              </div>
            ))}
            <span>
              {outcomes[s.status] ?? s.status} · 收录 {s.captured ?? 0} 条
              {!!s.attachment_count && ` · 补证附件 ${s.attachment_count} 份`}
              {s.coverage_reason === "attachment_review" &&
                " · 正文已读，附件待补证"}
              {s.coverage_reason === "budget_window" && " · 本轮预算用尽"}
              {s.coverage_reason === "source_throttled" && " · 源站限流"}
              {s.cached_documents
                ? ` · 复用 ${s.cached_documents} 份已采原文（${formatTime(s.cached_at)}）`
                : ""}
              {s.elapsed_ms != null && ` · ${s.elapsed_ms} 毫秒`}
              {s.cursor?.pending?.length
                ? ` · 待续扫 ${s.cursor.pending.length} 页`
                : ""}
              {s.error_code && ` · ${s.error_code}`}
              {s.observed_at && " · " + formatTime(s.observed_at)}
            </span>
          </li>
        ))}
        {(run.queries ?? []).map((q, i) => (
          <li key={i}>
            <strong>{q.domain}</strong>
            <span>
              {q.query} · {outcomes[q.status] ?? q.status} · 命中 {q.count ?? 0}{" "}
              条{q.elapsed_ms != null && " · " + q.elapsed_ms + " 毫秒"}
            </span>
            {q.attempts?.map((a, i) => (
              <small key={i}>
                {a.provider} · {outcomes[a.status] ?? a.status}{" "}
                {a.http_status ?? a.error}
              </small>
            ))}
          </li>
        ))}
        {(run.skipped_domains ?? []).map((d) => (
          <li key={d}>
            <strong>{d}</strong>
            <span>预算内未扫描</span>
          </li>
        ))}
      </ul>
      <h4>
        候选项目 <small>{run.candidates?.length ?? 0}</small>
      </h4>
      {candidates.length > 0 && (
        <Field label="候选处置视图">
          <select
            className={fieldClass}
            value={group}
            onChange={(e) => setGroup(e.target.value)}
          >
            {Object.entries(candidateGroups).map(([k, label]) => (
              <option key={k} value={k}>
                {label} ·{" "}
                {candidates.filter(c => inGroup(c, k)).length}
              </option>
            ))}
          </select>
        </Field>
      )}
      {candidates.length > 0 && !visible.length && (
        <p>当前处置视图没有候选。</p>
      )}
      {!noneCovered &&
        !run.candidates?.length &&
        run.coverage !== "restricted" && (
          <p role="status">
            {pending(run.status)
              ? "正在监测，结果会自动更新。"
              : "本次未返回候选，请查看各渠道回执。"}
          </p>
        )}
      {visible.map((c) => (
        <details className="af-monitor-record" key={c.candidate_key}>
          <summary>
            <strong>{c.title}</strong>
            <small>
              {stages[c.stage] ?? c.stage} ·{" "}
              {dispositions[c.disposition] ?? c.disposition}
            </small>
          </summary>
          <div className="af-monitor-record-body">
            {c.run_disposition && c.run_disposition !== c.disposition && (
              <p>
                监测当时为「
                {dispositions[c.run_disposition] ?? c.run_disposition}
                」，当前为「{dispositions[c.disposition] ?? c.disposition}」。
              </p>
            )}
            <p>{c.reason}</p>
            {c.stage_basis && <p>类型依据　{c.stage_basis}</p>}
            {c.fit_reason && c.fit_reason !== c.reason && <p>{c.fit_reason}</p>}
            {auth && c.rules_revision && <TrackReasons auth={auth} item={c} openWork={openWork}/>}
            <dl className="af-monitor-facts">
              <dt>命中词</dt>
              <dd>{c.term_locations?.length
                ? c.term_locations.map(item => item.term + "（" + (item.fields.map(f => matchFields[f] ?? f).join("、") || "待核") + "）").join(" / ")
                : c.matched_terms.join(" / ")}</dd>
              <dt>采购人</dt><dd>{c.purchaser || "待核"}</dd>
              <dt>首次发现</dt><dd>{c.first_seen_at ? formatTime(c.first_seen_at) : "待核"}</dd>
              <dt>该栏目待扫</dt><dd>{(() => {
                const channel = (run.sources ?? []).find(source => source.source_id === c.source_id);
                if (!channel) return "本次未确认";
                const pending = channel.cursor?.pending?.length;
                return pending != null || channel.status === "succeeded"
                  ? (pending ?? 0) + " 条已排队链接"
                  : "未取得完整回执";
              })()}</dd>
              <dt>项目 / 包号</dt>
              <dd>
                {c.project_id || "待核"} / {c.package_id || "待核"}
              </dd>
              <dt>响应截止</dt>
              <dd>{c.deadline || "待核"}</dd>
            </dl>
            <strong>
              {c.evidence.level === "source" ? "公告原文" : "搜索摘要"}
            </strong>
            <blockquote>{c.evidence.quote}</blockquote>
            {c.evidence.fit_quote && <p>标的依据　{c.evidence.fit_quote}</p>}
            {c.evidence.deadline_quote && (
              <p>截止依据　{c.evidence.deadline_quote}</p>
            )}
            <div className="af-monitor-actions">
              <SafeSourceLink url={c.url} />
              {c.signal_id && (
                <>
                  <button
                    className={secondaryClass}
                    onClick={() => openSignal(c.signal_id!)}
                  >
                    查看收件箱证据
                  </button>
                  <button
                    className={secondaryClass}
                    onClick={() => openWork(c.signal_id!)}
                  >
                    进入岗位协作
                  </button>
                </>
              )}
            </div>
            {c.related_changes?.map((change) => (
              <button
                key={change.revision_id}
                className="af-monitor-link"
                onClick={() => openWork(change.signal_id)}
              >
                查看{stages[change.stage] ?? "关联"}公告的办理记录
              </button>
            ))}
            {c.related_urls?.map((url) => (
              <SafeSourceLink url={url} key={url} label="核对相关公告" />
            ))}
          </div>
        </details>
      ))}
    </>
  );
}

type TrackHealthData = {
  last_success_at: string | null;
  outage_minutes: number | null;
  latest_run_at: string | null;
  failure_count: number;
  missed_windows?: { from: string; to: string }[];
  cross_day_discoveries?: {
    signal_id: string;
    days: number;
    published_at: string;
    first_seen_at: string;
  }[];
  window_runs?: number;
  skipped_domains: string[];
  sources: {
    source_id: string;
    name: string;
    last_success_at: string | null;
    error_code: string | null;
    next_due_at: string | null;
    status: string;
  }[];
  alerts: { signal_id: string; title: string; stage: string }[];
};
function TrackHealth(
  props: IntelligenceProps & { path: string; openWork: (id: string) => void },
) {
  return (
    <Disclosure title="来源健康与漏扫范围">
      <TrackHealthRows {...props} />
    </Disclosure>
  );
}
function TrackHealthRows(
  props: IntelligenceProps & { path: string; openWork: (id: string) => void },
) {
  const read = useAuthorizedRead<TrackHealthData>(
    props.path,
    props.token,
    props,
  );
  const d = read.data;
  return (
    <>
      <Notice error={read.error} />
      {d && (
        <>
          <p>
            最近成功{" "}
            {d.last_success_at ? formatTime(d.last_success_at) : "尚无成功记录"}{" "}
            · 距上次成功{" "}
            {d.outage_minutes == null
              ? "待首次成功"
              : d.outage_minutes + " 分钟"}{" "}
            · 失败 {d.failure_count} 次
          </p>
          {(d.skipped_domains ?? []).length > 0 && (
            <p>未扫描域名　{d.skipped_domains.join(" / ")}</p>
          )}
          <ul className="af-monitor-receipts">
            {d.sources.map((s) => (
              <li key={s.source_id}>
                <strong>{s.name}</strong>
                <span>
                  {outcomes[s.status] ?? s.status} · 最近成功{" "}
                  {s.last_success_at
                    ? formatTime(s.last_success_at)
                    : "尚无记录"}{" "}
                  · 下次可采{" "}
                  {s.next_due_at ? formatTime(s.next_due_at) : "待运行"}{" "}
                  {s.error_code}
                </span>
              </li>
            ))}
          </ul>
          {d.missed_windows?.map((w) => (
            <p key={w.from}>
              漏扫区间　{formatTime(w.from)} 至 {formatTime(w.to)}
            </p>
          ))}
          {d.cross_day_discoveries?.map((i) => (
            <button
              key={i.signal_id}
              className="af-monitor-link"
              onClick={() => props.openWork(i.signal_id)}
            >
              较发布日晚 {i.days} 天发现 · {formatTime(i.first_seen_at)}
            </button>
          ))}
          {!!d.alerts.length && <h4>跟进项目的公告变更</h4>}
          {d.alerts.map((a) => (
            <button
              className="af-monitor-link"
              key={a.signal_id}
              onClick={() => props.openWork(a.signal_id)}
            >
              {stages[a.stage] ?? a.stage} · {a.title}
            </button>
          ))}
        </>
      )}
      <button
        className={secondaryClass}
        disabled={read.busy}
        onClick={() => void read.reload()}
      >
        刷新健康记录
      </button>
    </>
  );
}
