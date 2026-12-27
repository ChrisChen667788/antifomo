"use client";

import type { AttachmentRevision } from "@/lib/api/commercial-radar";
import type { IntelligenceSignal } from "@/lib/api/intelligence";
import {
  makeEvidence,
  type DeliveryData,
  type Handoff,
  type MetricPlan,
} from "./project-delivery-data";
import { ProjectFieldError, ProjectForm, type ProjectField } from "./project-form";

const statistic = { peak: "峰值", mean: "均值", p95: "P95", count: "计数", ratio: "比例" };
const comparison = { at_least: "不低于", at_most: "不高于", equal: "等于" };
const result = {
  pass: "实测达标",
  fail: "实测未达标",
  proof_required: "退回补证",
  rebaseline: "条件变化，须重定基线",
  incomparable: "统计口径不可比",
};
type Writer = (path: string, body: Record<string, unknown>) => Promise<boolean>;
type Change = DeliveryData["changes"][number];

export function metricPlanFields(plan?: MetricPlan): ProjectField[] {
  const fields: ProjectField[] = [
    { key: "metric", label: "指标名称" },
    { key: "threshold", label: "目标值", kind: "number", step: 0.000001 },
    { key: "unit", label: "指标单位" },
    { key: "comparison", label: "判定方向", options: Object.entries(comparison) },
    { key: "statistic", label: "目标统计口径", options: Object.entries(statistic) },
    { key: "baseline", label: "对照基线" },
    { key: "sample", label: "目标样本" },
    { key: "environment", label: "测试环境" },
  ];
  return plan
    ? fields.map((f) => ({ ...f, required: true, initial: String(plan[f.key as keyof MetricPlan]) }))
    : fields;
}

export function withMetric(fields: Record<string, string>) {
  const remaining = { ...fields };
  const metric: Record<string, string> = {};
  for (const { key } of metricPlanFields()) {
    metric[key] = remaining[key] ?? "";
    delete remaining[key];
  }
  if (!Object.values(metric).some(Boolean)) return remaining;
  const missing = metricPlanFields().find((f) => !metric[f.key]);
  if (missing) throw new ProjectFieldError(missing.key, "量化验收还需填写" + missing.label);
  return { ...remaining, measurement: { ...metric, threshold: Number(metric.threshold) } };
}

export function MetricPreview({ item }: { item: Handoff }) {
  const p = item.measurement;
  if (!p) return null;
  return (
    <section className="rounded-md border p-3 space-y-1" aria-label="测量方案与现场差异">
      <p>
        目标 · {p.metric} {statistic[p.statistic]} {comparison[p.comparison]} {p.threshold} {p.unit}
      </p>
      <p>
        基线 · {p.baseline} · {p.environment} · {p.sample}
      </p>
      {!item.site_checks?.length && <p>尚无现场实测。</p>}
      {item.site_checks?.map((check) => (
        <p key={check.id}>
          第 {check.item_revision} 版 · {result[check.outcome]}
          {check.observed_value != null && (
            <>
              {" "}
              · {check.statistic && statistic[check.statistic]} {check.observed_value} {check.unit} ·{" "}
              {check.environment} · {check.sample}
            </>
          )}
          {check.delta !== null && (
            <>
              {" "}
              · 实测减目标 {Number(check.delta.toPrecision(10))} {check.unit ?? p.unit}
            </>
          )}
          {(check.item_revision !== item.revision || check.plan_digest !== p.digest) && " · 历史记录"}
        </p>
      ))}
    </section>
  );
}

export function SiteObservation({
  item,
  signal,
  busy,
  write,
}: {
  item: Handoff;
  signal?: IntelligenceSignal;
  busy: boolean;
  write: Writer;
}) {
  const plan = item.measurement;
  if (!plan) return null;
  return (
    <details>
      <summary>记录验收实测</summary>
      <p>按现场实际情况填写。未选原文只能登记补证，换环境或样本需重定基线。</p>
      <ProjectForm
        key={plan.digest + item.revision + signal?.revision_id}
        busy={busy}
        fields={[
          {
            key: "observed_value",
            label: "实测值（" + plan.unit + "）",
            kind: "number",
            step: 0.000001,
            required: true,
          },
          {
            key: "statistic",
            label: "现场统计口径",
            options: Object.entries(statistic),
            initial: plan.statistic,
            required: true,
          },
          { key: "sample", label: "现场样本", initial: plan.sample, required: true },
          { key: "environment", label: "现场环境", initial: plan.environment, required: true },
          {
            key: "span",
            label: "实测原文",
            options: signal?.spans.map((s) => [s.id, s.text.slice(0, 120)]) ?? [],
          },
        ]}
        submit="核对现场实测"
        send={({ span, ...f }) => {
          const evidence = makeEvidence(signal, span);
          if (span && !evidence) throw new ProjectFieldError("span", "原文已变化，请重新选择");
          return write("/acceptance/" + item.id + "/measurements", {
            ...f,
            observed_value: Number(f.observed_value),
            ...(evidence ? { evidence } : {}),
          });
        }}
      />
    </details>
  );
}

export const impactFields: ProjectField[] = [
  { key: "effort_days", label: "新增人日", kind: "number", min: 0, step: 0.01 },
  { key: "additional_cost", label: "新增费用（元）", kind: "number", min: 0, step: 0.01 },
  { key: "delay_days", label: "工期延长（天）", kind: "number", min: 0, step: 1 },
  { key: "dependencies", label: "新增依赖" },
  { key: "acceptance_impact", label: "对原验收的影响" },
  { key: "scope_record_id", label: "已有内部批准单号（选填）" },
];
export function scopeChange({ scope_record_id, ...f }: Record<string, string>) {
  return {
    ...f,
    effort_days: Number(f.effort_days || 0),
    additional_cost: Number(f.additional_cost || 0),
    delay_days: Number(f.delay_days || 0),
    ...(scope_record_id ? { scope_record_id } : {}),
  };
}

export function ChangeConfirmation({
  change: c,
  item,
  attachments,
  busy,
  write,
  lead,
}: {
  change: Change;
  item?: Handoff;
  attachments: AttachmentRevision[];
  busy: boolean;
  write: Writer;
  lead: boolean;
}) {
  const allowed =
    lead && c.status === "approved" && c.item_revision != null && c.item_revision === item?.revision;
  const editPlan = c.field === "acceptance_criteria" && !!item?.signed_commitment;
  return (
    <>
      <p>
        {item?.signed_commitment && "标包 " + item.signed_commitment.package_key + " · "}
        {item?.title} · 原范围第 {c.item_revision ?? "—"} 版
        {c.effective_revision && " → 生效第 " + c.effective_revision + " 版"}
      </p>
      {c.effort_days != null && (
        <p>
          增加 {c.effort_days} 人日 · {c.additional_cost} 元 · 延长 {c.delay_days} 天
        </p>
      )}
      {c.dependencies && <p>依赖 · {c.dependencies}</p>}
      {c.acceptance_impact && <p>对原验收的影响 · {c.acceptance_impact}</p>}
      {c.scope_record_id && <p>内部批准单号 · {c.scope_record_id}</p>}
      {c.confirmation && (
        <blockquote>
          客户确认 · {c.confirmation.signer_name} ·{" "}
          {new Date(c.confirmation.confirmed_at).toLocaleString("zh-CN")} · 第 {c.confirmation.version}{" "}
          版附件
          <br />
          {c.confirmation.quote}
        </blockquote>
      )}
      {allowed && (
        <>
          <p>
            请在上方选项目来源。引用最新附件原句，包含签认人、标包、交付项、新约定及认可的费用和工期。登记后仅此项重开。
          </p>
          <ProjectForm
            key={c.id + attachments.map((a) => a.id).join("/")}
            busy={busy}
            fields={[
              { key: "signer_name", label: "变更签认人", required: true },
              { key: "confirmed_at", label: "客户确认时间", kind: "datetime-local", required: true },
              {
                key: "attachment_id",
                label: "变更确认件",
                options: attachments.map((a) => [a.id, a.filename + " · 第 " + a.version + " 版"]),
                required: true,
              },
              { key: "quote", label: "确认变更原文", kind: "textarea", required: true },
              ...(editPlan ? metricPlanFields(item?.measurement) : []),
            ]}
            submit="登记客户确认并重开本项"
            send={(f) =>
              write("/changes/" + c.id + "/confirm", {
                ...withMetric(f),
                item_revision: c.item_revision,
                confirmed_at: new Date(f.confirmed_at).toISOString(),
              })
            }
          />
        </>
      )}
    </>
  );
}
