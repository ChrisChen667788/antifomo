"use client";
import { useState } from "react";
import { useWorkspaceNavigation } from "./workspace-navigation";
import { commercialRequest } from "@/lib/api/commercial";
import { projectPath, sendJSON } from "@/lib/api/commercial-project";
import { intelligenceApi } from "@/lib/api/intelligence";
import type { EvidenceRef } from "@/lib/api/commercial-business";
import { ProjectForm, type ProjectField } from "./project-form";
import { useCommercialAction, useIdempotency } from "./use-commercial-action";
import { canEdit, Notice, secondaryClass } from "./ui";
import type { ProjectProps } from "./project-tools";

const sides = { current: "维持现状", competitor: "竞品", ours: "本方" };
const states = {
  supported: "现版支持",
  configured: "配置后可用",
  custom: "需定制",
  planned: "规划中",
  pending: "待核",
  unsupported: "当前不支持",
};
const columns = {
  version: "版本",
  sample: "样本编号或摘要",
  environment: "环境",
  load: "负载",
  metric: "指标名称",
  unit: "单位",
  value: "实测值",
};
type Side = keyof typeof sides;
type Input = Record<keyof typeof columns, string> & {
  side: Side;
  statistic: string;
  evidence: EvidenceRef;
  counter?: EvidenceRef;
  audience: string;
  expires_at: string;
  proof: string;
};
type Answer = {
  status: keyof typeof states;
  version: string;
  environment: string;
  alternative: string;
  prerequisites: string;
  audience: string;
  expires_at: string;
  evidence?: EvidenceRef;
};
export type Verification = {
  id: string;
  revision: number;
  state: string;
  preview?: string;
  blockers: string[];
  differences?: string[];
  fingerprint?: string;
  data?: {
    origin_id: string;
    origin_rev: number;
    question: string;
    input: string;
    expected: string;
    counterexample: string;
    decide_by: string;
    rows: Input[];
    answer?: Answer;
  };
};
type Props = ProjectProps & {
  origin: "meeting" | "competitor_objection";
  sourceId: string;
  revision: number;
  question: string;
};
const date = (x?: string) =>
  x
    ? new Date(new Date(x).getTime() - new Date(x).getTimezoneOffset() * 60000).toISOString().slice(0, 16)
    : "";
const stats = { p95: "P95", peak: "峰值", mean: "均值", rate: "比例", other: "其他（待核）" };

export function VerificationSummary({ item }: { item: Verification }) {
  const data = item.data;
  return (
    <div className="my-2 space-y-2 text-sm">
      <p>
        核实单 {item.id.slice(0, 8)} · 第 {item.revision} 版 · {data?.question ?? "原件已变化"}
      </p>
      {item.blockers.map((x) => (
        <p className="text-amber-800" key={x}>
          {x}
        </p>
      ))}
      {data && !!data.rows.length && (
        <div className="grid gap-2 lg:grid-cols-3">
          {(Object.keys(sides) as Side[]).map((side) => {
            const r = data.rows.find((row) => row.side === side);
            return (
              <section key={side} className="rounded border p-2">
                <strong>{sides[side]}</strong>
                {r ? (
                  <>
                    {Object.entries({ ...columns, statistic: "统计口径" }).map(([k, label]) => (
                      <p
                        key={k}
                        className={item.differences?.includes(k) ? "bg-amber-100 text-amber-950" : ""}
                      >
                        {label} ·{" "}
                        {k === "statistic"
                          ? stats[r.statistic as keyof typeof stats]
                          : r[k as keyof typeof columns]}
                      </p>
                    ))}
                    {[r.evidence, r.counter].map(
                      (e, i) =>
                        e && (
                          <details key={i}>
                            <summary className="cursor-pointer">
                              {i ? "反证" : "依据"} · 原段 {e.span_id.slice(0, 8)}
                            </summary>
                            <blockquote>{e.quote}</blockquote>
                          </details>
                        ),
                    )}
                  </>
                ) : (
                  <p>未纳入本次比较</p>
                )}
              </section>
            );
          })}
        </div>
      )}
      {data?.answer && (
        <p>
          产品核实 · {states[data.answer.status]} · 替代方法 {data.answer.alternative}
        </p>
      )}
      {item.preview && (
        <div className="rounded border bg-slate-50 p-3">
          <strong>销售转述预览 · 需另行签发</strong>
          <p className="whitespace-pre-wrap">{item.preview}</p>
        </div>
      )}
    </div>
  );
}

export function ProductVerification(props: Props) {
  const { token, space, opportunity, origin, sourceId, revision, question } = props;
  const nav = useWorkspaceNavigation();
  const api = projectPath(opportunity.id) + "/sales-development/verifications";
  const [pack, setPack] = useState<{
    items: Verification[];
    sources: { ref: EvidenceRef; title: string }[];
  }>();
  const [choice, select] = useState("");
  const { perform, busy, error, message, setMessage } = useCommercialAction(props);
  const idem = useIdempotency();
  const current = pack?.items.find((x) => x.id === choice);
  const old = current?.data;
  const [adding, add] = useState<Side[]>([]);
  const [respond, answer] = useState(false);
  async function load() {
    const result = await perform(() =>
      Promise.all([
        commercialRequest<{ items: Verification[] }>(api, token),
        intelligenceApi.signals(token, space.space_id),
      ]),
    );
    if (!result) {
      setPack(undefined);
      return;
    }
    const [list, signals] = result.value;
    const sources = signals.flatMap((s) =>
      s.spans
        .filter((p) => p.text.length <= 2000)
        .map((p) => ({
          ref: { signal_id: s.id, revision_id: s.revision_id, span_id: p.id, quote: p.text },
          title: s.title + " · " + p.text.slice(0, 68),
        })),
    );
    setPack({
      items: list.items.filter((x) => x.data?.origin_id === sourceId && x.data.origin_rev === revision),
      sources,
    });
    select("");
    add([]);
    answer(false);
  }
  const fields: ProjectField[] = [
    {
      key: "question",
      label: "要核实的决定",
      required: true,
      initial: old?.question ?? question.slice(0, 500),
    },
    { key: "input", label: "可复现的输入", required: true, initial: old?.input },
    { key: "expected", label: "期望的结果", required: true, initial: old?.expected },
    { key: "counterexample", label: "不成立的例子", required: true, initial: old?.counterexample },
    {
      key: "decide_by",
      label: "最晚决定时间",
      kind: "datetime-local",
      required: true,
      initial: date(old?.decide_by),
    },
  ];
  const refs: [string, string][] = [
    ["", "未选择"],
    ...(pack?.sources ?? []).map((s) => [s.ref.span_id, s.title] as [string, string]),
  ];
  const byId = (id: string) => pack?.sources.find((s) => s.ref.span_id === id)?.ref;
  const proof = (prefix: string, label: string, r?: Input | Answer): ProjectField[] => [
    {
      key: prefix + "evidence",
      label: label + "原段",
      options: refs,
      initial: r?.evidence?.span_id,
      required: prefix !== "answer",
    },
    {
      key: prefix + "audience",
      label: label + "披露范围",
      options: [
        ["internal", "仅内部"],
        ["customer", "允许向本客户披露"],
      ],
      initial: r?.audience ?? "internal",
      required: true,
    },
    {
      key: prefix + "expires",
      label: label + "有效至",
      kind: "datetime-local",
      required: true,
      initial: date(r?.expires_at),
    },
  ];
  for (const side of adding) {
    const p = sides[side],
      r = old?.rows.find((x) => x.side === side);
    for (const [k, label] of Object.entries(columns))
      fields.push({
        key: side + k,
        label: p + " · " + label,
        required: true,
        initial: r?.[k as keyof typeof columns],
      });
    fields.push(
      {
        key: side + "statistic",
        label: p + "统计口径",
        options: Object.entries(stats),
        required: true,
        initial: r?.statistic,
      },
      {
        key: side + "proof",
        label: p + "依据性质",
        options: [
          ["measurement", "实测报告"],
          ["promotion", "宣传材料"],
          ["statement", "主张"],
        ],
        required: true,
        initial: r?.proof,
      },
      ...proof(side, p, r),
      { key: side + "counter", label: p + "相反证据", options: refs, initial: r?.counter?.span_id },
    );
  }
  if (respond)
    fields.push(
      {
        key: "status",
        label: "产品核实结果",
        options: Object.entries(states),
        required: true,
        initial: old?.answer?.status,
      },
      { key: "version", label: "答复版本", required: true, initial: old?.answer?.version },
      { key: "environment", label: "答复环境", required: true, initial: old?.answer?.environment },
      { key: "alternative", label: "替代方法", required: true, initial: old?.answer?.alternative },
      { key: "prerequisites", label: "配置前提", initial: old?.answer?.prerequisites },
      ...proof("answer", "答复", old?.answer),
    );
  return (
    <div className="mt-2">
      <button className={secondaryClass} disabled={busy} onClick={load}>
        {pack ? "重新核对原件" : "产品核实与同条件比较"}
      </button>
      <Notice error={error} message={message} />
      {pack && (
        <>
          <button className={secondaryClass} onClick={() => setPack(undefined)}>
            收起
          </button>
          {pack.items.map((item) => (
            <div key={item.id}>
              <VerificationSummary item={item} />
              {nav.modern && item.state === "draft" && item.preview && <button
                type="button" className={secondaryClass}
                onClick={()=>nav.go({tab:"business",opportunityId:opportunity.id,section:"presales",tool:"review",
                  verificationId:item.id,assignmentId:undefined,caseId:undefined,bidId:undefined,rowId:undefined})}>
                去项目会审核实投入
              </button>}
              <button
                className={secondaryClass}
                onClick={() => {
                  select(item.id);
                  add(item.data?.rows.map((r) => r.side) ?? []);
                  answer(!!item.data?.answer && canEdit(space.role));
                }}
              >
                更新这份核实单
              </button>
            </div>
          ))}
          <fieldset className="my-3 flex flex-wrap gap-3">
            <legend>选填对照方案，可单独发起技术核实</legend>
            {(Object.keys(sides) as Side[]).map((s) => (
              <label key={s}>
                <input
                  type="checkbox"
                  checked={adding.includes(s)}
                  onChange={(e) => add(e.target.checked ? [...adding, s] : adding.filter((x) => x !== s))}
                />{" "}
                {sides[s]}
              </label>
            ))}
            {canEdit(space.role) && (
              <label>
                <input type="checkbox" checked={respond} onChange={(e) => answer(e.target.checked)} />{" "}
                录入产品答复
              </label>
            )}
          </fieldset>
          <ProjectForm
            key={choice}
            fields={fields}
            busy={busy}
            submit={old ? "保存新修订" : "提交核实单"}
            send={async (d) => {
              const support = (p: string) => ({
                audience: d[p + "audience"],
                expires_at: new Date(d[p + "expires"]).toISOString(),
                evidence: byId(d[p + "evidence"]),
              });
              const data = {
                origin_kind: origin,
                origin_id: sourceId,
                origin_rev: revision,
                expected_revision: current?.revision ?? 0,
                question: d.question,
                input: d.input,
                expected: d.expected,
                counterexample: d.counterexample,
                decide_by: new Date(d.decide_by).toISOString(),
                rows: adding.map((s) => ({
                  side: s,
                  ...Object.fromEntries(Object.keys(columns).map((k) => [k, d[s + k]])),
                  statistic: d[s + "statistic"],
                  proof: d[s + "proof"],
                  counter: byId(d[s + "counter"]),
                  ...support(s),
                })),
                answer: respond
                  ? {
                      ...support("answer"),
                      status: d.status,
                      version: d.version,
                      environment: d.environment,
                      alternative: d.alternative,
                      prerequisites: d.prerequisites ?? "",
                    }
                  : null,
              };
              const result = await perform(() =>
                commercialRequest<Verification>(
                  api,
                  token,
                  sendJSON({ ...data, idempotency_key: idem(data) }),
                ),
              );
              if (!result) return false;
              await load();
              setMessage("已保存核实单，未签发或对外发送。");
              return true;
            }}
          />
        </>
      )}
    </div>
  );
}
