"use client";
import { useEffect, useState } from "react";
import { intelligenceApi, IntelligenceSignal } from "@/lib/api/intelligence";
import { casesApi, type ServiceCase } from "@/lib/api/commercial-service-cases";
import { ProjectForm, ProjectField } from "./project-form";
import { useCommercialAction, AuthBoundary } from "./use-commercial-action";
import { Field, fieldClass, Notice } from "./ui";

const capabilities = {
  crm: "CRM 写回",
  mobile_offline: "跨设备离线",
  memos: "MemOS",
  memmy: "Memmy",
  harness: "候选执行框架",
};
const outcomes = {
  hold: "暂缓",
  revise: "调整后复测",
  scoped_trial: "同意限域试用",
  exit: "退出",
};
const taskRoles: Record<string, string> = {
  sales: "销售",
  sa: "售前",
  delivery: "交付",
  service: "服务",
};
const grades = {
  correct: "正确引用或正确补证",
  wrong: "错引或无据断言",
  insufficient: "遗漏已有依据",
};
export type TrialComparison = {
  id: string;
  question: string;
  source: { quote: string };
  outputs: { A: string; B: string };
  votes_received: number;
  can_vote: boolean;
  completed: boolean;
  methods?: Record<string, string>;
  measurements?: Record<
    string,
    { latency_ms: number | null; cost_fen: number | null }
  >;
  votes?: { A: keyof typeof grades; B: keyof typeof grades; role: string }[];
};
export type OptionResult = {
  capability: keyof typeof capabilities;
  choice: keyof typeof outcomes;
  reason: string;
};
type Measurement = { known: number; total: number };
export type ComparisonMetric = {
  customer: string;
  provider: string;
  provenance: string;
  task_role: string;
  pairs: number;
  opportunities: string[];
  arms: Record<
    string,
    {
      correct: number;
      wrong: number;
      insufficient: number;
      votes: number;
      latency_ms: Measurement;
      cost_fen: Measurement;
    }
  >;
};
function mean(m: Measurement, n: number, unit: string) {
  return (
    (m.known
      ? (m.total / m.known).toLocaleString("zh-CN", {
          maximumFractionDigits: 2,
        }) +
        " " +
        unit
      : "未知") +
    "（已测 " +
    m.known +
    "/" +
    n +
    "）"
  );
}
type Data = Record<string, string>;
type Fields = ProjectField[];
const text = (key: string, label: string, required = true): ProjectField => ({
  key,
  label,
  required,
});
const choice = (
  key: string,
  label: string,
  opts: Record<string, string>,
): ProjectField => ({ ...text(key, label), options: Object.entries(opts) });
const count = (key: string, label: string): ProjectField => ({
  key,
  label,
  kind: "number",
  min: 0,
});
const numberOrNull = (v: string) => (v ? Number(v) : null);

export function PilotOptions({
  token,
  projects,
  revision,
  active,
  mine,
  manager,
  busy,
  comparisons,
  metrics,
  decisions,
  post,
  ...auth
}: AuthBoundary & {
  token: string;
  projects: { id: string; title: string; signal_id: string }[];
  revision: number;
  active: boolean;
  mine: boolean;
  manager: boolean;
  busy: boolean;
  comparisons: TrialComparison[];
  metrics: ComparisonMetric[];
  decisions: OptionResult[];
  post: (
    path: string,
    body: Record<string, unknown>,
    notice: string,
  ) => Promise<boolean>;
}) {
  const [oid, setOid] = useState("");
  const [signal, setSignal] = useState<IntelligenceSignal>();
  const [caseList, setCaseList] = useState<ServiceCase[]>([]);
  const { perform, error } = useCommercialAction(auth);
  const project = projects.find((p) => p.id === oid);
  useEffect(() => {
    let current = true;
    if (project?.signal_id)
      void perform(() => intelligenceApi.signal(token, project.signal_id)).then(
        (r) => {
          if (current) setSignal(r?.value);
        },
      );
    return () => {
      current = false;
    };
  }, [project?.signal_id, perform, token]);
  useEffect(() => {
    let current = true;
    if (manager && oid)
      void perform(() => casesApi.list(token, oid)).then((r) => {
        if (current)
          setCaseList(
            (r?.value.items ?? []).filter(
              (c) =>
                c.data.crm?.synced &&
                c.data.crm.intent?.status === "applied" &&
                c.data.crm.intent?.settled_via === "lookup" &&
                !!c.data.crm.intent.receipt_id &&
                (Array.from(c.data.crm.intent.receipt_id).length !== 240 || c.data.crm.intent.receipt_id_complete) &&
                c.data.crm.intent.last_lookup?.status !== "unverified",
            ),
          );
      });
    return () => {
      current = false;
    };
  }, [oid, manager, perform, token]);
  const optionFields: Fields = [
    choice("capability", "能力", capabilities),
    choice("choice", "本次决定", outcomes),
    text("reason", "理由与适用范围"),
    text("authorization", "授权人及授权记录（试用时填写）", false),
    count("loss", "已测损失分钟数"),
    count("lost_notes", "现场丢稿次数"),
    text("loss_receipt", "现场丢稿凭据编号", false),
    text("owner_consent", "草稿本人同意记录编号", false),
    count("retention", "获准保留分钟数（最多 1440）"),
    {
      ...text("recovery_fields", "获准未签字段", false),
      options: [["follow_up_owner", "跟进人"], ["unknowns", "待核问题"], ["both", "跟进人和待核问题"]],
    },
    text("field_map", "CRM 沙箱字段映射", false),
    {
      ...text("crm_case_id", "已对账的工单与回执", false),
      options: caseList
        .filter((c) => c.opportunity_id === oid)
        .map((c) => [
          c.id,
          c.data.title + " · " + c.data.crm.intent?.receipt_id,
        ]),
    },
  ];
  const sampleFields: Fields = [
    choice("capability", "候选提供方", {
      memos: "MemOS",
      memmy: "Memmy",
      harness: "候选执行框架",
    }),
    choice("task_role", "对照岗位", taskRoles),
    choice("provenance", "采样方式", {
      rehearsal: "隔离回放",
      observed: "获准环境实际测量",
    }),
    text("question", "同一岗位问题"),
    {
      ...text("span", "金标所在原文段落"),
      options: (signal?.spans ?? []).map((s) => [s.id, s.text.slice(0, 100)]),
    },
    text("quote", "原文中用于判断的准确引文"),
    ...["baseline", "candidate"].flatMap((side): Fields => {
      const name = side === "baseline" ? "当前方法" : "候选方法";
      return [
        { ...text(side, name + "的答复"), kind: "textarea" },
        count(side + "_ms", name + "耗时（毫秒）"),
        count(side + "_fen", name + "单任务费用（人民币分）"),
      ];
    }),
  ];
  function common(d: Data, side: string) {
    return {
      answer: d[side],
      latency_ms: numberOrNull(d[side + "_ms"]),
      cost_fen: numberOrNull(d[side + "_fen"]),
    };
  }
  return (
    <details className="my-3 rounded-lg border p-3">
      <summary>逐项评估 CRM、离线与记忆增强</summary>
      <Notice error={error} />
      {metrics.map((row) => (
        <section
          key={[row.customer, row.provider, row.provenance, row.task_role].join(
            "/",
          )}
          className="my-2 rounded border p-2"
        >
          <h4>
            {row.opportunities
              .map((id) => projects.find((p) => p.id === id)?.title ?? id)
              .join("、")}{" "}
            · {taskRoles[row.task_role] ?? "历史未登记岗位"} · {row.provider} ·{" "}
            {row.provenance === "observed" ? "实际测量" : "隔离回放"}
          </h4>
          <p>同客户对照 {row.pairs} 题</p>
          {Object.entries(row.arms).map(([name, a]) => (
            <p key={name}>
              {name === "current" ? "当前方法" : name} · 正确 {a.correct}/
              {a.votes}，错引 {a.wrong}/{a.votes}，遗漏 {a.insufficient}/
              {a.votes} · 平均耗时 {mean(a.latency_ms, row.pairs, "毫秒")} ·
              单任务平均费用 {mean(a.cost_fen, row.pairs, "分")}
            </p>
          ))}
        </section>
      ))}
      {decisions.map((d, i) => (
        <p key={i}>
          {capabilities[d.capability]} · {outcomes[d.choice]} · {d.reason}
        </p>
      ))}
      {(mine || manager) && (
        <Field label="本次评估项目">
          <select
            className={fieldClass}
            value={oid}
            onChange={(e) => {
              setSignal(undefined);
              setCaseList([]);
              setOid(e.target.value);
            }}
          >
            <option value="">选择试点项目</option>
            {projects.map((p) => (
              <option key={p.id} value={p.id}>
                {p.title}
              </option>
            ))}
          </select>
        </Field>
      )}
      {mine && active && signal && project?.signal_id === signal.id && (
        <details>
          <summary>登记同一来源的两份结果</summary>
          <ProjectForm
            key={project.id + signal.revision_id}
            fields={sampleFields}
            busy={busy}
            submit="匿名提交两份答复"
            send={(d) =>
              post(
                "option-comparisons",
                {
                  expected_revision: revision,
                  opportunity_id: oid,
                  capability: d.capability,
                  task_role: d.task_role,
                  provenance: d.provenance,
                  question: d.question,
                  source: {
                    signal_id: signal.id,
                    revision_id: signal.revision_id,
                    span_id: d.span,
                    quote: d.quote,
                  },
                  baseline: common(d, "baseline"),
                  candidate: common(d, "candidate"),
                },
                "已登记，等待两位独立评审。",
              )
            }
          />
        </details>
      )}
      {comparisons.map((c) => (
        <article key={c.id} className="my-3 border-t py-2">
          <h4>{c.question}</h4>
          <blockquote>核对原文 · {c.source.quote}</blockquote>
          {(["A", "B"] as const).map((k) => (
            <p key={k}>
              {k} · {c.outputs[k]}{" "}
              {c.completed && c.methods && c.measurements && (
                <small>
                  （{c.methods[k]}，{c.measurements[k].latency_ms ?? "未知"}{" "}
                  毫秒，{c.measurements[k].cost_fen ?? "未知"} 分）
                </small>
              )}
            </p>
          ))}
          <p>已独评 {c.votes_received}/2 人</p>
          {c.votes?.map((v) => (
            <p key={v.role}>
              {v.role} · A {grades[v.A]} · B {grades[v.B]}
            </p>
          ))}
          {active && mine && c.can_vote && (
            <ProjectForm
              fields={[
                choice("a", "评 A", grades),
                choice("b", "评 B", grades),
                text("reason", "核对理由"),
              ]}
              busy={busy}
              submit="提交独立评审"
              send={(d) =>
                post(
                  "option-votes",
                  { ...d, comparison_id: c.id, expected_revision: revision },
                  "评审已登记。",
                )
              }
            />
          )}
        </article>
      ))}
      {manager && oid && (
        <details>
          <summary>记录单项能力决定</summary>
          <p className="my-2 text-sm text-slate-500">
            跨设备试用须核对现场丢稿、重录人分钟和本人授权。仅填凭据编号，请勿粘贴业务原文。登记决定不会开启同步。
          </p>
          <ProjectForm
            key={oid}
            fields={optionFields}
            busy={busy}
            submit="保存单项决定"
            send={({ loss, lost_notes, loss_receipt, owner_consent, retention, recovery_fields, ...d }) => {
              const mobile = d.capability === "mobile_offline" && d.choice === "scoped_trial";
              const crm =
                d.capability === "crm"
                  ? caseList.find(
                      (c) => c.id === d.crm_case_id && c.opportunity_id === oid,
                    )
                  : undefined;
              return post(
                "option-decisions",
                {
                  ...d,
                  opportunity_id: oid,
                  expected_revision: revision,
                  crm_case_id: crm?.id ?? null,
                  idempotency_receipt: crm?.data.crm.intent?.request_id ?? "",
                  reconciliation_receipt:
                    crm?.data.crm.intent?.receipt_id ?? "",
                  measured_loss_minutes: numberOrNull(loss),
                  ...(mobile ? {
                    mobile_evidence: {
                      lost_notes: Number(lost_notes),
                      receipt: loss_receipt,
                      owner_consent,
                      retention_minutes: Number(retention),
                      fields: recovery_fields === "both" ? ["follow_up_owner", "unknowns"] : [recovery_fields],
                    },
                  } : {}),
                },
                "决定已登记。",
              );
            }}
          />
        </details>
      )}
    </details>
  );
}
