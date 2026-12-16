"use client";
import { useWorkspaceNavigation } from "./workspace-navigation";
import { useState } from "react";
import { projectPath } from "@/lib/api/commercial-project";
import type { ProjectProps } from "./project-tools";
import { canReview, Field, fieldClass, Notice, secondaryClass } from "./ui";
import { Disclosure, useAuthorizedRead, post } from "./r8-radar-ui";
import { useCommercialAction, useIdempotency } from "./use-commercial-action";
import { ProjectForm, type ProjectField } from "./project-form";
export type Period = {
  internal_choice?: "renew" | "adjust" | "exit" | null;
  account_id: string;
  contract_id: string;
  contract_revision: number;
  contract_ref: string;
  period_start: string;
  period_end: string;
  note?: string;
  next_check?: string;
  sales_id?: string;
  owner_id?: string;
  notice_on: string | null;
  plan_revision: number;
  totals: { met: number; gap: number; unknown: number };
  missing_days: string[];
  decline: boolean;
  usage: {
    observed_on: string;
    active: number;
    eligible: number;
    evidence: string;
    corrected: boolean;
  }[];
  tickets: { id: string; revision: number; title: string; state: string }[];
  commitments: {
    id: string;
    title: string;
    finding: string;
    evidence?: string;
  }[];
  outcomes: {
    id: string;
    revision: number;
    metric: string;
    proof?: string;
    finding?: string;
    unit: string;
    before: number;
    after: number;
  }[];
  usage_diagnostics: {
    outside_period: number;
    duplicate: number;
    received: number;
    undated: number;
    invalid: number;
  };
};
type Revision = { id: string; revision: number; data: Period };
type Response = { preview: Period; basis: string; latest: Revision | null };
type Props = { props: ProjectProps; planId: string; today: string };
function date(day: string, offset: number) {
  const d = new Date(day + "T00:00:00Z");
  d.setUTCDate(d.getUTCDate() + offset);
  return d.toISOString().slice(0, 10);
}
const findings: Record<string, string> = {
  met: "已兑现",
  gap: "未兑现",
  unknown: "待核",
};
export function PeriodReadout({
  item: p,
  opportunityId,
  person,
}: {
  item: Period;
  opportunityId: string;
  person: (id?: string) => string;
}) {
  const stats = p.usage_diagnostics;
  const { go } = useWorkspaceNavigation();
  return (
    <div className="space-y-2">
      <h4>
        {p.contract_ref} · 第 {p.contract_revision} 版
      </h4>
      <p>
        {p.period_start} 至 {p.period_end}（止日不含） · 最晚通知{" "}
        {p.notice_on ?? "未核"}
      </p>
      <p>
        已兑现 {p.totals.met} · 未兑现 {p.totals.gap} · 待核 {p.totals.unknown}{" "}
        · 未结工单 {p.tickets.length}
      </p>
      {p.decline && <p>使用比例下降，待核使用障碍、流程变化与实际价值。</p>}
      {p.note && (
        <p>
          下次回访 {p.next_check} · 补证人 {person(p.owner_id)} · 销售{" "}
          {person(p.sales_id)} · {p.note}
        </p>
      )}
      <details>
        <summary>
          每日使用 · {p.usage.length} 日有记录，{p.missing_days.length} 日缺测
        </summary>
        <p>
          原始 {stats.received} · 重复 {stats.duplicate} · 跨期{" "}
          {stats.outside_period} · 缺日期 {stats.undated} · 口径不符{" "}
          {stats.invalid}
        </p>
        {p.usage.map((d) => (
          <p key={d.observed_on}>
            {d.observed_on} · {d.active} / {d.eligible} 人 · {d.evidence}
            {d.corrected && " · 补录"}
          </p>
        ))}
        {p.missing_days.map((d) => (
          <p key={d}>
            {d} · 使用未知，待 {person(p.owner_id)} 补证
          </p>
        ))}
      </details>
      <details>
        <summary>逐项核对承诺、成效与未结工单</summary>
        {p.commitments.map((c) => (
          <p key={c.id}>
            {c.title} · {findings[c.finding]} · {c.evidence ?? "未见本期凭证"}
          </p>
        ))}
        {p.outcomes.map((o) => (
          <p key={o.id}>
            {o.metric} · {o.before} → {o.after} {o.unit} · 已独立复核，第{" "}
            {o.revision} 版 · {o.proof} · {o.finding}
          </p>
        ))}
        {p.tickets.map((t) => (
          <p className="break-all" key={t.id}>
            <button
              type="button"
              className="cu-text-action"
              onClick={() =>
                go({
                  tab: "business",
                  opportunityId,
                  section: "delivery",
                  tool: "service",
                  caseId: t.id,
                })
              }
            >
              {t.title} · 第 {t.revision} 版 · 打开原工单
            </button>
          </p>
        ))}
      </details>
    </div>
  );
}
function Read({
  props,
  start,
  end,
  planId,
  today,
}: { start: string; end: string } & Props) {
  const url =
    projectPath(props.opportunity.id) + "/success-plans/" + planId + "/periods";
  const [version, choose] = useState("");
  const [correct, show] = useState(false);
  const query = new URLSearchParams({
    period_start: start,
    period_end: end,
    ...(version ? { revision: version } : {}),
  });
  const read = useAuthorizedRead<Response | Revision>(
    url + "?" + query,
    props.token,
    props,
  );
  const command = useCommercialAction(props),
    key = useIdempotency();
  const person = (id?: string) =>
    props.assignees.find((p) => p.user_id === id)?.name ??
    (id ? "原成员" : "交接发起人");
  const record = read.data;
  if (!record)
    return (
      <Notice
        error={read.error}
        message={read.busy ? "正在核对合同与期间…" : undefined}
      />
    );
  if ("revision" in record)
    return (
      <>
        <button
          type="button"
          className={secondaryClass}
          onClick={() => choose("")}
        >
          返回最新预览
        </button>
        <h4>已发交接第 {record.revision} 版</h4>
        <PeriodReadout
          opportunityId={props.opportunity.id}
          item={record.data}
          person={person}
        />
      </>
    );
  const p = record.preview;
  const fields: ProjectField[] = [
    {
      key: "sales_id",
      label: "销售接收人",
      options: props.assignees
        .filter((m) => m.persona === "sales")
        .map((m) => [m.user_id, m.name]),
      required: true,
    },
    {
      key: "next_check",
      label: "下次回访日期",
      kind: "date",
      required: true,
      initial: date(today, 3),
    },
    { key: "note", label: "待核原因与补证动作", required: true },
  ];
  if (correct)
    fields.push(
      {
        key: "observed_on",
        label: "需更正的观察日",
        kind: "date",
        required: true,
      },
      {
        key: "active",
        label: "实际活跃人数",
        kind: "number",
        min: 0,
        required: true,
      },
      {
        key: "eligible",
        label: "可用人数",
        kind: "number",
        min: 1,
        required: true,
      },
      { key: "evidence", label: "更正依据", required: true },
    );
  return (
    <>
      <PeriodReadout
        opportunityId={props.opportunity.id}
        item={p}
        person={person}
      />
      {record.latest && (
        <Field label="查阅历史交接">
          <select
            className={fieldClass}
            value={version}
            onChange={(e) => choose(e.target.value)}
          >
            <option value="">当前预览</option>
            {Array.from({ length: record.latest.revision }, (_, i) => (
              <option key={i + 1} value={i + 1}>
                已发第 {i + 1} 版
              </option>
            ))}
          </select>
        </Field>
      )}
      {canReview(props.space.role) &&
        ["service", "delivery"].includes(props.persona ?? "") && (
          <>
            <p>补证责任由你承担。发出后销售可在履约与续约中核对本版。</p>
            <label>
              <input
                type="checkbox"
                checked={correct}
                onChange={(e) => show(e.target.checked)}
              />{" "}
              补录或更正一天的使用数据
            </label>
            <ProjectForm
              key={String(correct) + record.basis}
              fields={fields}
              busy={command.busy}
              submit={record.latest ? "补发更正版" : "发出本期交接"}
              send={async (fields) => {
                const {
                  sales_id,
                  next_check,
                  note,
                  observed_on,
                  evidence,
                  active,
                  eligible,
                } = fields;
                const body = {
                  sales_id,
                  next_check,
                  note,
                  period_start: start,
                  period_end: end,
                  basis: record.basis,
                  expected_revision: record.latest?.revision ?? 0,
                  plan_revision: p.plan_revision,
                  adjustments: correct
                    ? [
                        {
                          observed_on,
                          evidence,
                          active: Number(active),
                          eligible: Number(eligible),
                        },
                      ]
                    : [],
                };
                const done = await command.perform(() =>
                  post<Revision>(url, props.token, {
                    ...body,
                    idempotency_key: key([url, body]),
                  }),
                );
                if (done) {
                  show(false);
                  choose(String(done.value.revision));
                }
                return !!done;
              }}
            />
            <Notice error={command.error} />
          </>
        )}
    </>
  );
}
function Editor(data: Props) {
  const [start, from] = useState(date(data.today, -6)),
    [end, to] = useState(date(data.today, 1));
  return (
    <>
      <div className="grid gap-2 sm:grid-cols-2">
        <Field label="观察起日（含）">
          <input
            className={fieldClass}
            type="date"
            value={start}
            onChange={(e) => from(e.target.value)}
          />
        </Field>
        <Field label="观察止日（不含）">
          <input
            className={fieldClass}
            type="date"
            value={end}
            onChange={(e) => to(e.target.value)}
          />
        </Field>
      </div>
      {start && end && start < end ? (
        <Read key={[start, end].join("/")} {...data} start={start} end={end} />
      ) : (
        <p>请选择有效观察区间。</p>
      )}
    </>
  );
}
export function SuccessPeriod(data: Props) {
  return (
    <Disclosure title="按合同期间交接给销售">
      <Editor {...data} />
    </Disclosure>
  );
}
