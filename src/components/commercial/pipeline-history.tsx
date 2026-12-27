"use client";
import { useState } from "react";
import type { EvidenceRef } from "@/lib/api/commercial-business";
import { commercialRequest } from "@/lib/api/commercial";
import { ProjectForm, type ProjectField } from "./project-form";
import {
  useCommercialAction,
  useIdempotency,
  type AuthBoundary,
} from "./use-commercial-action";
import { useAuthorizedRead } from "./r8-radar-ui";
import { Field, fieldClass, secondaryClass, Notice, buttonClass } from "./ui";
import { useWorkspaceUnsaved } from "./workspace-navigation";

const types: Record<string, string> = {
  intent: "意向预算",
  forecast: "预计签约额",
  signed: "已签金额",
  income: "财务确认收入",
  declined: "放弃或流失",
  deferred: "客户延期",
  pending: "客户未决",
};
const outlook: Record<string, string> = {
  likely: "较高",
  uncertain: "待核",
  unlikely: "较低",
};
const amounts = ["intent", "forecast", "signed", "income"];
const outcomes: Record<string, string> = {
  signed: "已签署",
  declined: "放弃或流失",
  deferred: "客户延期",
  pending: "客户未决",
  unknown: "待客户确认",
};
type Fact = {
  opportunity_id: string;
  expected_revision: number;
  kind: string;
  as_of: string;
  reason: string;
  confidence?: string;
  evidence: EvidenceRef;
  currency?: string;
  value?: string;
};
type Basis = { revision: number; sources: EvidenceRef[] };
type Money = { currency: string; value: string };
type Coordination = {
  actor_id?: string;
  actor_name?: string;
  manager_name?: string;
  last_transfer?: {
    manager_id: string;
    assignee_id: string;
    outcome: string;
    reason: string;
  };
  proof?: string;
  reason?: string;
  previous?: { owner_id: string | null; due_at: string | null };
};
export type Frozen = {
  outcome?: string;
  confidence?: string | null;
  facts?: Record<string, Fact>;
  actions?: {
    id: string;
    status: string;
    title: string;
    coordination: Coordination;
  }[];
  meetings?: number;
  amounts?: Record<string, Money | null>;
};
export type PairReport = {
  to_checkpoint?: string;
  review_on?: string;
  totals?: Record<string, Record<string, string>>;
  counts: {
    predicted?: number;
    hits?: number;
    known?: number;
    pending?: number;
    signed?: number;
    declined?: number;
    deferred?: number;
    external_updates?: number;
    internal_done?: number;
    overdue_unknown?: number;
  };
};
type Auth = AuthBoundary & { token: string; base: string };
function ProofEditor({
  auth,
  oid,
  day,
  add,
}: {
  auth: Auth;
  oid: string;
  day: string;
  add: (f: Fact) => void;
}) {
  const [kind, select] = useState("pending");
  const [source, setSource] = useState("");
  const [typedSignal, setSignal] = useState("");
  const read = useAuthorizedRead<Basis>(
    auth.base +
      "/pipeline?basis_for=" +
      encodeURIComponent(oid) +
      (source ? "&signal_id=" + encodeURIComponent(source) : ""),
    auth.token,
    auth,
  );
  const fields: ProjectField[] = [
    {
      key: "span",
      label: "已授权原文",
      required: true,
      options: read.data?.sources.map((s) => [s.span_id, s.quote]) ?? [],
    },
    {
      key: "as_of",
      label: "事实发生日",
      kind: "date",
      required: true,
      initial: day,
    },
    { key: "reason", label: "本次判断依据", required: true },
    { key: "confidence", label: "签约把握", options: Object.entries(outlook) },
  ];
  if (amounts.includes(kind))
    fields.push(
      {
        key: "currency",
        label: "币种",
        required: true,
        options: [
          ["CNY", "人民币"],
          ["USD", "美元"],
          ["EUR", "欧元"],
        ],
      },
      {
        key: "value",
        label: "原币金额（基本单位）",
        kind: "number",
        step: 0.01,
        min: 0,
        required: true,
      },
    );
  return (
    <div className="space-y-2">
      <details>
        <summary>补充同一已核标包的凭证</summary>
        <Field label="同包信号编号">
          <input
            className={fieldClass}
            value={typedSignal}
            onChange={(e) => setSignal(e.target.value)}
          />
        </Field>
        <button
          className={secondaryClass}
          type="button"
          onClick={() => setSource(typedSignal.trim())}
        >
          读取凭证
        </button>
      </details>
      <Notice error={read.error} />
      <Field label="事实口径">
        <select
          className={fieldClass}
          value={kind}
          onChange={(e) => select(e.target.value)}
        >
          {Object.entries(types).map(([k, v]) => (
            <option value={k} key={k}>
              {v}
            </option>
          ))}
        </select>
      </Field>
      {read.data && (
        <ProjectForm
          key={[kind, source, read.data.revision].join(":")}
          fields={fields}
          busy={false}
          submit="加入本周凭证"
          send={async ({
            span,
            confidence,
            as_of,
            reason,
            currency,
            value,
          }) => {
            const evidence = read.data?.sources.find((s) => s.span_id === span);
            if (!evidence || !read.data) return false;
            add({
              opportunity_id: oid,
              kind,
              expected_revision: read.data.revision,
              as_of,
              reason,
              confidence: confidence || undefined,
              evidence,
              currency,
              value,
            });
            return true;
          }}
        />
      )}
    </div>
  );
}
export function CheckpointEditor({
  auth,
  items,
  day,
  saved,
}: {
  auth: Auth;
  items: { opportunity_id: string; title: string }[];
  day: string;
  saved: (id: string) => void;
}) {
  const [selected, pick] = useState("");
  const [expanded, setExpanded] = useState(false);
  const [facts, stage] = useState<Fact[]>([]);
  const key = useIdempotency(),
    action = useCommercialAction(auth);
  useWorkspaceUnsaved(!!facts.length);
  return (
    <details
      className="rounded border p-3"
      onToggle={(e) => setExpanded(e.currentTarget.open)}
    >
      <summary className="cursor-pointer">附新凭证冻结判断</summary>
      <p>
        缺少新凭证时沿用上次可读判断。签约与财务确认各自登记，会议或交件不算签约。
      </p>
      <Field label="选择凭证所属商机">
        <select
          className={fieldClass}
          value={selected}
          onChange={(e) => pick(e.target.value)}
        >
          <option value="">选择商机</option>
          {expanded &&
            items.map((it) => (
              <option value={it.opportunity_id} key={it.opportunity_id}>
                {it.title}
              </option>
            ))}
        </select>
      </Field>
      {selected && (
        <ProofEditor
          key={selected}
          auth={auth}
          day={day}
          oid={selected}
          add={(f) =>
            stage((list) => [
              ...list.filter(
                (i) =>
                  i.opportunity_id !== f.opportunity_id || i.kind !== f.kind,
              ),
              f,
            ])
          }
        />
      )}
      {facts.map((f) => (
        <p key={f.opportunity_id + f.kind}>
          {items.find((i) => i.opportunity_id === f.opportunity_id)?.title} ·{" "}
          {types[f.kind]} · {f.value} {f.currency} · {f.reason}{" "}
          <button
            className="cu-text-action"
            onClick={() => stage((list) => list.filter((v) => v !== f))}
          >
            移除
          </button>
        </p>
      ))}
      <button
        className={buttonClass}
        disabled={!facts.length || action.busy}
        onClick={async () => {
          const result = await action.perform(() =>
            commercialRequest<{ id: string }>(
              auth.base + "/checkpoints",
              auth.token,
              {
                method: "POST",
                body: JSON.stringify({ facts, idempotency_key: key(facts) }),
              },
            ),
          );
          if (result) {
            stage([]);
            saved(result.value.id);
          }
        }}
      >
        保存含凭证的基线（{facts.length}）
      </button>
      <Notice error={action.error} />
    </details>
  );
}
export function SnapshotTotals({ report }: { report: PairReport }) {
  const c = report.counts;
  return (
    <section className="space-y-2" aria-label="两次冻结对照">
      <p>
        复核日 {report.review_on} · 可比商机中已知结果 {c.known} 笔，已签{" "}
        {c.signed}，放弃或流失 {c.declined}，延期 {c.deferred}，仍未决{" "}
        {c.pending}。
      </p>
      <p>
        我方已完成 {c.internal_done} 项 · 新增外部依据 {c.external_updates} 项 ·
        逾期且客户未定 {c.overdue_unknown} 笔
      </p>
      <p>
        {c.predicted
          ? "可核对预测 " +
            c.hits +
            " / " +
            c.predicted +
            "（" +
            (((c.hits ?? 0) / c.predicted) * 100).toFixed(1) +
            "%）"
          : "缺少可核对预测，不计算命中率。"}
      </p>
      <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
        {amounts.map((k) => (
          <div key={k} className="rounded border p-2">
            <h4>{types[k]}</h4>
            <p>
              {Object.entries(report.totals?.[k] ?? {})
                .map(([currency, value]) => value + " " + currency)
                .join(" · ") || "未核，缺少对应凭证"}
            </p>
          </div>
        ))}
      </div>
    </section>
  );
}
export function FrozenDetails({
  row,
}: {
  row: Frozen & { before?: Frozen | null; change: string };
}) {
  const count = row.actions?.filter((a) => a.status === "completed").length;
  return (
    <details className="my-2">
      <summary>
        {row.change === "added" ? "新增 · " : ""}
        {outcomes[row.outcome ?? "unknown"]} · 我方完成 {count ?? "未知"} · 会谈{" "}
        {row.meetings ?? "未知"}
      </summary>
      <p>
        签约把握 · {outlook[row.before?.confidence ?? ""] ?? "未核"} →{" "}
        {outlook[row.confidence ?? ""] ?? "未核"}
      </p>
      {row.actions?.map((a) => (
        <p key={a.id}>
          {a.title} ·{" "}
          {a.coordination.proof || a.coordination.reason || "待补产物"}
          {a.coordination.actor_id &&
            " · 协调人 " + (a.coordination.actor_name ?? "原经办人")}
          {a.coordination.last_transfer &&
            " · 发起人 " +
              (a.coordination.manager_name ?? "原主管") +
              " · " +
              ({ accept: "已接手", return: "已退回", cancel: "已撤销" }[
                a.coordination.last_transfer.outcome
              ] ?? "待核") +
              " · " +
              a.coordination.last_transfer.reason}
        </p>
      ))}
      {amounts.map((k) => (
        <span className="mr-3" key={k}>
          {types[k]}{" "}
          {row.amounts?.[k]
            ? row.amounts[k]!.value + " " + row.amounts[k]!.currency
            : "未核"}
        </span>
      ))}
      {!Object.keys(row.facts ?? {}).length && (
        <p>没有可读的新凭证，不能据此升级判断。</p>
      )}
      {Object.values(row.facts ?? {}).map((f) => (
        <details key={f.kind}>
          <summary>
            {types[f.kind]} · {f.as_of} · {f.reason}
          </summary>
          <blockquote>{f.evidence.quote}</blockquote>
          <p className="break-all">
            原件修订 {f.evidence.revision_id} · 原段 {f.evidence.span_id}
          </p>
        </details>
      ))}
    </details>
  );
}
