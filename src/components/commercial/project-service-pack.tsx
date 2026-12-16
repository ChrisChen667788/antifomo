"use client";
import { useState, useRef } from "react";
import { PackPdfQueue, exportDocuments, type ExportDocument } from "./pack-pdf-queue";
import {
  CommercialApiError,
  commercialRequest,
  commercialResponse,
} from "@/lib/api/commercial";
import { projectPath, sendJSON } from "@/lib/api/commercial-project";
import { AttachmentRevision } from "@/lib/api/commercial-radar";
import { ProjectProps } from "./project-tools";
import { ProjectField, ProjectForm } from "./project-form";
import { useCommercialAction, useIdempotency } from "./use-commercial-action";
import {
  canEdit,
  canReview,
  Field,
  fieldClass,
  Notice,
  Panel,
  secondaryClass,
} from "./ui";
import {
  allowedAttachments,
  DeliveryContext,
  makeEvidence,
  Pack,
  Poc,
} from "./project-delivery-data";
const routes = { process: "流程优化", data: "数据治理", ai: "AI 应用" };
const decisions: Record<string, string> = {
  selected: "采用",
  deferred: "待验证",
  excluded: "排除",
};
interface Measure {
  metric: string;
  threshold: string;
  comparison: string;
  unit: string;
  observed: string;
  span: string;
}
const blankMeasure = (): Measure => ({
  metric: "",
  threshold: "",
  comparison: "",
  unit: "",
  observed: "",
  span: "",
});
export function PocWorkspace({
  context,
  onSave,
  ...props
}: ProjectProps & { context: DeliveryContext; onSave: (p: Poc) => void }) {
  const { token, opportunity: o, space, assignees } = props,
    base = projectPath(o.id) + "/pocs";
  const [source, setSource] = useState(
    context.signals.find((s) => s.id === o.signal_id)?.id ?? "",
  );
  const [ms, setMs] = useState<Measure[]>([blankMeasure()]);
  const signal = context.signals.find((s) => s.id === source);
  const { perform, error, busy, setError } = useCommercialAction(props),
    idem = useIdempotency();
  const fields: ProjectField[] = [
    ...Object.entries({
      title: "验证名称",
      sample: "共同业务样本",
      environment: "验证环境",
      data_scale: "数据规模",
      interfaces: "接口边界",
      compute: "计算资源",
      network: "网络约束",
      acceptance: "验收条件",
      rollback: "回退条件",
    }).map(([key, label]) => ({ key, label, required: true })),
    {
      key: "owner_id",
      label: "验证负责人",
      options: assignees.map((a) => [a.user_id, a.name]),
      required: true,
    },
    {
      key: "scope",
      label: "允许用途",
      required: true,
      options: [
        ["internal", "内部"],
        ["customer", "客户可见"],
      ],
      initial: "internal",
    },
  ];
  for (const [k, v] of Object.entries(routes))
    fields.push(
      {
        key: k,
        label: v + "路线",
        options: Object.entries(decisions),
        required: true,
      },
      { key: k + "_reason", label: v + "取舍依据", required: true },
    );
  function set(i: number, key: keyof Measure, value: string) {
    setMs((prev) => prev.map((m, j) => (i === j ? { ...m, [key]: value } : m)));
  }
  async function save(data: Record<string, string>) {
    if (
      ms.some(
        (m) =>
          !m.metric.trim() ||
          !m.unit.trim() ||
          !m.threshold.trim() ||
          (m.observed !== "" && !m.span),
      )
    ) {
      setError("每项指标需要名称、目标值和单位，实测结果还需引用测试记录。");
      return false;
    }
    const input: Record<string, unknown> = {
      ...data,
      routes: Object.keys(routes).map((k) => ({
        route: k,
        decision: data[k],
        reason: data[k + "_reason"],
      })),
      measurements: ms.map((m) => ({
        metric: m.metric,
        unit: m.unit,
        threshold: Number(m.threshold),
        ...(m.comparison ? { comparison: m.comparison } : {}),
        ...(m.observed !== ""
          ? {
              observed: Number(m.observed),
              evidence: makeEvidence(signal, m.span),
            }
          : {}),
      })),
    };
    for (const k of Object.keys(routes)) {
      delete input[k];
      delete input[k + "_reason"];
    }
    const res = await perform(() =>
      commercialRequest<Poc>(
        base,
        token,
        sendJSON({ ...input, idempotency_key: idem(input) }),
      ),
    );
    if (res) {
      onSave(res.value);
      setMs([blankMeasure()]);
    }
    return !!res;
  }
  return (
    <Panel title="架构路线与 POC">
      <Notice error={error} />
      {canReview(space.role) && (
        <details>
          <summary>建立同样本对照验证</summary>
          <Field label="实测记录来源">
            <select
              className={fieldClass}
              value={source}
              onChange={(e) => {
                setSource(e.target.value);
                setMs(ms.map((m) => ({ ...m, span: "" })));
              }}
            >
              {context.signals.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.title}
                </option>
              ))}
            </select>
          </Field>
          {ms.map((m, i) => (
            <fieldset key={i} className="my-3 grid gap-2 sm:grid-cols-2">
              <legend>指标 {i + 1}</legend>
              {Object.entries({
                metric: "指标名称",
                threshold: "目标值",
                unit: "用量单位",
                observed: "实测值（待测留空）",
              }).map(([k, label]) => (
                <Field key={k} label={label}>
                  <input
                    type={
                      k === "threshold" || k === "observed" ? "number" : "text"
                    }
                    step="any"
                    className={fieldClass}
                    value={m[k as keyof Measure]}
                    onChange={(e) => set(i, k as keyof Measure, e.target.value)}
                  />
                </Field>
              ))}
              <Field label="通过条件">
                <select
                  className={fieldClass}
                  value={m.comparison}
                  onChange={(e) => set(i, "comparison", e.target.value)}
                >
                  <option value="">按验收条款说明</option>
                  <option value="at_least">不低于目标值</option>
                  <option value="at_most">不高于目标值</option>
                  <option value="equal">等于目标值</option>
                </select>
              </Field>
              <Field label="实测依据">
                <select
                  className={fieldClass}
                  value={m.span}
                  onChange={(e) => set(i, "span", e.target.value)}
                >
                  <option value="">尚未测量</option>
                  {signal?.spans.map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.text.slice(0, 120)}
                    </option>
                  ))}
                </select>
              </Field>
              {ms.length > 1 && (
                <button
                  className={secondaryClass}
                  onClick={() => setMs(ms.filter((_, j) => j !== i))}
                >
                  移除本指标
                </button>
              )}
            </fieldset>
          ))}
          <button
            className={secondaryClass}
            disabled={ms.length >= 40}
            onClick={() => setMs([...ms, blankMeasure()])}
          >
            增加验证指标
          </button>
          <ProjectForm
            fields={fields}
            busy={busy}
            send={save}
            submit="保存验证对照"
          />
        </details>
      )}
      {context.pocs.map((p) => (
        <details key={p.id + ":" + p.revision} className="mt-3">
          <summary>
            {p.data.title} · 第 {p.revision} 版 ·{" "}
            {p.data.status === "approved" ? "已复核" : "待复核"}
          </summary>
          <p>
            {p.data.sample} · {p.data.environment}
          </p>
          {p.data.routes.map((r) => (
            <p key={r.route}>
              {routes[r.route as keyof typeof routes]} · {decisions[r.decision]}{" "}
              · {r.reason}
            </p>
          ))}
          {p.data.measurements.map((m, i) => (
            <p key={i}>
              {m.metric} · 目标 {m.threshold} {m.unit} ·{" "}
              {m.observed == null
                ? "尚未测量"
                : "实测 " + m.observed + " " + m.unit}
            </p>
          ))}
          {canReview(space.role) &&
            props.userId &&
            [p.data.owner_id, p.data.author_id].includes(props.userId) && (
              <details>
                <summary>补录实测结果</summary>
                <ProjectForm
                  busy={busy}
                  submit="保存实测并提交复核"
                  fields={[
                    {
                      key: "metric",
                      label: "实测指标",
                      required: true,
                      options: p.data.measurements.map((m, i) => [
                        String(i),
                        m.metric + "（" + m.unit + "）",
                      ]),
                    },
                    { key: "observed", label: "本次实测值", required: true },
                    {
                      key: "evidence",
                      label: "含数值和单位的测试原文",
                      required: true,
                      options: context.signals.flatMap((s) =>
                        s.spans.map(
                          (sp) =>
                            [
                              s.id + ":" + sp.id,
                              s.title + " · " + sp.text.slice(0, 120),
                            ] as const,
                        ),
                      ),
                    },
                  ]}
                  send={async (f) => {
                    const [signalId, spanId] = f.evidence.split(":");
                    const evidence = makeEvidence(
                      context.signals.find((s) => s.id === signalId),
                      spanId,
                    );
                    const observed = Number(f.observed);
                    if (!Number.isFinite(observed) || !evidence) {
                      setError("请核对实测值和原文。");
                      return false;
                    }
                    const data = {
                      metric_index: Number(f.metric),
                      observed,
                      evidence,
                      expected_revision: p.revision,
                    };
                    const result = await perform(() =>
                      commercialRequest<Poc>(
                        base + "/" + p.id + "/measurements",
                        token,
                        sendJSON({
                          ...data,
                          idempotency_key: idem({ poc: p.id, ...data }),
                        }),
                      ),
                    );
                    if (result) onSave(result.value);
                    return !!result;
                  }}
                />
              </details>
            )}
          {canEdit(space.role) &&
            p.data.status !== "approved" &&
            p.data.author_id !== props.userId && (
              <ProjectForm
                fields={[
                  { key: "reason", label: "独立复核依据", required: true },
                ]}
                busy={busy}
                submit="审阅验证方案"
                send={async (f) => {
                  const data = { ...f, expected_revision: p.revision };
                  const res = await perform(() =>
                    commercialRequest<Poc>(
                      base + "/" + p.id + "/review",
                      token,
                      sendJSON({
                        ...data,
                        idempotency_key: idem({ poc: p.id, ...data }),
                      }),
                    ),
                  );
                  if (res) onSave(res.value);
                  return !!res;
                }}
              />
            )}
        </details>
      ))}
    </Panel>
  );
}
type ServicePackProps=ProjectProps & {
  context: DeliveryContext;
  onSave: (p: Pack) => void;
  onSourceRevoked: (id: string) => void;
};

export function ServicePacks(props:ServicePackProps) {
  const {token,space,userId,opportunity}=props;
  return <ScopedPacks key={JSON.stringify([token,space.space_id,space.role,userId,opportunity.id])} {...props}/>;
}

function ScopedPacks({ context,onSave,onSourceRevoked,...props }:ServicePackProps) {
  const { space, token, opportunity: o, assignees } = props,
    base = projectPath(o.id) + "/service-packs";
  const [purpose, setPurpose] = useState("internal"),
    [issues, setIssues] = useState<{ title: string; owner_id: string }[]>([]),
    [attachments, setAttachments] = useState<AttachmentRevision[]>([]),
    [ids, setIds] = useState<string[]>([]);
  const { perform, error, busy, message, setMessage, setError } =
      useCommercialAction(props),
    idem = useIdempotency();
  const [source, setSource] = useState("");
  const [documents, setDocuments] = useState<Record<string, ExportDocument>>(
    {},
  );
  const [failedPreview, setFailedPreview] = useState({ scope: "", busy: false });
  const revoked=useRef(new Set<string>());
  const [removed, setRemoved]=useState<string[]>([]);
  function withdraw(id:string){
    if(revoked.current.has(id))return;
    revoked.current.add(id);
    setRemoved(ids=>[...ids,id]);
    setError("移交包的来源权限已变化，已撤下该包的取件入口。");
    onSourceRevoked(id);
  }
  const [revisions, setRevisions] = useState<Record<string, number>>({});
  const frozen = context.projects.flatMap((d) =>
    Object.entries(d.data.freezes ?? {})
      .filter(([k, f]) => k === purpose && f.revision > 0)
      .map(([k, f]) => ({
        key: d.id + ":" + k,
        id: d.id,
        title:
          d.data.title +
          " · 第 " +
          f.revision +
          " 版 · " +
          (
            { internal: "内部", customer: "客户", service: "服务" } as Record<
              string,
              string
            >
          )[k],
        revision: f.revision,
      })),
  );
  async function save(f: Record<string, string>) {
    const project = frozen.find((d) => d.key === f.project),
      poc = context.pocs.find((p) => p.id === f.poc);
    if (!project) return false;
    if (issues.some((x) => !x.title.trim() || !x.owner_id)) {
      setError("每个未决事项都需要责任人。");
      return false;
    }
    const data = {
      delivery_id: project.id,
      delivery_revision: project.revision,
      purpose,
      ...(poc ? { poc_id: poc.id, poc_revision: poc.revision } : {}),
      rollback: f.rollback,
      open_issues: purpose !== "customer" ? issues : [],
      attachments: attachments
        .filter((a) => purpose !== "customer" && ids.includes(a.id))
        .map((a) => ({ id: a.id, title: a.filename })),
    };
    const res = await perform(() =>
      commercialRequest<Pack>(
        base,
        token,
        sendJSON({ ...data, idempotency_key: idem(data) }),
      ),
    );
    if (res) {
      onSave(res.value);
      setIssues([]);
      setIds([]);
    }
    return !!res;
  }
  async function download(p: Pack, format: string,
    revision = revisions[p.id] || p.revision,
    documentKind:ExportDocument = documents[p.id] ?? "full") {
    if(revoked.current.has(p.id))return;
    const params = new URLSearchParams({
      revision: String(revision),
      format,
      document: documentKind,
    });
    const res = await perform(async () => {
      try {
        const response = await commercialResponse(
          base + "/" + p.id + "/export?" + params,
          token,
        );
        return {
          bytes: await response.blob(),
          digest: response.headers.get("X-Content-Digest"),
        };
      } catch (error) {
        if (error instanceof CommercialApiError && error.code === "commercial_pdf_unavailable") {
          const detail = error.detail;
          setFailedPreview({
            scope: JSON.stringify([p.id, revision, documentKind]),
            busy: typeof detail === "object" && detail !== null && "reason" in detail && detail.reason === "preview_busy",
          });
        }
        if (
          error instanceof CommercialApiError &&
          error.status === 403 &&
          error.code === "commercial_service_pack_source_revoked"
        ) {
          withdraw(p.id);
        }
        throw error;
      }
    });
    if (!res || revoked.current.has(p.id)) return;
    if (format === "pdf") setFailedPreview({ scope: "", busy: false });
    const href = URL.createObjectURL(res.value.bytes);
    const a = document.createElement("a");
    a.href = href;
    a.download =
      (documentKind === "full" ? "服务移交" : exportDocuments[documentKind]) +
      "-" +
      p.id +
      "-r" +
      revision +
      "." +
      (format === "markdown" ? "md" : format);
    a.click();
    setTimeout(() => URL.revokeObjectURL(href), 1000);
    setMessage(
      "已导出第 " +
        revision +
        " 版。" +
        (res.value.digest ? " 内容摘要 " + res.value.digest : ""),
    );
  }
  return (
    <Panel title="服务移交包">
      <Notice error={error} message={message} />
      {canEdit(space.role) && (
        <details>
          <summary>从冻结版本组装交付物</summary>
          <Field label="移交用途">
            <select
              className={fieldClass}
              value={purpose}
              onChange={(e) => {
                setPurpose(e.target.value);
                setIssues([]);
                setIds([]);
              }}
            >
              <option value="internal">内部交接</option>
              <option value="service">服务运维</option>
              <option value="customer">客户材料</option>
            </select>
          </Field>
          {purpose !== "customer" && (
            <>
              <Field label="附加资料来源">
                <select
                  className={fieldClass}
                  value={source}
                  disabled={busy}
                  onChange={async (e) => {
                    const id = e.target.value;
                    setSource(id);
                    setAttachments([]);
                    setIds([]);
                    if (id) {
                      const res = await perform(() =>
                        allowedAttachments(token, id),
                      );
                      if (res) setAttachments(res.value.items);
                    }
                  }}
                >
                  <option value="">选择来源</option>
                  {context.signals
                    .filter((s) => s.id === o.signal_id)
                    .map((s) => (
                      <option key={s.id} value={s.id}>
                        {s.title}
                      </option>
                    ))}
                </select>
              </Field>
              {attachments.map((a) => (
                <label className="block" key={a.id}>
                  <input
                    type="checkbox"
                    checked={ids.includes(a.id)}
                    onChange={(e) =>
                      setIds(
                        e.target.checked
                          ? [...ids, a.id]
                          : ids.filter((x) => x !== a.id),
                      )
                    }
                  />{" "}
                  {a.filename} · 第 {a.version} 版
                </label>
              ))}
            </>
          )}
          {purpose !== "customer" && (
            <>
              <button
                className={secondaryClass}
                onClick={() =>
                  setIssues([...issues, { title: "", owner_id: "" }])
                }
              >
                增加未决事项
              </button>
              {issues.map((v, i) => (
                <div className="my-2 flex flex-wrap gap-2" key={i}>
                  <Field label="事项内容">
                    <input
                      className={fieldClass}
                      value={v.title}
                      onChange={(e) =>
                        setIssues(
                          issues.map((v, j) =>
                            j === i ? { ...v, title: e.target.value } : v,
                          ),
                        )
                      }
                    />
                  </Field>
                  <Field label="事项接收人">
                    <select
                      className={fieldClass}
                      value={v.owner_id}
                      onChange={(e) =>
                        setIssues(
                          issues.map((v, j) =>
                            j === i ? { ...v, owner_id: e.target.value } : v,
                          ),
                        )
                      }
                    >
                      <option value="">选择成员</option>
                      {assignees.map((a) => (
                        <option key={a.user_id} value={a.user_id}>
                          {a.name}
                        </option>
                      ))}
                    </select>
                  </Field>
                  <button
                    className={secondaryClass}
                    onClick={() => setIssues(issues.filter((_, j) => j !== i))}
                  >
                    移除事项
                  </button>
                </div>
              ))}
            </>
          )}
          <ProjectForm
            key={purpose}
            fields={[
              {
                key: "project",
                label: "已冻结交付基线",
                options: frozen.map((v) => [v.key, v.title]),
                required: true,
              },
              {
                key: "poc",
                label: "已复核 POC",
                options: context.pocs
                  .filter(
                    (p) =>
                      p.data.status === "approved" &&
                      (purpose !== "customer" || p.data.scope === "customer"),
                  )
                  .map((p) => [
                    p.id,
                    p.data.title + " · 第 " + p.revision + " 版",
                  ]),
              },
              ...(purpose !== "customer"
                ? [
                    {
                      key: "rollback",
                      label: "运维回退办法",
                      required: true,
                      kind: "textarea" as const,
                    },
                  ]
                : []),
            ]}
            busy={busy}
            submit="生成移交包"
            send={save}
          />
        </details>
      )}
      {context.packs.filter(p=>!removed.includes(p.id)).map((p) => (
        <article
          key={p.id + ":" + p.revision}
          className="mt-4 border-t border-slate-200 pt-3"
        >
          <h3>
            服务移交 · 第 {p.revision} 版 ·{" "}
            {p.data.purpose === "customer"
              ? "客户材料"
              : p.data.purpose === "service"
                ? "服务运维"
                : "内部交接"}
          </h3>
          <p>基线第 {p.data.delivery_revision} 版</p>
          {p.data.open_issues?.map((issue, i) => (
            <p key={i}>
              {issue.title} ·{" "}
              {assignees.find((a) => a.user_id === issue.owner_id)?.name ??
                "责任人已记录"}{" "}
              {issue.owner_id === props.userId &&
                !issue.claimed &&
                !issue.claimed_by &&
                issue.status !== "claimed" && (
                  <button
                    className={secondaryClass}
                    disabled={busy}
                    onClick={async () => {
                      const data = {
                        expected_revision: p.revision,
                        issue_index: i,
                      };
                      const res = await perform(() =>
                        commercialRequest<Pack>(
                          base + "/" + p.id + "/claim",
                          token,
                          sendJSON({
                            ...data,
                            idempotency_key: idem({ pack: p.id, ...data }),
                          }),
                        ),
                      );
                      if (res) onSave(res.value);
                    }}
                  >
                    认领事项
                  </button>
                )}
            </p>
          ))}
          {p.revision > 1 && (
            <Field label="导出移交包版本">
              <select
                className={fieldClass}
                value={revisions[p.id] ?? 0}
                disabled={busy}
                onChange={(e) =>
                  setRevisions({ ...revisions, [p.id]: Number(e.target.value) })
                }
              >
                <option value={0}>当前（第 {p.revision} 版）</option>
                {Array.from(
                  { length: p.revision - 1 },
                  (_, index) => p.revision - index - 1,
                ).map((v) => (
                  <option value={v} key={v}>
                    第 {v} 版
                  </option>
                ))}
              </select>
            </Field>
          )}
          <Field label="导出文档">
            <select
              className={fieldClass}
              value={documents[p.id] ?? "full"}
              disabled={busy}
              onChange={(e) =>
                setDocuments({
                  ...documents,
                  [p.id]: e.target.value as ExportDocument,
                })
              }
            >
              {Object.entries(exportDocuments).map(([key, title]) => (
                <option key={key} value={key}>
                  {title}
                </option>
              ))}
            </select>
          </Field>
          {failedPreview.scope === JSON.stringify([p.id, revisions[p.id] || p.revision, documents[p.id] ?? "full"]) && (
            <p role="status">
              {failedPreview.busy ? "PDF 生成繁忙，请稍后重试。" : "PDF 暂时无法生成或通过中文校验。"}
              可下载同版本 Word，或重新生成 PDF。
            </p>
          )}
          {["markdown", "docx", "pdf"].map((f) => (
            <button
              key={f}
              disabled={busy}
              className={secondaryClass}
              onClick={() => void download(p, f)}
            >
              {f === "pdf" ? "生成 PDF" : f === "markdown" ? "导出 Markdown" : "导出 Word"}
            </button>
          ))}
          <PackPdfQueue
            endpoint={base + "/" + encodeURIComponent(p.id) + "/pdf-jobs"}
            token={token} packId={p.id} busy={busy}
            revision={revisions[p.id] || p.revision}
            kind={documents[p.id] ?? "full"}
            word={(revision,kind)=>void download(p,"docx",revision,kind)}
            revoke={()=>withdraw(p.id)}
            expired={props.onExpired}
            forbidden={props.onForbidden}
          />
        </article>
      ))}
    </Panel>
  );
}
