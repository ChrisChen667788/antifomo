"use client";
import { PolicySourceChange } from "./policy-source-change";
import { FieldChecks } from "./field-checks";
import { useEffect, useState } from "react";
import { commercialRequest } from "@/lib/api/commercial";
import type { EvidenceRef } from "@/lib/api/commercial-business";
import { ProjectRecord, projectPath, sendJSON } from "@/lib/api/commercial-project";
import { intelligenceApi, IntelligenceSignal } from "@/lib/api/intelligence";
import { ProjectProps } from "./project-tools";
import { ProjectForm } from "./project-form";
import { useCommercialAction, useIdempotency } from "./use-commercial-action";
import { canReview, Field, fieldClass, Notice, Panel } from "./ui";

const dimensions = {
  region: "地域",
  subject: "申报主体",
  industry: "行业",
  window: "申报窗口",
  materials: "申报材料",
};
type Dimension = keyof typeof dimensions;
const labels = { met: "符合", unknown: "待核", failed: "不符合" };
type Criterion = {
  dimension: Dimension;
  state: keyof typeof labels;
  reason: string;
  span_id?: string;
  owner_id?: string;
  quote?: string;
  proof_refs?: EvidenceRef[];
  counter_refs?: EvidenceRef[];
  reconfirmed?: boolean;
};
type Applicant = { id: string; name: string; revision: number; branch: boolean };
type Policy = ProjectRecord<{
  applicant_id?: string;
  signal_id?: string;
  valid_until?: string;
  window_end?: string;
  window_end_time?: string;
  window_tz?: string;
  subject: string;
  region: string;
  industry: string;
  as_of: string;
  criteria: Criterion[];
  outcome: string;
}> & { needs_source_review?: boolean };
export function ProjectPolicy(props: ProjectProps) {
  return (
    <PolicySheet
      key={[props.token, props.space.space_id, props.opportunity.id].join("/")}
      {...props}
    />
  );
}

function PolicySheet(props: ProjectProps) {
  const { token, space, opportunity: o, assignees } = props;
  const [applicants, setApplicants] = useState<Applicant[]>([]);
  const [chosen, choose] = useState("");
  const applicant = applicants.find((a) => a.id === chosen);
  const base = projectPath(o.id) + "/policy-checks";
  const [signals, setSignals] = useState<IntelligenceSignal[]>([]),
    [selected, setSelected] = useState(""),
    [checks, setChecks] = useState<Policy[]>([]);
  const [sourceChanges, setSourceChanges] = useState<Record<string, number>>({});
  const { perform, busy, error, setError } = useCommercialAction(props);
  const idem = useIdempotency();
  const initial = () =>
    Object.keys(dimensions).map(
      (key) => ({ dimension: key as Dimension, state: "unknown", reason: "" }) as Criterion,
    );
  const [criteria, setCriteria] = useState(initial);
  useEffect(() => {
    void perform(() =>
      Promise.all([
        intelligenceApi.signals(token, space.space_id),
        commercialRequest<{ items: Policy[]; applicants?: Applicant[] }>(base, token),
      ]),
    ).then((res) => {
      if (res) {
        setSignals(res.value[0]);
        setApplicants(res.value[1].applicants ?? []);
        setChecks(res.value[1].items);
      }
    });
  }, [perform, base, token, space.space_id]);
  const policies = signals.filter((s) => s.kind === "policy");
  const source = policies.find((s) => s.id === selected);
  const previous = checks.find(
    (c) => c.data.signal_id === selected && c.data.applicant_id === chosen,
  );
  const evidence = signals.flatMap((s) => {
    if (!applicant || !["procurement", "company"].includes(s.kind)) return [];
    const names = new Set(
      s.spans.flatMap((line) =>
        Array.from(
          line.text.matchAll(
            /(?:^|[\n；;。])\s*(?:申报主体|客户全称|企业名称|采购人|申请人)\s*[:：]\s*([^\n；;。]+)/g,
          ),
          (m) => m[1].trim(),
        ),
      ),
    );
    if (names.size !== 1 || !names.has(applicant.name)) return [];
    return s.spans.map((line) => ({
      title: s.title,
      ref: {
        signal_id: s.id,
        revision_id: s.revision_id,
        span_id: line.id,
        quote: line.text.slice(0, 2000),
      },
    }));
  });
  function change(i: number, patch: Partial<Criterion>) {
    setCriteria((prev) =>
      prev.map((v, index) => (index === i ? { ...v, reconfirmed: false, ...patch } : v)),
    );
  }
  return (
    <Panel title="政策适用核对">
      <Notice error={error} />
      {canReview(space.role) && (
        <details>
          <summary>按主体核对政策</summary>
          <Field label="政策原文">
            <select
              className={fieldClass}
              value={selected}
              onChange={(e) => {
                setSelected(e.target.value);
                setCriteria(initial());
              }}
            >
              <option value="">选择政策来源</option>
              {policies.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.title}
                </option>
              ))}
            </select>
          </Field>
          {source && applicants.length > 0 && (
            <Field label="实际申报主体">
              <select
                className={fieldClass}
                value={chosen}
                disabled={busy}
                onChange={(e) => {
                  choose(e.target.value);
                  setCriteria(initial());
                  setError("");
                }}
              >
                <option value="">选择项目客户或下属主体</option>
                {applicants.map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.name} · {a.branch ? "下属主体" : "项目客户"}
                  </option>
                ))}
              </select>
            </Field>
          )}
          {source && (!applicants.length || applicant) && (
            <>
              {applicant && (
                <p role="status" className="mt-3 text-sm">
                  {applicant.name} · 客户档案第 {applicant.revision} 版
                  {previous ? " · 已有核对，保存前请逐项复核" : ""}
                  {!evidence.length && " · 暂无唯一标明该主体全称的客户证明。请把缺件派给核实人。"}
                </p>
              )}
              {!applicant && <p>旧版核对仅供补件，不可用于推进申报。</p>}
              {criteria.map((c, i) => (
                <fieldset
                  className="my-3 grid gap-3 border-t border-slate-200 pt-3 sm:grid-cols-2"
                  key={c.dimension}
                >
                  <legend className="font-semibold">{dimensions[c.dimension]}</legend>
                  <Field label={dimensions[c.dimension] + "结论"}>
                    <select
                      className={fieldClass}
                      value={c.state}
                      onChange={(e) => change(i, { state: e.target.value as Criterion["state"] })}
                    >
                      {Object.entries(labels).map(([s, l]) => (
                        <option key={s} value={s}>
                          {l}
                        </option>
                      ))}
                    </select>
                  </Field>
                  <Field label={dimensions[c.dimension] + "原文"}>
                    <select
                      className={fieldClass}
                      value={c.span_id ?? ""}
                      onChange={(e) => change(i, { span_id: e.target.value })}
                    >
                      <option value="">未定位原文</option>
                      {source.spans.map((s) => (
                        <option key={s.id} value={s.id}>
                          {s.text.slice(0, 120)}
                        </option>
                      ))}
                    </select>
                  </Field>
                  {applicant &&
                    c.dimension !== "window" &&
                    (["proof_refs", "counter_refs"] as const).map((key) => (
                      <Field
                        key={key}
                        label={
                          dimensions[c.dimension] + (key === "proof_refs" ? "客户证明" : "反证")
                        }
                      >
                        <select
                          className={fieldClass}
                          value={c[key]?.[0]?.span_id ?? ""}
                          onChange={(e) => {
                            const selected = evidence.find((p) => p.ref.span_id === e.target.value);
                            change(i, {
                              [key]: selected ? [selected.ref] : [],
                              reconfirmed: false,
                            });
                          }}
                        >
                          <option value="">未取得</option>
                          {evidence.map(({ title, ref }) => (
                            <option key={ref.span_id} value={ref.span_id}>
                              {title} · {ref.quote.slice(0, 120)}
                            </option>
                          ))}
                        </select>
                      </Field>
                    ))}
                  {c.span_id && (
                    <details className="sm:col-span-2">
                      <summary>查看{dimensions[c.dimension]}适用或排除原句</summary>
                      <p>{source.spans.find((s) => s.id === c.span_id)?.text}</p>
                    </details>
                  )}
                  {previous && c.state !== "unknown" && (
                    <label>
                      <input
                        type="checkbox"
                        checked={c.reconfirmed ?? false}
                        onChange={(e) => change(i, { reconfirmed: e.target.checked })}
                      />
                      已按当前材料复核{dimensions[c.dimension]}
                    </label>
                  )}
                  <Field label={dimensions[c.dimension] + "判断依据"}>
                    <input
                      className={fieldClass}
                      value={c.reason}
                      onChange={(e) => change(i, { reason: e.target.value })}
                    />
                  </Field>
                  {c.state === "unknown" && (
                    <Field label={dimensions[c.dimension] + "核实人"}>
                      <select
                        className={fieldClass}
                        value={c.owner_id ?? ""}
                        onChange={(e) => change(i, { owner_id: e.target.value })}
                      >
                        <option value="">待分派</option>
                        {assignees.map((a) => (
                          <option key={a.user_id} value={a.user_id}>
                            {a.name}
                          </option>
                        ))}
                      </select>
                    </Field>
                  )}
                </fieldset>
              ))}
              <ProjectForm
                key={source.id + chosen}
                busy={busy}
                submit="保存政策核对"
                fields={[
                  ...(!applicant
                    ? [{ key: "subject", label: "实际申报主体", required: true }]
                    : []),
                  { key: "region", label: "主体所在地域", required: true },
                  { key: "industry", label: "所属行业", required: true },
                  { key: "as_of", label: "核对日期", kind: "date", required: true },
                  { key: "window_start", label: "正式申报起日", kind: "date" },
                  { key: "window_end", label: "正式申报止日", kind: "date" },
                  ...(applicant
                    ? [
                        {
                          key: "window_tz",
                          label: "申报时区",
                          options: [
                            ["Asia/Shanghai", "北京时间"],
                            ["UTC", "UTC"],
                          ] as const,
                          initial: "Asia/Shanghai",
                          required: true,
                        },
                        {
                          key: "window_end_time",
                          label: "原文截止时分",
                          placeholder: "如 17:30，按日截止时留空",
                        },
                        { key: "valid_until", label: "政策有效期至", kind: "date" as const },
                        {
                          key: "valid_span_id",
                          label: "政策有效期原段",
                          options: source.spans.map((s) => [s.id, s.text.slice(0, 120)] as const),
                        },
                      ]
                    : []),
                ]}
                send={async (fields) => {
                  if (
                    criteria.some((c) => !c.reason.trim() || (c.state !== "unknown" && !c.span_id))
                  ) {
                    setError("请为每个维度写明依据，确定性结论还需定位政策原文。");
                    return false;
                  }
                  if (applicant && criteria.some((c) => c.state === "unknown" && !c.owner_id)) {
                    setError("请为每项待核条件指定核实人。");
                    return false;
                  }
                  if (
                    applicant &&
                    criteria.some(
                      (c) =>
                        c.dimension !== "window" &&
                        ((c.state === "met" && (!c.proof_refs?.length || c.counter_refs?.length)) ||
                          (c.state === "failed" &&
                            (!c.counter_refs?.length || c.proof_refs?.length))),
                    )
                  ) {
                    setError("符合需有客户证明，不符合需有反证。正反证据同时存在时请转待核。");
                    return false;
                  }
                  if (previous && criteria.some((c) => c.state !== "unknown" && !c.reconfirmed)) {
                    setError("请对本次作出判断的每项条件勾选复核。");
                    return false;
                  }
                  const data = {
                    subject: applicant?.name ?? fields.subject,
                    ...(applicant
                      ? {
                          applicant_id: applicant.id,
                          applicant_revision: applicant.revision,
                          expected_revision: previous?.revision ?? 0,
                          window_tz: fields.window_tz,
                          window_end_time: fields.window_end_time || undefined,
                          valid_until: fields.valid_until || undefined,
                          valid_span_id: fields.valid_span_id || undefined,
                        }
                      : {}),
                    region: fields.region,
                    industry: fields.industry,
                    as_of: fields.as_of,
                    ...(fields.window_start ? { window_start: fields.window_start } : {}),
                    ...(fields.window_end ? { window_end: fields.window_end } : {}),
                    signal_id: source.id,
                    revision_id: source.revision_id,
                    criteria: criteria.map((c) => ({
                      dimension: c.dimension,
                      proof_refs: c.proof_refs,
                      counter_refs: c.counter_refs,
                      reconfirmed: c.reconfirmed,
                      state: c.state,
                      reason: c.reason.trim(),
                      ...(c.span_id
                        ? {
                            span_id: c.span_id,
                            quote: source.spans
                              .find((s) => s.id === c.span_id)
                              ?.text.slice(0, 2000),
                          }
                        : {}),
                      ...(c.state === "unknown" && c.owner_id ? { owner_id: c.owner_id } : {}),
                    })),
                  };
                  const res = await perform(() =>
                    commercialRequest<Policy>(
                      base,
                      token,
                      sendJSON({ ...data, idempotency_key: idem(data) }),
                    ),
                  );
                  if (res) {
                    setChecks((prev) => [res.value, ...prev.filter((x) => x.id !== res.value.id)]);
                    setCriteria(initial());
                  }
                  return !!res;
                }}
              />
            </>
          )}
        </details>
      )}
      {checks.map((p) => (
        <details className="mt-3 border-t border-slate-200 pt-2" key={p.id}>
          <summary>
            {p.data.subject} · {p.data.as_of} ·{" "}
            {(
              {
                not_applicable: "不适用",
                needs_verification: "待核实",
                ready_for_review: "可提交复核",
              } as Record<string, string>
            )[p.data.outcome] ?? p.data.outcome}
          </summary>
          {(p.needs_source_review || !!sourceChanges[p.id]) && (
            <p>政策原文已更新，请按新版重新核对。</p>
          )}
          <p>
            {p.data.region} · {p.data.industry}
          </p>
          <p>
            本期截止 {p.data.window_end || "待核"} {p.data.window_end_time || ""}{" "}
            {p.data.window_tz || ""}
            {" · "}政策有效期至 {p.data.valid_until || "未注明"}
          </p>
          <PolicySourceChange
            {...props}
            key={token + p.id}
            recordId={p.id}
            signals={policies}
            changed={() => setSourceChanges((old) => ({ ...old, [p.id]: (old[p.id] ?? 0) + 1 }))}
          />
          {p.data.criteria.map((c) => (
            <div key={c.dimension}>
              {dimensions[c.dimension]} · {labels[c.state]} · {c.reason}
              {c.quote && " · " + c.quote}
              {c.proof_refs?.map((r) => (
                <p key={r.span_id}>客户证明 · {r.quote}</p>
              ))}
              {c.counter_refs?.map((r) => (
                <p key={r.span_id}>反证 · {r.quote}</p>
              ))}
              {c.owner_id &&
                " · 核实人 " + (assignees.find((a) => a.user_id === c.owner_id)?.name ?? "已分派")}
              <FieldChecks
                key={token + o.id + p.id + c.dimension + (sourceChanges[p.id] ?? 0)}
                {...props}
                target="policy"
                recordId={p.id}
                clause={c.dimension}
                label={dimensions[c.dimension]}
              />
            </div>
          ))}
        </details>
      ))}
    </Panel>
  );
}
