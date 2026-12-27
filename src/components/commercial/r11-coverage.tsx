"use client";
import { RadarHint } from "./radar-navigation";
import { SectorRules } from "./sector-rules";
import { useState } from "react";
import { RuleTrial, type ManifestChoice } from "./rule-trial";
import { ResumePreview, type ResumePreviewData } from "./resume-preview";
import type { IntelligenceProps } from "./source-panels";
import { formatTime } from "./source-panels";
import { post, useAuthorizedRead } from "./r8-radar-ui";
import { useCommercialAction } from "./use-commercial-action";
import {
  buttonClass,
  canEdit,
  Field,
  fieldClass,
  lines,
  Notice,
  Panel,
  secondaryClass,
} from "./ui";
import { SafeSourceLink } from "./source-link";

type Rules = {
  synonym_groups?: string[];
  subject_exclusions?: string[];
  buyer_exclusions?: string[];
  implementation_exclusions?: string[];
  title_exclusions?: string[];
  aliases: string[];
  regions: string[];
  exclude_terms: string[];
};
type Window = {
  start: string;
  end: string;
  visible_runs: number;
  restricted: number;
  truncated: boolean;
  reached_sources: number;
  configured_readable_sources: number;
  documents: number;
  diagnoses: Record<string, number>;
};
type Stats = {
  documents: number;
  captured: number;
  distinct_candidates: number;
  incident: string;
  attempts: number;
  pending: { details: number; lists: number; total: number } | null;
  queue_observed_at: string | null;
  failure_streak: number;
  last_error: string | null;
  median_documents: number | null;
  detail_cycles: number | null;
};
type Report = {
  revision: number;
  name: string;
  current: Window;
  previous: Window;
  rules: Rules;
  terms: string[];
  can_trial: boolean;
  resume_key: string | null;
  resume?: ResumePreviewData;
  manifests?: ManifestChoice[];
  track_enabled: boolean;
  sources: {
    id: string;
    name: string;
    current: Stats;
    previous: Stats;
    backlog_delta: number | null;
    next_allowed_at: string | null;
    eligible: boolean;
    source_active: boolean;
  }[];
  domains: {
    domain: string;
    queries: number;
    empty: number;
    failed: number;
    skipped_runs: number;
  }[];
  revision_runs: {
    id: string;
    created_at: string;
    status: string;
    diagnosis: string;
    candidates: number;
  }[];
};
type Reason = {
  reason: string;
  word?: string;
  terms?: string[];
  quote?: string;
};
type Trial = {
  revision: number;
  token: string;
  as_of: string;
  sample_size: number;
  changed_rules: boolean;
  truncated: boolean;
  counts: Record<string, number>;
  cases: {
    id: string;
    url: string;
    title: string;
    source: string;
    change: string;
    before: Reason;
    after: Reason;
  }[];
};
const labels: Record<string, string> = {
  observed_zero: "已扫完，未命中",
  incomplete_zero: "范围未扫完，暂无命中",
  partial_with_matches: "部分覆盖，已有命中",
  matches: "已扫完，有命中",
  unfinished: "运行未完成",
  repeating: "连续失败",
  recovered: "已恢复",
  failed: "采集失败",
  partial: "部分完成",
  succeeded: "已读取",
  skipped: "跳过本轮",
  unobserved: "缺少回执",
  added: "新增命中",
  lost: "不再命中",
  outside: "持续未命中",
  retained: "持续命中",
  excluded: "排除词",
  excluded_title: "标题排除词",
  region: "地域不符",
  stage: "阶段不符",
  no_terms: "主题未命中",
  matched: "匹配",
};
const ruleFields: [keyof Rules, string][] = [
  ["aliases", "行业别名"],
  ["synonym_groups", "同义词组（主词=别称一|别称二）"],
  ["buyer_exclusions", "采购人排除词"],
  ["subject_exclusions", "标的排除词"],
  ["implementation_exclusions", "实施要求排除词"],
  ["exclude_terms", "排除词"],
  ["title_exclusions", "仅在公告标题中排除"],
  ["regions", "地域条件"],
];
const changeFilters = ["all", "added", "lost", "retained", "outside"];
function reason(value: Reason) {
  return [
    labels[value.reason] || value.reason,
    value.word,
    value.terms?.join("、"),
  ]
    .filter(Boolean)
    .join(" · ");
}
function Tuning({
  report,
  base,
  onSaved,
  ...props
}: IntelligenceProps & { report: Report; base: string; onSaved: () => void }) {
  const [draft, setDraft] = useState(
    () =>
      Object.fromEntries(
        ruleFields.map(([key]) => [key, (report.rules[key] ?? []).join("，")]),
      ) as Record<keyof Rules, string>,
  );
  const [preview, setPreview] = useState<Trial | null>(null);
  const [filter, setFilter] = useState("all");
  const action = useCommercialAction(props);
  const rules = Object.fromEntries(
    ruleFields.map(([key]) => [key, lines(draft[key])]),
  ) as Rules;
  async function run() {
    setPreview(null);
    const res = await action.perform(() =>
      post<Trial>(base + "/preview", props.token, rules),
    );
    if (res) setPreview(res.value);
  }
  async function adopt() {
    if (!preview) return;
    const res = await action.perform(() =>
      post<{ revision: number }>(base + "/adopt", props.token, {
        expected_revision: preview.revision,
        token: preview.token,
        as_of: preview.as_of,
        rules,
        idempotency_key: "tuning-" + preview.token,
      }),
    );
    if (res) onSaved();
  }
  return (
    <section className="cu-project-card grid gap-3 p-4">
      <h3 className="font-semibold">词表试算</h3>
      <p>
        主题词为{report.terms.join("、")}。从已授权来源最近入库的最多 80
        篇原文，比较修改前后的命中变化。
      </p>
      <SectorRules tuning words={draft} change={v=>{setDraft(v as Record<keyof Rules,string>);setPreview(null);}}/>
      <div className="grid gap-3 sm:grid-cols-3">
        {ruleFields.map(([k, label]) => (
          <Field key={k} label={label}>
            <input
              className={fieldClass}
              value={draft[k]}
              disabled={action.busy}
              onChange={(e) => {
                setDraft({ ...draft, [k]: e.target.value });
                setPreview(null);
              }}
              placeholder="多个词用逗号隔开"
            />
          </Field>
        ))}
      </div>
      <button
        className={secondaryClass}
        disabled={action.busy}
        onClick={() => void run()}
      >
        试算命中变化
      </button>
      {preview && (
        <>
          <p aria-live="polite">
            已核对 {preview.sample_size} 篇
            {preview.truncated ? "（另有原文超出样本上限）" : ""}，新增{" "}
            {preview.counts.added || 0} 篇，减少 {preview.counts.lost || 0} 篇。
          </p>
          <Field label="试算明细">
            <select
              className={fieldClass}
              value={filter}
              onChange={(e) => setFilter(e.target.value)}
            >
              {changeFilters.map((k) => (
                <option key={k} value={k}>
                  {labels[k] || "全部结果"}
                </option>
              ))}
            </select>
          </Field>
          <ul>
            {preview.cases
              .filter((c) => filter === "all" || c.change === filter)
              .map((c) => (
                <li className="my-2" key={c.id}>
                  <SafeSourceLink url={c.url} label={c.title} />
                  <div>
                    {c.source} · {labels[c.change]} · {reason(c.before)} →{" "}
                    {reason(c.after)}
                  </div>
                  {(c.after.quote || c.before.quote) && (
                    <blockquote>{c.after.quote || c.before.quote}</blockquote>
                  )}
                </li>
              ))}
          </ul>
          {canEdit(props.space.role) && !report.manifests?.length && (
            <button
              className={buttonClass}
              disabled={
                action.busy || !preview.changed_rules || !preview.sample_size
              }
              onClick={() => void adopt()}
            >
              发布试算词表
            </button>
          )}
        </>
      )}
      <Notice error={action.error} message={action.message} />
      {!!report.manifests?.length && (
        <RuleTrial
          {...props}
          base={base}
          rules={rules}
          manifests={report.manifests}
          revision={report.revision}
          onSaved={onSaved}
        />
      )}
    </section>
  );
}

function WindowSummary({ label, value }: { label: string; value: Window }) {
  return (
    <div className="cu-project-card p-3">
      <h3 className="font-semibold">{label}</h3>
      <p>
        {formatTime(value.start)} 至 {formatTime(value.end)}
      </p>
      <p>
        {value.configured_readable_sources
          ? `读到正文的来源 ${value.reached_sources}/${value.configured_readable_sources}`
          : "无可读登记来源"}{" "}
        · 读取 {value.documents} 篇次 · 可见运行 {value.visible_runs} 次
      </p>
      <p>
        {Object.entries(value.diagnoses)
          .map(([k, v]) => (labels[k] || k) + " " + v)
          .join(" · ") || "暂无可核对的运行"}
      </p>
      {value.truncated && <p>窗口仅统计最近 100 次运行</p>}
      {value.restricted > 0 && <p>部分运行的历史来源授权或条件不可核对。</p>}
    </div>
  );
}

function TrackReport({ base, ...props }: IntelligenceProps & { base: string }) {
  const [days, setDays] = useState(7);
  const read = useAuthorizedRead<Report>(
    base + "/report?days=" + days,
    props.token,
    props,
  );
  const report = read.data;
  const action = useCommercialAction(props);
  async function resume(ids?: string[]) {
    const scope =
      ids && report?.resume
        ? { token: report.resume.token, source_ids: ids }
        : undefined;
    if (!report || (!scope && !report.resume_key)) return;
    const path = base.replace("/coverage/tracks/", "/tracks/") + "/runs";
    const queued = await action.perform(() =>
      post<{ id: string }>(path, props.token, {
        idempotency_key: "continue-" + (scope?.token ?? report.resume_key),
        ...(scope ? { resume: scope } : {}),
      }),
    );
    if (queued)
      action.setMessage("本赛道已提交续扫。稍后刷新窗口查看运行回执。");
    await read.reload();
  }
  return (
    <div className="grid gap-4">
      <Field label="对比周期">
        <select
          className={fieldClass}
          value={days}
          onChange={(e) => setDays(Number(e.target.value))}
        >
          {[1, 7, 14, 30].map((n) => (
            <option key={n} value={n}>
              最近 {n} 天与前 {n} 天
            </option>
          ))}
        </select>
      </Field>
      <Notice error={read.error} />
      {report && (
        <>
          <div className="grid gap-2 md:grid-cols-2">
            <WindowSummary label="当前窗口" value={report.current} />
            <WindowSummary label="对照窗口" value={report.previous} />
          </div>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="font-semibold">来源续扫顺序</h3>
            <div className="flex gap-2">
              <button
                className={secondaryClass}
                disabled={read.busy}
                onClick={() => void read.reload()}
              >
                刷新窗口
              </button>
              {canEdit(props.space.role) &&
                !report.resume &&
                report.resume_key && (
                  <button
                    className={buttonClass}
                    disabled={action.busy}
                    onClick={() => void resume()}
                  >
                    续扫此赛道
                  </button>
                )}
            </div>
          </div>
          <Notice error={action.error} message={action.message} />
          {canEdit(props.space.role) && report.resume && (
            <ResumePreview
              data={report.resume}
              key={report.resume.token}
              busy={action.busy}
              submit={(ids) => void resume(ids)}
            />
          )}
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead>
                <tr>
                  {[
                    "来源",
                    "正文 / 新增入库 / 命中项目",
                    "待扫详情 / 列表",
                    "积压增减",
                    "来源状态",
                    "后续扫描",
                  ].map((h) => (
                    <th className="p-2" key={h}>
                      {h}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {report.sources.map((s) => (
                  <tr key={s.id}>
                    <th className="p-2">{s.name}</th>
                    <td className="p-2">
                      {s.current.documents} / {s.current.captured} /{" "}
                      {s.current.distinct_candidates}
                      <small className="block">
                        前窗 {s.previous.documents} / {s.previous.captured} /{" "}
                        {s.previous.distinct_candidates}
                      </small>
                    </td>
                    <td className="p-2">
                      {s.current.pending
                        ? s.current.pending.details +
                          " / " +
                          s.current.pending.lists
                        : "待观察"}
                      {s.current.queue_observed_at && (
                        <small className="block">
                          {formatTime(s.current.queue_observed_at)}
                        </small>
                      )}
                    </td>
                    <td className="p-2">
                      {s.backlog_delta === null
                        ? "缺少对照"
                        : (s.backlog_delta > 0 ? "+" : "") + s.backlog_delta}
                    </td>
                    <td className="p-2">
                      {labels[s.current.incident]}
                      {s.current.failure_streak > 0
                        ? " · " + s.current.failure_streak + " 次"
                        : ""}
                      {s.current.last_error && (
                        <small className="block">{s.current.last_error}</small>
                      )}
                    </td>
                    <td className="p-2">
                      {!report.track_enabled
                        ? "订阅已停用"
                        : !s.source_active
                          ? "来源未启用"
                          : !s.current.pending?.total
                            ? "无已知积压"
                            : s.eligible
                              ? "可续扫"
                              : formatTime(s.next_allowed_at)}
                      <small className="block">
                        {s.current.detail_cycles === null
                          ? "缺少吞吐样本"
                          : "现有详情约 " + s.current.detail_cycles + " 轮"}
                      </small>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <details>
            <summary>索引域覆盖</summary>
            {report.domains.length ? (
              <ul>
                {report.domains.map((d) => (
                  <li key={d.domain}>
                    {d.domain} · {d.queries} 次查询，{d.empty} 次无结果，
                    {d.failed} 次失败，{d.skipped_runs} 轮未扫
                  </li>
                ))}
              </ul>
            ) : (
              <p>当前订阅仅使用登记来源。</p>
            )}
          </details>
          {report.can_trial ? (
            <Tuning
              {...props}
              key={report.revision}
              base={base}
              report={report}
              onSaved={() => void read.reload()}
            />
          ) : (
            <p>试算需要已登记且仍可复核的团队来源。</p>
          )}
          <details>
            <summary>本版词表运行结果（修订 {report.revision}）</summary>
            {report.revision_runs.length ? (
              <ul>
                {report.revision_runs.map((r) => (
                  <li key={r.id}>
                    {formatTime(r.created_at)} · {labels[r.diagnosis]} ·{" "}
                    {r.candidates} 条
                  </li>
                ))}
              </ul>
            ) : (
              <p>本窗口尚无该修订的运行回执。</p>
            )}
          </details>
        </>
      )}
    </div>
  );
}

export function R11Coverage(props: IntelligenceProps & { openTracks?: () => void }) {
  const root =
    "/api/commercial/spaces/" + props.space.space_id + "/coverage/tracks";
  const query = useAuthorizedRead<{ items: { id: string; name: string }[] }>(
    root,
    props.token,
    props,
  );
  const [id, setId] = useState("");
  const items = query.data?.items || [];
  const selected = items.find((t) => t.id === id) || items[0];
  return (
    <Panel title="覆盖运营">
      <div className="grid gap-4">
        <Notice error={query.error} />
        {query.data &&
          (items.length ? (
            <>
              <Field label="监测赛道">
                <select
                  className={fieldClass}
                  value={selected?.id || ""}
                  onChange={(e) => setId(e.target.value)}
                >
                  {items.map((t) => (
                    <option key={t.id} value={t.id}>
                      {t.name}
                    </option>
                  ))}
                </select>
              </Field>
              {selected && (
                <TrackReport
                  {...props}
                  key={root + selected.id + props.token}
                  base={root + "/" + selected.id}
                />
              )}
            </>
          ) : (
            <RadarHint title="还没有可分析的赛道" action="前往赛道监测" onAction={props.openTracks}>
              {canEdit(props.space.role) ? "先在赛道监测中登记订阅，再回来核对哪些公告已覆盖、哪些还需要抽查。" : "请联系可编辑订阅的同事登记赛道，登记后可在这里核对覆盖情况。"}
            </RadarHint>
          ))}
      </div>
    </Panel>
  );
}
