"use client";

import { useEffect, useState } from "react";
import { commercialRequest } from "@/lib/api/commercial";
import { projectPath, sendJSON } from "@/lib/api/commercial-project";
import type { EvidenceRef } from "@/lib/api/commercial-business";
import type { ProjectProps } from "./project-tools";
import { ProjectForm, type ProjectField } from "./project-form";
import {
  canEdit,
  canReview,
  Field,
  fieldClass,
  Notice,
  secondaryClass,
} from "./ui";
import { useCommercialAction, useIdempotency } from "./use-commercial-action";

type Domain = "stakeholders" | "scoring" | "readiness";
const titles = {
  stakeholders: "客户角色与核实分工",
  scoring: "标包评分测算",
  readiness: "验证准入评审",
};
const roles: Record<string, string> = {
  decision: "决策",
  user: "业务使用",
  procurement: "采购",
  technical: "技术评审",
};
const certainty: Record<string, string> = {
  confirmed: "已核实",
  hypothesis: "待核实",
  missing: "缺少联系人",
};
type Row<T> = { id: string; revision: number; fresh: boolean; data: T };
type Stakeholder = {
  name: string;
  role: string;
  certainty: string;
  basis: string;
  evidence?: EvidenceRef;
};
type Followup = {
  role: string;
  next_step: string;
  owner_id: string;
  due_at: string;
};
type Score = {
  bid_id: string;
  package_key: string;
  maximum: number;
  forecast: number;
  gap: number;
  missing: string[];
  unverified: string[];
  rows: {
    id: string;
    label: string;
    points: number;
    clause_key?: string;
    evidence: EvidenceRef;
    response: string | null;
    estimate: number | null;
  }[];
};
type Assessment = {
  title: string;
  score: number;
  threshold: number;
  status: string;
  recommendation: string;
  author_id: string;
  reason?: string;
  metrics: {
    metric: string;
    weight: number;
    required: boolean;
    met: boolean | null;
    observed: number | null;
    basis_status?: string;
    threshold: number;
    unit: string;
    evidence?: EvidenceRef;
  }[];
};
type Plan = { id: string; revision: number; title: string; metrics: string[] };
type Payload = {
  items: Row<Stakeholder | Score | Assessment>[];
  sources?: EvidenceRef[];
  coverage?: Record<string, string>;
  followups?: Row<Followup>[];
  packages?: {
    id: string;
    label: string;
    terminated: boolean;
    sources: EvidenceRef[];
  }[];
  plans?: Plan[];
};
type Save = (
  data: Record<string, unknown>,
  row?: { id: string; revision: number },
) => Promise<boolean>;
const choices = (evidence: EvidenceRef[]) =>
  evidence.map((e) => [e.span_id, e.quote] as const);
function selectField(
  key: string,
  label: string,
  options: readonly (readonly [string, string])[],
  required = true,
): ProjectField {
  return { key, label, options, required };
}
function textField(key: string, label: string): ProjectField {
  return { key, label, required: true };
}
function Stakeholders({
  view,
  save,
  props,
  busy,
}: {
  view: Payload;
  save: Save;
  props: ProjectProps;
  busy: boolean;
}) {
  const [edit, setEdit] = useState("");
  const items = view.items as Row<Stakeholder>[];
  const current = items.find((i) => i.id === edit);
  const sources = view.sources ?? [];
  const member = (id: string) =>
    props.assignees.find((x) => x.user_id === id)?.name ?? "已归档成员";
  const gaps = Object.entries(view.coverage ?? {}).filter(
    ([, status]) => status !== "confirmed",
  );
  const fields = [
    textField("name", "联系人或部门"),
    selectField("role", "客户职责", Object.entries(roles)),
    selectField("certainty", "核实状态", [
      ["confirmed", "已核实"],
      ["hypothesis", "待核实"],
    ]),
    textField("basis", "已知依据或待核问题"),
    selectField("evidence", "角色原文（已核必选）", choices(sources), false),
  ];
  return (
    <>
      <dl className="grid gap-2 sm:grid-cols-4">
        {Object.entries(view.coverage ?? {}).map(([r, s]) => (
          <div className="border-l-2 pl-2" key={r}>
            <dt>{roles[r]}</dt>
            <dd>{certainty[s]}</dd>
          </div>
        ))}
      </dl>
      <ul className="my-3 divide-y">
        {items.map(({ id, data: d, fresh }) => (
          <li className="py-2" key={id}>
            <strong>{d.name}</strong> · {roles[d.role]} ·{" "}
            {fresh ? certainty[d.certainty] : "原文已更新"}
            <p>{d.basis}</p>
            {d.evidence && <blockquote>{d.evidence.quote}</blockquote>}
            {canReview(props.space.role) && (
              <button className={secondaryClass} onClick={() => setEdit(id)}>
                变更角色记录
              </button>
            )}
          </li>
        ))}
      </ul>
      {canReview(props.space.role) && (
        <>
          <h4>{current ? "更新联系人" : "登记联系人"}</h4>
          <ProjectForm
            key={current?.id ?? "new"}
            fields={fields.map((f) => ({
              ...f,
              initial: current
                ? (
                    {
                      name: current.data.name,
                      role: current.data.role,
                      certainty: current.data.certainty,
                      basis: current.data.basis,
                      evidence: current.data.evidence?.span_id,
                    } as Record<string, string | undefined>
                  )[f.key]
                : undefined,
            }))}
            busy={busy}
            submit={current ? "保存角色变更" : "登记客户角色"}
            send={async (f) => {
              const ok = await save(
                {
                  ...f,
                  action: "stakeholder",
                  evidence:
                    sources.find((s) => s.span_id === f.evidence) ?? null,
                },
                current,
              );
              if (ok) setEdit("");
              return ok;
            }}
          />
          {current && (
            <button className={secondaryClass} onClick={() => setEdit("")}>
              取消变更
            </button>
          )}
          {gaps.length > 0 && (
            <>
              <h4>下一次核实</h4>
              <ProjectForm
                fields={[
                  selectField(
                    "role",
                    "待核职责",
                    gaps.map(([r]) => [r, roles[r]]),
                  ),
                  selectField(
                    "owner_id",
                    "核实负责人",
                    props.assignees.map((x) => [x.user_id, x.name]),
                  ),
                  {
                    key: "due",
                    label: "核实期限（北京时间）",
                    kind: "datetime-local",
                    required: true,
                  },
                  textField("next_step", "核实动作"),
                ]}
                busy={busy}
                submit="分派核实任务"
                send={(f) =>
                  save({
                    action: "followup",
                    role: f.role,
                    owner_id: f.owner_id,
                    next_step: f.next_step,
                    due_at: f.due + ":00+08:00",
                  })
                }
              />
            </>
          )}
        </>
      )}
      {!!view.followups?.length && (
        <>
          <h4>已分派核实</h4>
          <ul>
            {view.followups.map((r) => (
              <li key={r.id}>
                {roles[r.data.role]} · {r.data.next_step} ·{" "}
                {member(r.data.owner_id)} ·{" "}
                {new Date(r.data.due_at).toLocaleString("zh-CN", {
                  timeZone: "Asia/Shanghai",
                })}
              </li>
            ))}
          </ul>
        </>
      )}
    </>
  );
}

function Scoring({
  view,
  save,
  editable,
  busy,
}: {
  view: Payload;
  save: Save;
  editable: boolean;
  busy: boolean;
}) {
  const [id, setId] = useState("");
  const packages = view.packages ?? [];
  const pkg = packages.find((b) => b.id === id) ?? packages[0];
  const matrix = (view.items as Row<Score>[]).find(
    (r) => r.data.bid_id === pkg?.id,
  );
  if (!pkg) return <p>请先在招投标响应矩阵建立标包。</p>;
  return (
    <>
      <Field label="测算标包">
        <select
          className={fieldClass}
          value={pkg.id}
          onChange={(e) => setId(e.target.value)}
        >
          {packages.map((b) => (
            <option key={b.id} value={b.id}>
              {b.label}
            </option>
          ))}
        </select>
      </Field>
      {pkg.terminated && <p>该标包已终止。以下保留最近一次测算。</p>}
      {matrix && (
        <section>
          <p className="my-3">
            <strong>
              预计 {matrix.data.forecast} / {matrix.data.maximum} 分
            </strong>{" "}
            · 差额 {matrix.data.gap} 分 · 待响应 {matrix.data.missing.length} 项
          </p>
          {!!matrix.data.unverified?.length && (
            <p>
              待重新核分（未计入汇总） · {matrix.data.unverified.join("、")}
            </p>
          )}
          {!matrix.fresh && <p>原文已更新，请复核评分依据。</p>}
          <ol className="divide-y">
            {matrix.data.rows.map((r) => (
              <li key={r.id} className="py-2">
                <strong>
                  {r.label}（
                  {r.clause_key
                    ? "满分 " + r.points
                    : "历史登记 " + r.points + " 分，待核"}
                  ）
                </strong>
                <blockquote>{r.evidence.quote}</blockquote>
                <p>
                  {r.response ?? "待填写拟响应"} ·{" "}
                  {!r.clause_key
                    ? "待重新核分"
                    : r.estimate === null
                      ? "未估分"
                      : "预计 " + r.estimate + " 分"}
                </p>
              </li>
            ))}
          </ol>
          {editable &&
            !pkg.terminated &&
            matrix.fresh &&
            matrix.data.rows.some((r) => r.clause_key) && (
              <ProjectForm
                key={matrix.id}
                busy={busy}
                submit="保存拟响应与估分"
                fields={[
                  selectField(
                    "row_id",
                    "选择评分项",
                    matrix.data.rows
                      .filter((r) => r.clause_key)
                      .map((r) => [r.id, r.label]),
                  ),
                  textField("response", "拟响应及佐证安排"),
                  {
                    key: "estimate",
                    label: "预计可获分",
                    kind: "number",
                    min: 0,
                    max: 100,
                    step: 0.01,
                    required: true,
                    placeholder: "0 至该项满分，可填小数",
                  },
                ]}
                send={(f) =>
                  save(
                    {
                      action: "response",
                      row_id: f.row_id,
                      response: f.response,
                      estimate: Number(f.estimate),
                    },
                    matrix,
                  )
                }
              />
            )}
        </section>
      )}
      {editable && !pkg.terminated && (
        <ProjectForm
          key={pkg.id}
          busy={busy}
          submit="保存评分条款"
          fields={[
            selectField(
              "row_id",
              "更新已有条款（留空新增）",
              matrix?.data.rows.map((r) => [r.id, r.label]) ?? [],
              false,
            ),
            {
              ...textField("label", "评分项名称"),
              placeholder: "填写所选子句中的项目名称",
            },
            {
              key: "points",
              label: "单项满分",
              kind: "number",
              min: 0.01,
              max: 100,
              step: 0.01,
              required: true,
              placeholder: "可填小数，累计不超过 100",
            },
            selectField(
              "evidence",
              "评分子句（含项目与满分）",
              pkg.sources.map((r, i) => [String(i), r.quote]),
            ),
          ]}
          send={(f) =>
            save(
              {
                action: "rule",
                bid_id: pkg.id,
                row_id: f.row_id || null,
                label: f.label,
                points: Number(f.points),
                evidence: pkg.sources[Number(f.evidence)],
              },
              matrix,
            )
          }
        />
      )}
    </>
  );
}

const decisionNames: Record<string, string> = {
  pending: "待独立签署",
  go: "继续",
  remediate: "整改",
};
function Readiness({
  view,
  save,
  props,
  busy,
}: {
  view: Payload;
  save: Save;
  props: ProjectProps;
  busy: boolean;
}) {
  const [id, setId] = useState("");
  const plans = view.plans ?? [];
  const plan = plans.find((p) => p.id === id) ?? plans[0];
  const fields: ProjectField[] = [
    {
      key: "threshold",
      label: "准入分数",
      kind: "number",
      min: 1,
      max: 100,
      initial: "80",
      required: true,
    },
  ];
  plan?.metrics.forEach((m, i) =>
    fields.push(
      {
        key: "w" + i,
        label: m + " · 权重",
        kind: "number",
        min: 1,
        max: 100,
        required: true,
      },
      selectField("r" + i, m + " · 判定要求", [
        ["yes", "必过"],
        ["no", "按权重计分"],
      ]),
    ),
  );
  return (
    <>
      {plan && canReview(props.space.role) ? (
        <>
          <Field label="已复核验证计划">
            <select
              className={fieldClass}
              value={plan.id}
              onChange={(e) => setId(e.target.value)}
            >
              {plans.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.title} · 修订 {p.revision}
                </option>
              ))}
            </select>
          </Field>
          <ProjectForm
            key={plan.id + ":" + plan.revision}
            fields={fields}
            busy={busy}
            submit="计算准入结论"
            send={(f) =>
              save({
                action: "assess",
                poc_id: plan.id,
                poc_revision: plan.revision,
                threshold: Number(f.threshold),
                weights: plan.metrics.map((_, i) => ({
                  metric_index: i,
                  weight: Number(f["w" + i]),
                  required: f["r" + i] === "yes",
                })),
              })
            }
          />
        </>
      ) : (
        !plan && (
          <p>
            尚无带有效来源的已复核验证计划。可在架构与 POC
            中登记实测并提交复核。
          </p>
        )
      )}
      {(view.items as Row<Assessment>[]).map((row) => (
        <section className="my-3 border-t pt-3" key={row.id}>
          <h4>
            {row.data.title} · {decisionNames[row.data.status]}
          </h4>
          <p>
            加权得分 {row.data.score} / 100 · 准入线 {row.data.threshold} · 建议
            {decisionNames[row.data.recommendation]}
          </p>
          {!row.fresh && (
            <p>验证计划、证据或实测核验规则已更新，请重新评审。</p>
          )}
          <ul>
            {row.data.metrics.map((m, i) => (
              <li key={i}>
                {m.metric} · 权重 {m.weight} · {m.required ? "必过" : "计分"} ·{" "}
                {m.met === null
                  ? m.basis_status === "ambiguous_basis" ? "待补证" : "缺实测或判定方向"
                  : m.met
                    ? "达标"
                    : "未达标"}{" "}
                · 目标 {m.threshold} {m.unit} · {m.basis_status === "ambiguous_basis" ? "待核填报值" : "实测"} {m.observed ?? "待补"}{" "}
                {m.unit}
                {m.basis_status === "ambiguous_basis" && (
                  <p>
                    实测原文需补证。请在 POC
                    中补录含完整指标名的结果，例如「响应时延实测 85
                    ms」或「Measured latency: 85 ms」，复核后重新评审。
                  </p>
                )}
                {m.basis_status === "missing_direction" && (
                  <p>原计划缺少比较方向，请补齐验证计划并重新复核。</p>
                )}
                {m.evidence && <blockquote>{m.evidence.quote}</blockquote>}
              </li>
            ))}
          </ul>
          {row.data.reason && <p>签署意见 · {row.data.reason}</p>}
          {row.fresh &&
            row.data.status === "pending" &&
            row.data.author_id !== props.userId &&
            canEdit(props.space.role) && (
              <ProjectForm
                fields={[
                  selectField(
                    "decision",
                    "签署结论",
                    Object.entries(decisionNames).filter(
                      ([k]) =>
                        k === "remediate" ||
                        (k === "go" && row.data.recommendation === "go"),
                    ),
                  ),
                  textField("reason", "签署依据或整改要求"),
                ]}
                busy={busy}
                submit="签署验证评审"
                send={(f) => save({ ...f, action: "sign" }, row)}
              />
            )}
        </section>
      ))}
    </>
  );
}

function ReviewBody({ domain, ...props }: ProjectProps & { domain: Domain }) {
  const path = projectPath(props.opportunity.id) + "/deal-review/" + domain;
  const [view, setView] = useState<Payload | null>(null);
  const { perform, busy, error } = useCommercialAction(props);
  const idem = useIdempotency();
  const { token } = props;
  useEffect(() => {
    let alive = true;
    void perform(() => commercialRequest<Payload>(path, token)).then(
      (result) => {
        if (alive && result) setView(result.value);
      },
    );
    return () => {
      alive = false;
    };
  }, [path, token, perform]);
  async function reload() {
    const fresh = await perform(() => commercialRequest<Payload>(path, token));
    if (fresh) setView(fresh.value);
  }
  const save: Save = async (data, row) => {
    const body = { ...data, expected_revision: row?.revision ?? 0 };
    const saved = await perform(() =>
      commercialRequest(
        path + (row ? "/" + row.id : ""),
        token,
        sendJSON({ ...body, idempotency_key: idem([path, row?.id, body]) }),
      ),
    );
    if (!saved) return false;
    await reload();
    return true;
  };
  return (
    <section aria-label={titles[domain]} className="space-y-3 pt-3">
      <Notice error={error} />
      {error && (
        <button className={secondaryClass} disabled={busy} onClick={reload}>
          重新读取当前记录
        </button>
      )}
      {view ? (
        domain === "stakeholders" ? (
          <Stakeholders view={view} save={save} props={props} busy={busy} />
        ) : domain === "scoring" ? (
          <Scoring
            view={view}
            save={save}
            editable={canReview(props.space.role)}
            busy={busy}
          />
        ) : (
          <Readiness view={view} save={save} props={props} busy={busy} />
        )
      ) : (
        !error && <p>读取项目记录中…</p>
      )}
    </section>
  );
}

export function DealReview({
  domain,
  ...props
}: ProjectProps & { domain: Domain }) {
  const [open, setOpen] = useState(false);
  return (
    <details
      className="cu-panel"
      onToggle={(e) => setOpen(e.currentTarget.open)}
    >
      <summary className="cursor-pointer font-medium">{titles[domain]}</summary>
      {open && (
        <ReviewBody
          key={[props.token, props.opportunity.id, domain].join(":")}
          {...props}
          domain={domain}
        />
      )}
    </details>
  );
}
