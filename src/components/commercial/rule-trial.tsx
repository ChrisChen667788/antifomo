"use client";
import { useState, type FormEvent } from "react";
import type { IntelligenceProps } from "./source-panels";
import { ScreeningCost } from "./screening-cost";
import { EvidenceReader } from "./evidence-reader";
import { post, useAuthorizedRead } from "./r8-radar-ui";
import { useCommercialAction } from "./use-commercial-action";
import {
  buttonClass,
  canEdit,
  canReview,
  fieldClass,
  Notice,
  secondaryClass,
} from "./ui";
export type ManifestChoice = {
  id: string;
  revision: number;
  name: string;
  start: string;
  end: string;
  complete: boolean;
};
type Sample = {
  key: string;
  signal_id: string;
  revision_id: string;
  voted: boolean;
  change?: string;
  outcome?: string;
  votes?: Record<string, { contact: string; fit: string; minutes: number }>;
};
type Trial = {
  id: string;
  revision: number;
  track_revision: number;
  metric_version?: number;
  sample_size: number;
  available: number;
  complete: boolean;
  gaps: number;
  items: Sample[];
  status: string;
  judge: boolean;
  can_vote: boolean;
  summary: Record<string, number | null> | null;
  token?: string;
  published_revision?: number;
};
const names: Record<string, string> = {
  yes: "是",
  no: "否",
  uncertain: "不确定",
  valid: "有效",
  invalid: "无效",
  dispute: "待裁决",
  review: "复核中",
  discarded: "已放弃",
  published: "已发布",
  rolled_back: "已恢复上版",
  added: "新增",
  lost: "丢失",
  retained: "保留",
  outside: "均未命中",
  expired: "已过期",
  policy: "政策待核",
  follow_up: "意向、变更或结果跟踪",
};
export function RuleTrial({
  base,
  manifests,
  rules,
  revision,
  onSaved,
  ...props
}: IntelligenceProps & {
  base: string;
  manifests: ManifestChoice[];
  rules: object;
  revision: number;
  onSaved: () => void;
}) {
  const path = base + "/trials";
  const read = useAuthorizedRead<{ items: Trial[] }>(path, props.token, props);
  const [choice, setChoice] = useState("");
  const current = manifests.find((m) => m.id === choice) ?? manifests[0];
  const [id, setId] = useState("");
  const [signed, setSigned] = useState<{
    id: string;
    version: number;
    value: string;
  } | null>(null);
  const action = useCommercialAction(props);
  const active =
    read.data?.items.find((r) => r.id === id) ?? read.data?.items[0];
  const totals = active?.summary;
  const editor = canEdit(props.space.role);
  const review = active?.status === "review";
  const ready =
    !!active?.complete &&
    !!active.sample_size &&
    !!totals &&
    !totals.dispute &&
    !totals.waiting &&
    active.track_revision === revision;
  async function send(kind: string, extras: object = {}) {
    const address =
      kind === "freeze"
        ? {
            manifest_id: current.id,
            manifest_revision: current.revision,
            track_revision: revision,
            rules,
          }
        : { trial_id: active?.id, expected_revision: active?.revision };
    const result = await action.perform(() =>
      post<Trial>(path, props.token, {
        action: kind,
        ...address,
        ...extras,
        idempotency_key: crypto.randomUUID(),
      }),
    );
    setSigned(null);
    if (result) {
      setId(result.value.id);
      if (result.value.token)
        setSigned({
          id: result.value.id,
          version: result.value.revision,
          value: result.value.token,
        });
      if (kind === "publish" || kind === "rollback") onSaved();
    }
    await read.reload();
  }
  function vote(e: FormEvent<HTMLFormElement>, sample_key: string) {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    void send("vote", {
      sample_key,
      contact: data.get("contact"),
      fit: data.get("fit"),
      minutes: Number(data.get("minutes")),
    });
  }
  return (
    <section className="grid gap-3 border-t pt-4">
      <h4 className="font-semibold">同窗对照 · 双人独立复核</h4>
      <Notice error={read.error || action.error} />
      {editor && current && (
        <div className="grid gap-2">
          <label>
            核查目录
            <select
              value={current.id}
              className={fieldClass}
              onChange={(e) => setChoice(e.target.value)}
            >
              {manifests.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.name} · {m.start} 至 {m.end} · 第 {m.revision} 版
                  {!m.complete && "（未核全）"}
                </option>
              ))}
            </select>
          </label>
          <button
            type="button"
            className={secondaryClass}
            disabled={action.busy}
            onClick={() => void send("freeze")}
          >
            按此目录冻结新旧词表
          </button>
        </div>
      )}
      {active && (
        <>
          <label>
            复核批次
            <select
              className={fieldClass}
              value={active.id}
              onChange={(e) => {
                setId(e.target.value);
                setSigned(null);
              }}
            >
              {read.data?.items.map((row) => (
                <option key={row.id} value={row.id}>
                  {row.id.slice(0, 8)} · 订阅第 {row.track_revision} 版 ·{" "}
                  {names[row.status]}
                </option>
              ))}
            </select>
          </label>
          <p>
            可读 {active.available} 份 · 抽样 {active.sample_size} 份 · 目录缺口{" "}
            {active.gaps} 份。缺口不列为漏判。
          </p>
          {!active.complete && <p>目录尚未核全，只能试算。</p>}
          {review && active.track_revision !== revision && (
            <p>订阅已变更，请重新冻结词表。</p>
          )}
          {!active.sample_size ? (
            <p>没有可复核的同窗原件。</p>
          ) : !totals ? (
            <p>
              需两位不同成员独立提交，全部提交后揭示差异。创建人负责裁决分歧。
            </p>
          ) : (
            <>
              <p>
                保留 {totals.retained ?? 0} · 新增 {totals.added ?? 0} · 丢失{" "}
                {totals.lost ?? 0} · 均未命中 {totals.outside ?? 0} · 已过期{" "}
                {totals.expired ?? 0}
              </p>
              <p>
                新增有效 {totals.valid_added ?? 0} · 有效丢失{" "}
                {totals.valid_lost ?? 0} · 误报 {totals.false_positive ?? 0} ·
                漏判 {totals.false_negative ?? 0} · 待裁决 {totals.dispute ?? 0}
              </p>
              <table className="w-full text-left tabular-nums">
                <caption>
                  同批已裁定样本 · 政策待核 {totals.policy ?? 0}{" "}
                  件，政策和过期件不计商机
                </caption>
                <thead>
                  <tr>
                    <th>规则</th>
                    <th>有效</th>
                    <th>误报</th>
                    <th>漏报</th>
                    <th>命中人分钟</th>
                  </tr>
                </thead>
                <tbody>
                  {["old", "new"].map((k) => (
                    <tr key={k}>
                      <th>{k === "old" ? "旧版" : "新版"}</th>
                      {[
                        "valid",
                        "false_positive",
                        "false_negative",
                        "minutes",
                      ].map((m) => (
                        <td key={m}>{totals[k + "_" + m] ?? 0}</td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
              <ScreeningCost
                key={active.id}
                totals={totals}
                legacy={active.metric_version !== 2}
                sampled={
                  !active.complete ||
                  !!active.gaps ||
                  active.sample_size < active.available
                }
              />
              <p>
                共核读 {totals.minutes} 人分钟，其中新增组{" "}
                {totals.added_minutes ?? 0} 人分钟。每新增一条有效线索需核读{" "}
                {totals.read_per_gain == null
                  ? "—"
                  : totals.read_per_gain.toFixed(2)}{" "}
                份。
              </p>
            </>
          )}
          {active.items.map((sample, i) => (
            <details key={sample.key} className="rounded border p-2">
              <summary className="cursor-pointer">
                样本 {i + 1} ·{" "}
                {sample.change
                  ? names[sample.change] + " · " + names[sample.outcome ?? ""]
                  : sample.voted
                    ? "本人已提交"
                    : "待独立复核"}
              </summary>
              <EvidenceReader
                token={props.token}
                spaceId={props.space.space_id}
                onExpired={props.onExpired}
                onForbidden={props.onForbidden}
                signalId={sample.signal_id}
                revisionId={sample.revision_id}
                context="同窗试算"
                label={"打开样本 " + (i + 1) + " 原文"}
              />
              {sample.votes &&
                Object.values(sample.votes).map((v, j) => (
                  <p key={j}>
                    评审 {j + 1} · 可联系 {names[v.contact]} · 技术适配{" "}
                    {names[v.fit]} · {v.minutes} 分钟
                  </p>
                ))}
              {review &&
                canReview(props.space.role) &&
                active.can_vote &&
                !sample.voted && (
                  <form
                    className="my-2 grid gap-2 sm:grid-cols-3"
                    onSubmit={(e) => vote(e, sample.key)}
                  >
                    {[
                      ["contact", "能联系到业务方"],
                      ["fit", "技术适配"],
                    ].map(([field, label]) => (
                      <label key={field}>
                        {label}
                        <select
                          name={field}
                          required
                          defaultValue=""
                          className={fieldClass}
                        >
                          <option value="">请选择</option>
                          {["yes", "no", "uncertain"].map((v) => (
                            <option key={v} value={v}>
                              {names[v]}
                            </option>
                          ))}
                        </select>
                      </label>
                    ))}
                    <label>
                      核读分钟
                      <input
                        className={fieldClass}
                        type="number"
                        name="minutes"
                        required
                        min={1}
                        max={1440}
                      />
                    </label>
                    <button className={buttonClass} disabled={action.busy}>
                      提交独立意见
                    </button>
                  </form>
                )}
              {review &&
                editor &&
                active.judge &&
                sample.outcome === "dispute" &&
                ["valid", "invalid"].map((v) => (
                  <button
                    className={secondaryClass}
                    key={v}
                    disabled={action.busy}
                    onClick={() =>
                      void send("resolve", {
                        sample_key: sample.key,
                        verdict: v,
                      })
                    }
                  >
                    裁决为{names[v]}
                  </button>
                ))}
            </details>
          ))}
          {editor && review && (
            <div className="flex flex-wrap gap-2">
              <button
                className={secondaryClass}
                disabled={!ready || action.busy}
                onClick={() => void send("sign")}
              >
                重新核验并签发 30 分钟凭据
              </button>
              <button
                className={buttonClass}
                disabled={
                  !ready ||
                  action.busy ||
                  signed?.id !== active.id ||
                  signed?.version !== active.revision
                }
                onClick={() => void send("publish", { token: signed?.value })}
              >
                发布核准词表
              </button>
              <button
                className={secondaryClass}
                disabled={action.busy}
                onClick={() => void send("discard")}
              >
                放弃本次试算
              </button>
            </div>
          )}
          {editor &&
            active.status === "published" &&
            active.published_revision === revision && (
              <button
                className={secondaryClass}
                disabled={action.busy}
                onClick={() => void send("rollback")}
              >
                恢复订阅第 {active.track_revision} 版词表
              </button>
            )}
        </>
      )}
    </section>
  );
}
