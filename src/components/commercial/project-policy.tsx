"use client";
import { PolicySourceChange } from "./policy-source-change";
import { FieldChecks } from "./field-checks";
import { useEffect, useState } from "react";
import { commercialRequest } from "@/lib/api/commercial";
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
};
type Policy = ProjectRecord<{
  subject: string;
  region: string;
  industry: string;
  as_of: string;
  criteria: Criterion[];
  outcome: string;
}> & { needs_source_review?: boolean };
export function ProjectPolicy(props: ProjectProps) {
  const { token, space, opportunity: o, assignees } = props;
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
        commercialRequest<{ items: Policy[] }>(base, token),
      ]),
    ).then((res) => {
      if (res) {
        setSignals(res.value[0].filter((s) => s.kind === "policy"));
        setChecks(res.value[1].items);
      }
    });
  }, [perform, base, token, space.space_id]);
  const source = signals.find((s) => s.id === selected);
  function change(i: number, patch: Partial<Criterion>) {
    setCriteria((prev) => prev.map((v, index) => (index === i ? { ...v, ...patch } : v)));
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
              {signals.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.title}
                </option>
              ))}
            </select>
          </Field>
          {source && (
            <>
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
                key={source.id}
                busy={busy}
                submit="保存政策核对"
                fields={[
                  { key: "subject", label: "实际申报主体", required: true },
                  { key: "region", label: "主体所在地域", required: true },
                  { key: "industry", label: "所属行业", required: true },
                  { key: "as_of", label: "核对日期", kind: "date", required: true },
                  { key: "window_start", label: "正式申报起日", kind: "date" },
                  { key: "window_end", label: "正式申报止日", kind: "date" },
                ]}
                send={async (fields) => {
                  if (
                    criteria.some((c) => !c.reason.trim() || (c.state !== "unknown" && !c.span_id))
                  ) {
                    setError("请为每个维度写明依据，确定性结论还需定位政策原文。");
                    return false;
                  }
                  const data = {
                    subject: fields.subject,
                    region: fields.region,
                    industry: fields.industry,
                    as_of: fields.as_of,
                    ...(fields.window_start ? { window_start: fields.window_start } : {}),
                    ...(fields.window_end ? { window_end: fields.window_end } : {}),
                    signal_id: source.id,
                    revision_id: source.revision_id,
                    criteria: criteria.map((c) => ({
                      dimension: c.dimension,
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
          {(p.needs_source_review || !!sourceChanges[p.id]) && <p>政策原文已更新，请按新版重新核对。</p>}
          <p>
            {p.data.region} · {p.data.industry}
          </p>
          <PolicySourceChange {...props} key={token + p.id} recordId={p.id} signals={signals} changed={() => setSourceChanges(old => ({ ...old, [p.id]: (old[p.id] ?? 0) + 1 }))}/>
          {p.data.criteria.map((c) => (
            <div key={c.dimension}>
              {dimensions[c.dimension]} · {labels[c.state]} · {c.reason}
              {c.quote && " · " + c.quote}
              {c.owner_id &&
                " · 核实人 " + (assignees.find((a) => a.user_id === c.owner_id)?.name ?? "已分派")}
              <FieldChecks key={token + o.id + p.id + c.dimension + (sourceChanges[p.id] ?? 0)} {...props} target="policy" recordId={p.id} clause={c.dimension} label={dimensions[c.dimension]} />
            </div>
          ))}
        </details>
      ))}
    </Panel>
  );
}
