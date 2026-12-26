"use client";

import { RadarHint } from "./radar-navigation";
import {SourceHealth,type SourceStatus} from "./source-health";
import { useEffect, useState } from "react";
import { post, useAuthorizedRead } from "./r8-radar-ui";
import { SafeSourceLink } from "./source-link";
import { formatTime, type IntelligenceProps } from "./source-panels";
import { useCommercialAction, useIdempotency } from "./use-commercial-action";
import {
  buttonClass,
  canEdit,
  canReview,
  Field,
  fieldClass,
  Notice,
  Panel,
  secondaryClass,
} from "./ui";

type Row = {
  id: string;
  name?: string;
  revision: number;
  status: string;
  reason?: string;
  pending?: number | null;
  completed_rounds?: number;
  max_rounds?: number;
};
type Evidence = {
  title: string;
  url: string;
  signal_id: string;
  revision_id: string;
};
type Round = {
  ordinal: number;
  job_id: string;
  status: string;
  new_count: number;
  repeat_count: number;
  pending_list: number;
  pending_detail: number;
  known_sources: number;
  source_count: number;
  hits: (Evidence & { package_id?: string; repeated?: boolean })[];
};
type Vote = "relevant" | "irrelevant" | "uncertain";
type Rate = { numerator: number; denominator: number; ratio: number | null };
type Detail = Row & {
  health?: SourceStatus[];
  scope?: Record<string, string[]>;
  track_revision: number;
  next_due_at: string | null;
  expires_at: string;
  rounds: Round[];
  sample: null | {
    through_round: number;
    eligible: number;
    items: (Evidence & {
      key: string;
      excerpt: string;
      status: string;
      mine: Vote | null;
      ballots: number;
    })[];
  };
  quality: null | {
    open: number;
    disagreement: number;
    uncertain: number;
    precision: Rate;
    missed_relevant: Rate;
  };
};
type Index = {
  items: Row[];
  tracks: { id: string; name: string; revision: number }[];
};
const labels: Record<string, string> = {
  active: "进行中",
  paused: "已暂停",
  completed: "已完成",
  stopped: "已停止",
  restricted: "来源权限已变更",
  drained: "登记来源积压已清空",
  deadline: "已到截止时间",
  round_limit: "达到轮次上限",
  source_changed: "来源登记或授权已变更",
  track_changed: "订阅规则已变更",
  failures: "连续两轮采集失败",
  stalled: "来源连续两次未推进",
  reconcile_required: "运行回执需要人工核对",
  open: "等待独立复核",
  disagreement: "判断不一致",
  uncertain: "证据不足",
  relevant: "相关",
  irrelevant: "无关",
  succeeded: "已执行",
  failed: "失败",
  running: "执行中",
};
const label = (s?: string) => (s ? labels[s] || s : "");
function rate(value: Rate) {
  return value.denominator
    ? `${value.numerator}/${value.denominator}（${Math.round((value.ratio || 0) * 100)}%）`
    : "尚无一致结论";
}

function Cycle({ root, ...props }: IntelligenceProps & { root: string }) {
  const query = useAuthorizedRead<Detail>(root, props.token, props);
  const action = useCommercialAction(props);
  const requestKey = useIdempotency();
  const current = query.data;
  const pending = current?.pending;
  const reload = query.reload;
  useEffect(() => {
    if (!pending) return;
    const timer = setTimeout(() => void reload(), 2500);
    return () => clearTimeout(timer);
  }, [pending, reload, current?.revision]);
  async function write(
    kind: "advance" | "pause" | "resume" | "sample" | "vote",
    extra?: { sample_key: string; verdict: Vote },
  ) {
    if (!current) return;
    const body = {
      expected_revision: current.revision,
      ...(kind === "advance" ? {} : { action: kind }),
      ...extra,
    };
    const key = requestKey([root, kind, body]);
    const saved = await action.perform(() =>
      post<Detail>(
        root + "/" + (kind === "advance" ? "advance" : "actions"),
        props.token,
        { ...body, idempotency_key: key },
      ),
    );
    if (saved) {
      await reload();
      action.setMessage(
        kind === "advance" &&
          saved.value.revision === current.revision &&
          !saved.value.pending
          ? "本次未发起新轮次。请在来源允许的采集时间后再推进。"
          : "已保存，已重新读取采集状态",
      );
    } else {
      await reload();
    }
  }
  const editor = canEdit(props.space.role);
  return (
    <Panel title="采集计划">
      <Notice error={query.error || action.error} message={action.message} />
      {current && current.status !== "restricted" ? (
        <div className="grid gap-4">
          <p>
            <strong>{current.name}</strong> · 订阅修订 {current.track_revision}{" "}
            · {label(current.status)}
            {current.reason && " · " + label(current.reason)}
          </p>
          {!!current.health?.length && <SourceHealth rows={current.health} />}
          {current.scope && (
            <dl className="grid gap-1 text-sm">
              {Object.entries({
                terms: "主题",
                aliases: "别名",
                regions: "地区",
                stages: "公告阶段",
                exclude_terms: "全文排除",
                title_exclusions: "标题排除",
              }).map(([key, title]) =>
                current.scope?.[key]?.length ? (
                  <div key={key} className="flex gap-2">
                    <dt>{title}</dt>
                    <dd>{current.scope[key].join("、")}</dd>
                  </div>
                ) : null,
              )}
            </dl>
          )}
          <p>
            已执行 {current.rounds.length} / {current.max_rounds} 轮 · 截止{" "}
            {formatTime(current.expires_at)}
            {current.next_due_at &&
              " · 来源最早可采集 " + formatTime(current.next_due_at)}
          </p>
          <div className="flex flex-wrap gap-2">
            {editor && current.status === "active" && (
              <>
                <button
                  className={buttonClass}
                  disabled={action.busy || !!pending}
                  onClick={() => void write("advance")}
                >
                  {pending ? "轮次执行中" : "推进一轮"}
                </button>
                <button
                  className={secondaryClass}
                  disabled={action.busy}
                  onClick={() => void write("pause")}
                >
                  暂停后续轮次
                </button>
              </>
            )}
            {editor && current.status === "paused" && (
              <button
                className={buttonClass}
                disabled={action.busy}
                onClick={() => void write("resume")}
              >
                恢复连续采集
              </button>
            )}
            <button className={secondaryClass} onClick={() => void reload()}>
              刷新运行状态
            </button>
            {editor &&
              !current.sample &&
              current.status !== "active" &&
              !pending &&
              !!current.rounds.length && (
                <button
                  className={secondaryClass}
                  disabled={action.busy}
                  onClick={() => void write("sample")}
                >
                  生成双人抽查样本
                </button>
              )}
          </div>
          {current.rounds.map((r) => (
            <details className="cu-project-card p-3" key={r.job_id}>
              <summary>
                第 {r.ordinal} 轮 · {label(r.status)} · 新增 {r.new_count} ·
                重复 {r.repeat_count}
              </summary>
              <p>
                已知积压 · 列表 {r.pending_list} · 详情 {r.pending_detail}
                （已有回执 {r.known_sources}/{r.source_count} 个来源）
              </p>
              <p className="break-all text-xs">采集任务 {r.job_id}</p>
              {r.hits.map((h, i) => (
                <div key={h.revision_id + "-" + i}>
                  <SafeSourceLink url={h.url} label={h.title} />
                  {h.package_id && " · 标包 " + h.package_id}
                  {typeof h.repeated === "boolean" &&
                    (h.repeated ? " · 重复" : " · 新增")}
                </div>
              ))}
            </details>
          ))}
          {current.sample && (
            <section>
              <h3 className="font-semibold">双人独立复核</h3>
              <p>
                样本截至第 {current.sample.through_round} 轮。共抽取{" "}
                {current.sample.items.length} 份，来自 {current.sample.eligible}{" "}
                份已采到的公告修订。请查看原文后判断与本赛道是否相关。
              </p>
              {current.sample.items.map((item) => (
                <div
                  key={item.key}
                  className="cu-project-card my-2 grid gap-2 p-3"
                >
                  <SafeSourceLink url={item.url} label={item.title} />
                  <p className="text-sm">{item.excerpt}</p>
                  <p>
                    {label(item.status)} · 已提交 {item.ballots}/2 份
                    {item.mine && " · 我的判断：" + label(item.mine)}
                  </p>
                  {canReview(props.space.role) &&
                    !item.mine &&
                    item.ballots < 2 && (
                      <div className="flex flex-wrap gap-2">
                        {(["relevant", "irrelevant", "uncertain"] as const).map(
                          (v) => (
                            <button
                              key={v}
                              className={secondaryClass}
                              disabled={action.busy}
                              onClick={() =>
                                void write("vote", {
                                  sample_key: item.key,
                                  verdict: v,
                                })
                              }
                            >
                              {label(v)}
                            </button>
                          ),
                        )}
                      </div>
                    )}
                </div>
              ))}
            </section>
          )}
          {current.quality && (
            <section>
              <h3 className="font-semibold">抽查结果</h3>
              <p>
                命中组准确率 {rate(current.quality.precision)} ·
                未命中组中相关占比 {rate(current.quality.missed_relevant)}
              </p>
              <p>
                待复核 {current.quality.open} · 双方分歧{" "}
                {current.quality.disagreement} · 证据不足{" "}
                {current.quality.uncertain}
              </p>
            </section>
          )}
        </div>
      ) : current?.status === "restricted" ? (
        <p>来源授权或范围已变更，历史采集明细已隐藏。</p>
      ) : (
        <p>正在读取采集计划…</p>
      )}
    </Panel>
  );
}
type RadarIndexProps = IntelligenceProps & { openTracks?: () => void };
export function R12Radar(props: RadarIndexProps) {
  return <RadarIndex key={props.space.space_id + props.token} {...props} />;
}
function RadarIndex(props: RadarIndexProps) {
  const root =
    "/api/commercial/spaces/" + props.space.space_id + "/radar-cycles";
  const query = useAuthorizedRead<Index>(root, props.token, props);
  const action = useCommercialAction(props);
  const requestKey = useIdempotency();
  const [selected, setSelected] = useState("");
  const [track, setTrack] = useState("");
  const [rounds, setRounds] = useState("3");
  const [duration, setDuration] = useState("24");
  const [size, setSize] = useState("8");
  const [generation, setGeneration] = useState(0);
  const data = query.data;
  const tid =
    data?.tracks.find((t) => t.id === track)?.id || data?.tracks[0]?.id || "";
  const cid =
    data?.items.find((r) => r.id === selected)?.id || data?.items[0]?.id;
  async function create() {
    const body = {
      track_id: tid,
      max_rounds: Number(rounds),
      duration_hours: Number(duration),
      sample_size: Number(size),
    };
    const result = await action.perform(() =>
      post<Detail>(root, props.token, {
        ...body,
        idempotency_key: requestKey([root, generation, body]),
      }),
    );
    if (result) {
      setGeneration((g) => g + 1);
      setSelected(result.value.id);
      await query.reload();
    }
  }
  return (
    <div className="grid gap-4">
      <Panel title="连续采集">
        <Notice error={query.error || action.error} />
        {data &&
          canEdit(props.space.role) &&
          (data.tracks.length ? (
            <form
              className="grid gap-3"
              onSubmit={(e) => {
                e.preventDefault();
                void create();
              }}
            >
              <Field label="赛道订阅">
                <select
                  className={fieldClass}
                  aria-label="赛道订阅"
                  value={tid}
                  onChange={(e) => setTrack(e.target.value)}
                >
                  {data.tracks.map((t) => (
                    <option key={t.id} value={t.id}>
                      {t.name} · 修订 {t.revision}
                    </option>
                  ))}
                </select>
              </Field>
              <div className="grid gap-2 sm:grid-cols-3">
                {(
                  [
                    ["最多轮数", rounds, setRounds, 1, 20],
                    ["有效小时", duration, setDuration, 1, 168],
                    ["抽查份数", size, setSize, 2, 24],
                  ] as const
                ).map(([name, value, change, min, max]) => {
                  return (
                    <Field key={name} label={name}>
                      <input
                        className={fieldClass}
                        aria-label={name}
                        type="number"
                        required
                        min={min}
                        max={max}
                        value={value}
                        onChange={(e) => change(e.target.value)}
                      />
                    </Field>
                  );
                })}
              </div>
              <div>
                <button className={buttonClass} disabled={action.busy}>
                  创建采集计划
                </button>
              </div>
            </form>
          ) : (
            <RadarHint title="还没有可用的赛道订阅" action="前往赛道监测" onAction={props.openTracks}>
              请在赛道订阅中选择至少一个已授权并启用的采集来源。
            </RadarHint>
          ))}
        {data && !!data.items.length && (
          <Field label="已建计划">
            <select
              aria-label="已建计划"
              className={fieldClass}
              value={cid}
              onChange={(e) => setSelected(e.target.value)}
            >
              {data.items.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.name || "受限计划"} · {r.id.slice(0, 8)}
                </option>
              ))}
            </select>
          </Field>
        )}
      </Panel>
      {cid && <Cycle key={cid} root={root + "/" + cid} {...props} />}
    </div>
  );
}
