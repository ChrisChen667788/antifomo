"use client";
import { useState } from "react";
import { commercialRequest } from "@/lib/api/commercial";
import { projectPath, sendJSON } from "@/lib/api/commercial-project";
import { useCommercialAction } from "./use-commercial-action";
import type { Plan } from "./r12-success-fields";
import type { ProjectProps } from "./project-tools";
import { buttonClass, secondaryClass } from "./ui";
import {
  asFen,
  briefText,
  parsePairs,
  type Sample,
  type Brief,
  type Estimate,
  type Metrics,
} from "./r19-impact-data";
import s from "./r19-outcomes.module.css";

type Props = {
  plan: Plan;
  project: ProjectProps;
  busy: boolean;
  save: (v: Record<string, unknown>) => Promise<boolean>;
};
const labels = {
  pending: "待独立复核",
  confirmed: "已复核",
  returned: "退回补测",
  withdrawn: "已撤回",
  stale: "依据变化，须重测",
};
const yuan = (n: number) =>
  (n / 100).toLocaleString("zh-CN", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
function Stats({ data }: { data: { stats: Metrics; risks: string[] } }) {
  const m = data.stats;
  return (
    <div className="space-y-2" aria-label="配对工时核算">
      <dl className={s.figures}>
        <div>
          <dt>净节省 · 人分钟</dt>
          <dd>{m.credit}</dd>
        </div>
        <div>
          <dt>每对中位 · 分钟</dt>
          <dd>{m.median}</dd>
        </div>
        <div>
          <dt>去掉最佳单项后</dt>
          <dd>{m.without_best} 人分钟</dd>
        </div>
        <div>
          <dt>不合格 / 变慢</dt>
          <dd>
            {m.failed} / {m.slower} 对
          </dd>
        </div>
      </dl>
      <p className={s.muted}>
        {m.size} 对样本，基准 {m.before} 人分钟，当前 {m.after} 人分钟（含返工{" "}
        {m.rework}）。单项净节省范围 {m.worst} 至 {m.best}{" "}
        分钟。质量未过只记录损失。
      </p>
      <h5>估算可利用的工时价值</h5>
      <p className={s.muted}>
        正节省按可利用比例折算，损失全计。情景净额已扣投入，回本量按未舍入金额计算。没有据此确认收入或减少支出。
      </p>
      {m.scenarios.map((x) => (
        <div className={s.row} key={x.share}>
          <b>{x.share}% 可用</b>
          <span className={x.net_fen < 0 ? s.risk : ""}>
            净额 ¥{yuan(x.net_fen)}
          </span>
          <span>
            {x.break_even === null
              ? "无正节省"
              : x.break_even === 0
                ? "无固定投入"
                : "至少 " + x.break_even + " 件回本"}
          </span>
        </div>
      ))}
      {data.risks.map((t) => (
        <p className={s.risk} key={t}>
          {t}
        </p>
      ))}
    </div>
  );
}
function Entry({ plan, project, busy, save, url }: { url: string } & Props) {
  const history = plan.data.observations;
  const latest = history.at(-1)!;
  const [start, select] = useState(history.at(-2)?.observed_on ?? "");
  const [work, enter] = useState({
    process: "",
    reference: "",
    definition: "",
    rate: "",
    cost: "",
    volume: "",
    raw: "",
  });
  const [same, confirm] = useState(false);
  const [estimate, update] = useState<Estimate | null>(null);
  const { perform, busy: waiting, error } = useCommercialAction(project);
  const pairs = parsePairs(work.raw),
    rate = asFen(work.rate),
    cost = asFen(work.cost),
    volume = Number(work.volume);
  const base = history.find((h) => h.observed_on === start);
  const disabled = waiting || busy;
  const ready =
    base &&
    work.process.trim() &&
    work.definition.trim() &&
    work.reference.trim() &&
    same &&
    rate &&
    rate <= 10000000 &&
    cost != null &&
    cost <= 10000000000 &&
    typeof pairs !== "string" &&
    Number.isSafeInteger(volume) &&
    volume >= pairs.length &&
    volume <= 1000000;
  const fields = [
    ["process", "任务名称"],
    ["reference", "计时依据编号"],
    ["definition", "同任务和质量标准"],
    ["rate", "人员全成本（元/小时）"],
    ["cost", "本期总投入（元）"],
    ["volume", "假设处理量（件）"],
  ] as const;
  function sample(): Sample | null {
    if (!ready || typeof pairs === "string" || !rate || cost == null)
      return null;
    return {
      baseline: start,
      observed: latest.observed_on,
      process: work.process,
      reference: work.reference,
      definition: work.definition,
      same_scope: same,
      hourly_fen: rate,
      cost_fen: cost,
      volume,
      pairs,
    };
  }
  async function compute() {
    const body = sample();
    if (!body) return;
    update(null);
    const result = await perform(() =>
      commercialRequest<Estimate>(
        url,
        project.token,
        sendJSON({ sample: body, expected_revision: plan.revision }),
      ),
    );
    if (result) update(result.value);
  }
  return (
    <>
      <fieldset
        disabled={disabled}
        className="space-y-3 min-w-0"
        onChange={() => update(null)}
      >
        <legend>选择基准，核对最新一期 {latest.observed_on}</legend>
        <label>
          抽样基准日
          <select value={start} onChange={(e) => select(e.target.value)}>
            {history.slice(0, -1).map((h) => (
              <option key={h.observed_on}>{h.observed_on}</option>
            ))}
          </select>
        </label>
        <div className={s.muted}>
          基准 {base?.requests} 次 · {base?.evidence}
          <br />
          本期 {latest.requests} 次 · {latest.evidence}
        </div>
        <div className={s.grid}>
          {fields.map(([key, label]) => (
            <label key={key}>
              {label}
              <input
                value={work[key]}
                inputMode={
                  key === "volume"
                    ? "numeric"
                    : ["rate", "cost"].includes(key)
                      ? "decimal"
                      : "text"
                }
                maxLength={key === "process" ? 90 : 600}
                onChange={(e) => enter({ ...work, [key]: e.target.value })}
              />
            </label>
          ))}
        </div>
        <label>
          配对计时记录
          <textarea
            rows={4}
            maxLength={4800}
            value={work.raw}
            placeholder={"P01 30 10 2 通过\nP02 18 11 4 未过"}
            onChange={(e) => enter({ ...work, raw: e.target.value })}
          />
        </label>
        <p className={s.muted}>
          按“匿名编号 基准分钟 当前分钟 返工分钟
          通过或未过”逐行填写，空格或制表符分隔。2–60
          行，仅用代号。当前分钟不含返工。金额最多两位小数，处理量不小于样本量。
        </p>
        {work.raw && (
          <p className={typeof pairs === "string" ? s.risk : s.muted}>
            {typeof pairs === "string"
              ? pairs
              : "已识别 " + pairs.length + " 对"}
          </p>
        )}
        <label>
          <input
            type="checkbox"
            checked={same}
            onChange={(e) => confirm(e.target.checked)}
          />
          已核实任务和质量标准相同，按观察期的成功口径标记通过，保留未达标的配对
        </label>
      </fieldset>
      {error && (
        <p role="alert" className={s.risk}>
          {error}
        </p>
      )}
      <div>
        <button
          type="button"
          className={secondaryClass}
          disabled={!ready || disabled}
          onClick={() => void compute()}
        >
          按两期样本试算
        </button>
      </div>
      {estimate && ready ? (
        <>
          <Stats data={estimate} />
          <div>
            <button
              className={buttonClass}
              type="button"
              disabled={disabled}
              onClick={() =>
                void save({
                  action: "impact_submit",
                  sample: sample(),
                  fingerprint: estimate.fingerprint,
                })
              }
            >
              提交跨岗复核
            </button>
          </div>
        </>
      ) : null}
    </>
  );
}

export function ImpactPanel(props: Props) {
  const { plan, project, busy, save } = props;
  const { persona, userId, assignees } = project;
  const url =
    projectPath(project.opportunity.id) +
    "/success-plans/" +
    plan.id +
    "/impact";
  const active = plan.data.stage === "active";
  const item = plan.impact,
    trial = item?.latest;
  const [reason, note] = useState(""),
    [owner, assign] = useState(""),
    [due, date] = useState("");
  const { perform, busy: loading, error } = useCommercialAction(project);
  const [text, show] = useState("");
  const canSubmit = ["service", "delivery"].includes(persona ?? "");
  const canReview =
    ["sales", "sa"].includes(persona ?? "") && trial?.author !== userId;
  const name = (id: string) =>
    assignees.find((p) => p.user_id === id)?.name ?? "成员待核";
  const handle = (action: string) =>
    void save({
      action,
      reason: reason.trim(),
      trial_revision: trial?.revision,
    });
  async function summary() {
    show("");
    const res = await perform(() =>
      commercialRequest<Brief>(
        url + "?expected_revision=" + plan.revision,
        project.token,
      ),
    );
    if (
      res &&
      res.value.revision === plan.revision &&
      res.value.trial_revision === trial?.revision
    )
      show(briefText(res.value));
  }
  return (
    <details
      className={s.box}
      open={active && item?.state === "pending" && canReview}
    >
      <summary>客户价值验证 · {item ? labels[item.state] : "配对计时"}</summary>
      <div className={s.panel}>
        <p className={s.muted}>
          工单和计划依据变化后重新复核。团队内部使用，原有续约审批与客户确认仍需单独办理。
        </p>
        {item && trial && (
          <>
            <div>
              <h5>
                {trial.sample.process} · {name(trial.author)} · 第{" "}
                {trial.revision} 版
              </h5>
              <p>
                {trial.sample.baseline} → {trial.sample.observed} ·{" "}
                {trial.sample.reference}
              </p>
              <p>{trial.sample.definition}</p>
              <p className={s.muted}>
                ¥{yuan(trial.sample.hourly_fen)}/小时 · 投入 ¥
                {yuan(trial.sample.cost_fen)} · 假设 {trial.sample.volume} 件
              </p>
            </div>
            {item.state !== "stale" && (
              <>
                <Stats data={trial} />
                <details>
                  <summary>原始配对 · {trial.sample.pairs.length} 对</summary>
                  {trial.sample.pairs.map((p) => (
                    <div key={p.key} className={s.row}>
                      <span>
                        {p.key} · {p.quality === "met" ? "通过" : "未过"}
                      </span>
                      <span>
                        {p.before} → {p.after} 分钟 · 返工 {p.rework} 分钟
                      </span>
                    </div>
                  ))}
                </details>
              </>
            )}
            {trial.review && (
              <p>
                {name(trial.review.by)} · {trial.review.reason}
              </p>
            )}
            {active &&
              item.state === "pending" &&
              (canReview || trial.author === userId) && (
                <>
                  <label>
                    复核或撤回理由
                    <textarea
                      value={reason}
                      maxLength={600}
                      onChange={(e) => note(e.target.value)}
                    />
                  </label>
                  <div className={s.toolbar}>
                    {canReview ? (
                      <>
                        <button
                          type="button"
                          disabled={
                            busy || !reason.trim() || !!trial.stats.failed
                          }
                          onClick={() => handle("impact_confirm")}
                        >
                          确认样本核算
                        </button>
                        <button
                          type="button"
                          disabled={busy || !reason.trim()}
                          onClick={() => handle("impact_return")}
                        >
                          退回重测
                        </button>
                      </>
                    ) : (
                      <button
                        type="button"
                        disabled={busy || !reason.trim()}
                        onClick={() => handle("impact_withdraw")}
                      >
                        撤回抽样
                      </button>
                    )}
                  </div>
                </>
              )}
            {item.state === "confirmed" && (
              <>
                <div>
                  <button
                    type="button"
                    disabled={busy || loading}
                    className={secondaryClass}
                    onClick={() => void summary()}
                  >
                    重新核验并生成去标识摘要
                  </button>
                </div>
                {text && (
                  <pre className="whitespace-pre-wrap select-all font-sans">
                    {text}
                  </pre>
                )}
                {error && (
                  <p className={s.risk} role="alert">
                    {error}
                  </p>
                )}
              </>
            )}
            {trial.intervention_id ? (
              <p>已关联下方干预措施，请在原流程办理与验真。</p>
            ) : (
              active &&
              (canSubmit || persona === "sa") &&
              ["returned", "confirmed"].includes(item.state) && (
                <details>
                  <summary>转交改进措施</summary>
                  <div className={s.grid}>
                    <label>
                      改进负责人
                      <select
                        value={owner}
                        onChange={(e) => assign(e.target.value)}
                      >
                        <option value="">选择成员</option>
                        {assignees.map((p) => (
                          <option key={p.user_id} value={p.user_id}>
                            {p.name}
                          </option>
                        ))}
                      </select>
                    </label>
                    <label>
                      改进到期日
                      <input
                        type="date"
                        min={plan.today}
                        value={due}
                        onChange={(e) => date(e.target.value)}
                      />
                    </label>
                    <label>
                      改进任务
                      <input
                        value={reason}
                        maxLength={600}
                        onChange={(e) => note(e.target.value)}
                      />
                    </label>
                  </div>
                  <button
                    type="button"
                    className={secondaryClass}
                    disabled={
                      !owner || due < plan.today || !reason.trim() || busy
                    }
                    onClick={() =>
                      void save({
                        action: "impact_improve",
                        trial_revision: trial.revision,
                        owner_id: owner,
                        due_on: due,
                        measure: reason.trim(),
                      })
                    }
                  >
                    建立干预措施
                  </button>
                </details>
              )
            )}
            <details>
              <summary>抽样历史 · {item.history.length} 轮</summary>
              {item.history.map((t) => (
                <p key={t.revision}>
                  第 {t.revision} 版 · {t.at.slice(0, 10)} · {name(t.author)} ·{" "}
                  {labels[t.status]}
                </p>
              ))}
            </details>
          </>
        )}
        {active && canSubmit && item?.state !== "pending" && (
          <details open={!item}>
            <summary>{item ? "新一轮配对计时" : "录入配对计时"}</summary>
            <div className="grid gap-3 mt-3">
              <Entry {...props} url={url} />
            </div>
          </details>
        )}
        {!item && !canSubmit && (
          <p>由交付或服务录入两期抽样，交由售前或销售复核。</p>
        )}
      </div>
    </details>
  );
}
