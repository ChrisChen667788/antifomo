"use client";
import {
  ChangeConfirmation, impactFields, metricPlanFields, MetricPreview,
  scopeChange, SiteObservation, withMetric,
} from "./delivery-metric";
import { SignedHandoff } from "./signed-handoff";
import { DealReview } from "./r9-deal-review";
import { DeliveryControl } from "./r9-delivery-control";
import { TeamWork } from "./r8-team-work";
import { useEffect, useId, useState } from "react";
import { RevisionCheck } from "./r18-delta";
import { focusDisclosure, HandoffInbox, ScopeScenario } from "./r17-handoff";
import { commercialRequest } from "@/lib/api/commercial";
import { projectPath, sendJSON } from "@/lib/api/commercial-project";
import { memberName } from "./fulfillment-record";
import styles from "./fulfillment-record.module.css";
import project from "./r20-project.module.css";
import { useCommercialRedesign } from "./workbench-edition";
import { useWorkspaceNavigation } from "./workspace-navigation";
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
  Delivery,
  DeliveryContext,
  deliveryContext,
  Handoff,
  makeEvidence,
} from "./project-delivery-data";
import { PocWorkspace, ServicePacks } from "./project-service-pack";
import { AttachmentRevision } from "@/lib/api/commercial-radar";
const fieldNames: Record<string, string> = {
  deliverable: "交付物",
  prerequisites: "前置条件",
  exclusions: "排除范围",
  acceptance_criteria: "约定验收标准",
};
const labels: Record<string, string> = {
  pending: "待接收",
  pending_handoff: "待交接",
  accepted: "已接收",
  returned: "已退回",
  signed: "已签认",
  approved: "已批准",
  proposed: "待批准",
  open: "待处理",
};
export function ProjectDelivery(props: ProjectProps) {
  return (
    <DeliveryWorkspace
      key={[
        props.token,
        props.space.space_id,
        props.space.role,
        props.userId,
        props.opportunity.id,
      ].join(":")}
      {...props}
    />
  );
}

function DeliveryWorkspace(props: ProjectProps) {
  const { token, space, opportunity: o } = props;
  const [context, setContext] = useState<DeliveryContext | null>(null);
  const [tab, setTab] = useState("handoff");
  const nav=useWorkspaceNavigation();
  const { perform, error, busy } = useCommercialAction(props);
  const idem = useIdempotency();
  useEffect(() => {
    void perform(() => deliveryContext(token, space.space_id, o.id)).then(
      (res) => {
        setContext(res?.value ?? null);
      },
    );
  }, [perform, token, space.space_id, o.id]);
  function update(d: Delivery) {
    setContext((prev) =>
      prev
        ? {
            ...prev,
            projects: [d, ...prev.projects.filter((x) => x.id !== d.id)],
          }
        : null,
    );
  }
  return (
    <div className="space-y-4">
      <Notice error={error} />
      <nav aria-label="交付协作" className={project.deliveryTabs}>
        {[
          ["handoff", "承诺与验收"],
          ["poc", "架构与 POC"],
          ["service", "服务移交"],
        ].map(([k, v]) => (
          <button
            key={k}
            className={secondaryClass}
            aria-pressed={tab === k}
            onClick={() => {if (tab !== k && nav.canLeave()) setTab(k);}}
          >
            {v}
          </button>
        ))}
      </nav>
      {!context && busy && <p role="status">正在读取交付范围和协作记录…</p>}
      {context && tab === "handoff" && (
        <Panel title="交付项目">
          {!context.projects.length && o.stage !== "won" && (
            <p>商机赢单后，由项目负责人建立待接收交接。</p>
          )}
          {!context.projects.some((p) => p.data.delivery_owner_id) &&
            o.stage === "won" &&
            canReview(space.role) && (
              <ProjectForm
                fields={[
                  {
                    key: "title",
                    label: "交付项目名称",
                    required: true,
                    initial: o.title,
                  },
                  {
                    key: "delivery_owner_id",
                    label: "交付负责人",
                    options: props.assignees.map((a) => [a.user_id, a.name]),
                    required: true,
                  },
                ]}
                busy={busy}
                submit="建立交付项目"
                send={async (fields) => {
                  const res = await perform(() =>
                    commercialRequest<Delivery>(
                      projectPath(o.id) + "/delivery-projects",
                      token,
                      sendJSON({ ...fields, idempotency_key: idem(fields) }),
                    ),
                  );
                  if (res) update(res.value);
                  return !!res;
                }}
              />
            )}
          {context.projects.map((d) => (
            <DeliveryProject
              {...props}
              delivery={d}
              context={context}
              onSave={update}
              key={d.id}
            />
          ))}
        </Panel>
      )}
      {context && tab === "poc" && <DealReview {...props} domain="readiness" />}
      {context && tab === "poc" && (
        <PocWorkspace
          {...props}
          context={context}
          onSave={(p) =>
            setContext({
              ...context,
              pocs: [p, ...context.pocs.filter((x) => x.id !== p.id)],
            })
          }
        />
      )}
      {context && tab === "service" && (
        <ServicePacks
          {...props}
          context={context}
          onSourceRevoked={(id) =>
            setContext(
              (current) =>
                current && {
                  ...current,
                  packs: current.packs.filter((p) => p.id !== id),
                },
            )
          }
          onSave={(p) =>
            setContext({
              ...context,
              packs: [p, ...context.packs.filter((x) => x.id !== p.id)],
            })
          }
        />
      )}
      <TeamWork {...props} domain="handoff" />
      <DeliveryControl {...props} domain="scope-change" />
      <DeliveryControl {...props} domain="risk" />
    </div>
  );
}
interface Receipt {
  id: string;
  signer_name?: string;
  channel?: string;
  status?: string;
  review_status?: string;
  state?: string;
  submitted_by?: string;
  actor_id?: string;
}
function rows(value: unknown): Record<string, unknown>[] {
  return Array.isArray(value)
    ? value.filter((x) => x && typeof x === "object")
    : [];
}
function HandoffForm({
  item,
  context,
  props,
  busy,
  submit,
}: {
  item?: Handoff;
  context: DeliveryContext;
  props: ProjectProps;
  busy: boolean;
  submit: (data: Record<string, unknown>) => Promise<boolean>;
}) {
  const fields: ProjectField[] = [
    {
      key: "source",
      label: "已审承诺出处",
      required: true,
      options: context.sources.map((s) => [s.value, s.title]),
      initial: item
        ? context.sources.find((s) =>
            Object.keys(s.ref).every((k) => s.ref[k] === item.source[k]),
          )?.value
        : undefined,
    },
    {
      key: "source_quote",
      label: "原文中的承诺摘录",
      initial: item?.source_quote,
    },
    { key: "milestone", label: "里程碑", initial: item?.milestone },
    { key: "due_at", label: "里程碑日期", kind: "datetime-local" },
    { key: "title", label: "承诺名称", required: true, initial: item?.title },
    {
      key: "owner_id",
      label: "承诺责任人",
      required: true,
      options: props.assignees.map((a) => [a.user_id, a.name]),
      initial: item?.owner_id,
    },
    {
      key: "audience",
      label: "可见用途",
      required: true,
      options: [
        ["internal", "内部交接"],
        ["customer", "客户可见"],
      ],
      initial: item?.audience ?? "internal",
    },
    ...Object.entries(fieldNames).map(([k, label]) => ({
      key: k,
      label,
      required: ["deliverable", "acceptance_criteria"].includes(k),
      kind: "textarea" as const,
      initial: item?.[k as keyof Handoff] as string | undefined,
    })),
  ];
  return (
    <ProjectForm
      busy={busy}
      fields={fields}
      submit={item ? "修正并重新提交" : "加入交接基线"}
      send={async (f) => {
        const src = context.sources.find((x) => x.value === f.source);
        return (
          !!src &&
          submit({
            ...f,
            source: src.ref,
            due_at: f.due_at
              ? new Date(f.due_at).toISOString()
              : (item?.due_at ?? null),
          })
        );
      }}
    />
  );
}
function DeliveryProject({
  delivery: d,
  context,
  onSave,
  ...props
}: ProjectProps & {
  delivery: Delivery;
  context: DeliveryContext;
  onSave: (d: Delivery) => void;
}) {
  const prefix = useId();
  const candidate = useCommercialRedesign();
  const navigation = useWorkspaceNavigation();
  const { token, space, opportunity: o } = props;
  const base =
    projectPath(o.id) + "/delivery-projects/" + encodeURIComponent(d.id);
  const edit = canReview(space.role);
  const lead =
    space.role === "owner" || d.data.delivery_owner_id === props.userId;
  const [source, setSource] = useState(
    context.signals.find((s) => s.id === o.signal_id)?.id ?? "",
  );
  const [attachments, setAttachments] = useState<AttachmentRevision[]>([]);
  const [challenge, setChallenge] = useState<{
    statement: string;
    signer_principal?: string;
  } | null>(null);
  const [signers, setSigners] = useState<{ signer_id: string }[]>([]);
  const [challengeFor, setChallengeFor] = useState<{
    item: string;
    signer: string;
  } | null>(null);
  const { perform, busy, error, message, setMessage } =
      useCommercialAction(props),
    idem = useIdempotency();
  const signal = context.signals.find((s) => s.id === source);
  const spans =
    signal?.spans.map((s) => [s.id, s.text.slice(0, 120)] as const) ?? [];
  useEffect(() => {
    let current = true;
    void perform(() =>
      Promise.all([
        source
          ? allowedAttachments(token, source)
          : Promise.resolve({ items: [] as AttachmentRevision[] }),
        commercialRequest<{ items: { signer_id: string }[] }>(
          base + "/signers",
          token,
        ),
      ]),
    ).then((res) => {
      if (current) {
        setAttachments(res?.value[0].items ?? []);
        setSigners(res?.value[1].items ?? []);
      }
    });
    return () => {
      current = false;
    };
  }, [token, source, base, perform]);
  async function write(suffix: string, data: Record<string, unknown>) {
    const payload = { ...data, expected_revision: d.revision };
    const res = await perform(() =>
      commercialRequest<Delivery>(
        base + suffix,
        token,
        sendJSON({ ...payload, idempotency_key: idem({ suffix, ...payload }) }),
      ),
    );
    if (res) {
      onSave(res.value);
      setMessage("交付记录已保存。");
    }
    return !!res;
  }
  return (
    <article className="space-y-3">
      <Notice error={error} message={message} />
      <h3 className="font-semibold">
        {d.data.title} · 第 {d.revision} 版 ·{" "}
        {labels[d.data.status] ?? d.data.status}
      </h3>
      {candidate && (
        <section className={styles.block} aria-label="交接范围">
          <dl className={styles.facts}>
            <div>
              <dt>交付负责人</dt>
              <dd>{memberName(props.assignees, d.data.delivery_owner_id)}</dd>
            </div>
            <div>
              <dt>冻结基线</dt>
              <dd>
                {Object.entries(d.data.freezes || {})
                  .map(
                    ([purpose, f]) =>
                      (({
                        service: "服务",
                        internal: "内部",
                        customer: "客户",
                      })[purpose] || purpose) +
                      " · 第 " +
                      f.revision +
                      " 版",
                  )
                  .join(" / ") || "尚未冻结"}
              </dd>
            </div>
          </dl>
          <button
            type="button"
            data-return-focus={"inspect-metrics-" + d.id}
            className={styles.link}
            onClick={() =>
              navigation.go({
                tab: "business",
                section: "delivery",
                tool: "fulfillment",
                opportunityId: o.id,
                caseId: undefined,
              })
            }
          >
            核对商机冻结指标与复验记录
          </button>
        </section>
      )}
      <HandoffInbox key={d.revision} items={d.data.items} prefix={prefix} userId={props.userId} member={id=>memberName(props.assignees,id)} />
      <RevisionCheck key={JSON.stringify([base,d.revision,props.userId,space.role,token])} base={base}
        token={token} revision={d.revision} items={d.data.items} onForbidden={props.onForbidden} onExpired={props.onExpired}
        jump={id=>focusDisclosure(prefix+"-item-"+id)} />
      <ScopeScenario key={"scenario-"+d.revision} prefix={prefix} data={d.data} people={props.assignees} />
      <Field label="验证与签收材料来源">
        <select
          className={fieldClass}
          value={source}
          onChange={(e) => {
            setAttachments([]);
            setSource(e.target.value);
          }}
        >
          {context.signals.map((s) => (
            <option key={s.id} value={s.id}>
              {s.title}
            </option>
          ))}
        </select>
      </Field>
      {d.data.delivery_owner_id && (
        <SignedHandoff {...props} base={base} delivery={d} busy={busy} write={write} lead={lead} />
      )}
      {edit && (
        <details>
          <summary>新增交接承诺</summary>
          <HandoffForm
            props={props}
            context={context}
            busy={busy}
            submit={(data) => write("/handoffs", data)}
          />
        </details>
      )}
      {d.data.items.map((item) => (
        <details
          key={item.id + ":" + d.revision} id={prefix+"-item-"+item.id}
          className="border-t border-slate-200 pt-2"
        >
          <summary>
            {item.title || "受限交付项"} · {labels[item.status] ?? item.status}
            {candidate && item.title && (
              <span className={styles.muted}>
                {memberName(props.assignees, item.owner_id)} ·{" "}
                {item.acceptance_criteria || "验收条件待核"}
              </span>
            )}
          </summary>
          <p>
            里程碑 · {item.milestone || "未设定"}
            {item.due_at &&
              " · " + new Date(item.due_at).toLocaleString("zh-CN")}
          </p>
          {item.signed_commitment && (
            <div>
              <p>签发来源 · 标包 {item.signed_commitment.package_key} · 响应簿第 {String(item.source.book_revision)} 版 · {item.signed_commitment.heading}</p>
              <p>采购原句 · {item.signed_commitment.requirement_quote}</p>
              <details><summary>签发凭据</summary><p className="break-all">回执 {String(item.source.receipt_id)} · SHA-256 {item.signed_commitment.sha256}</p></details>
            </div>
          )}
          <MetricPreview item={item} />
          {item.review_reason && <p>交付复核 · {item.review_reason}</p>}
          {item.source_quote && (
            <blockquote className="whitespace-pre-wrap">
              {item.source_quote}
            </blockquote>
          )}
          {Object.entries(fieldNames).map(([k, v]) => (
            <p key={k}>
              {v} · {String(item[k as keyof Handoff] ?? "待补充")}
            </p>
          ))}
          {edit &&
            (lead || item.owner_id === props.userId) &&
            item.status === "pending" && (
              <ProjectForm
                busy={busy}
                fields={[
                  {
                    key: "decision",
                    label: "逐项核对",
                    required: true,
                    options: [
                      ["accept", "接收"],
                      ["return", "退回"],
                    ],
                  },
                  { key: "reason", label: "接收或退回理由", kind:"textarea",required: true },
                ]}
                submit="记录接收结果"
                skill={{project:props, opportunity:props.opportunity.id,target:[d.id,item.id,d.revision].join("/"),field:"reason",label:"内部移交理由"}}
                send={(f,skill_ref) => write("/handoffs/" + item.id + "/review", skill_ref?{...f,skill_ref}:f)}
              />
            )}
          {edit && item.status === "returned" && item.signed_commitment && (
            <ProjectForm fields={[{key: "acceptance_criteria", label: "修正验收条件", required: true, initial: item.acceptance_criteria}, ...metricPlanFields(item.measurement)]}
              busy={busy} submit="重新提交签发承诺"
              send={(f) => write("/handoffs/" + item.id + "/resubmit", { ...withMetric(f),
                source: item.source, owner_id: item.owner_id, audience: item.audience,
                title: item.title, deliverable: item.deliverable })}
            />
          )}
          {edit && item.status === "returned" && !item.signed_commitment && (
            <HandoffForm
              props={props}
              item={item}
              context={context}
              busy={busy}
              submit={(f) => write("/handoffs/" + item.id + "/resubmit", f)}
            />
          )}
          {edit && ["accepted", "signed"].includes(item.status) && (
            <>
              <details>
                <summary>提出范围变更</summary>
                <ProjectForm
                  busy={busy}
                  fields={[
                    {
                      key: "field",
                      label: "变更字段",
                      required: true,
                      options: [
                        ...Object.entries(fieldNames),
                        ["milestone", "里程碑"],
                      ],
                    },
                    { key: "new_value", label: "新约定", required: true },
                    { key: "impact", label: "影响与前提", required: true },
                    ...impactFields,
                  ]}
                  submit="提交变更"
                  send={(f) => write("/changes", { ...scopeChange(f), item_id: item.id })}
                />
              </details>
            </>
          )}
          {edit && item.status === "accepted" && (
            <>
              {item.measurement ? (
                <SiteObservation item={item} signal={signal} busy={busy} write={write} />
              ) : <details>
                <summary>记录验收实测</summary>
                <ProjectForm
                  busy={busy}
                  fields={[
                    {
                      key: "poc_metric",
                      label: "核对已批准 POC 指标",
                      options: [
                        ["", "单独记录现场测试"],
                        ...context.pocs
                          .filter((p) => p.data.status === "approved")
                          .flatMap((p) =>
                            p.data.measurements.map(
                              (m, i) =>
                                [
                                  p.id + "|" + p.revision + "|" + i,
                                  p.data.title +
                                    " · 第 " +
                                    p.revision +
                                    " 版 · " +
                                    m.metric +
                                    "（目标 " +
                                    m.threshold +
                                    " " +
                                    m.unit +
                                    "）",
                                ] as [string, string],
                            ),
                          ),
                      ],
                    },
                    {
                      key: "field_value",
                      label: "现场实测数值（核对 POC 时填写）",
                    },
                    {
                      key: "comparison",
                      label: "旧 POC 未约定时的判定方向",
                      options: [
                        ["at_most", "不高于目标"],
                        ["at_least", "不低于目标"],
                        ["equal", "等于目标"],
                      ],
                      initial: "at_most",
                    },
                    { key: "environment", label: "实测环境", required: true },
                    {
                      key: "observed",
                      label: "测得结果与单位（独立测试填写）",
                    },
                    {
                      key: "outcome",
                      label: "实测判定",
                      required: true,
                      options: [
                        ["pass", "通过"],
                        ["fail", "未通过"],
                      ],
                    },
                    {
                      key: "span",
                      label: "实测出处",
                      required: true,
                      options: spans,
                    },
                  ]}
                  submit="保存测试记录"
                  send={(f) => {
                    const evidence = makeEvidence(signal, f.span);
                    const [poc_id, revision, metric_index] = (
                      f.poc_metric || ""
                    ).split("|");
                    if (!poc_id && !f.observed?.trim()) {
                      setMessage("请填写测得结果和单位。");
                      return Promise.resolve(false);
                    }
                    if (
                      poc_id &&
                      (!f.field_value?.trim() ||
                        !Number.isFinite(Number(f.field_value)))
                    ) {
                      setMessage("请填写引用原文中的现场实测数值。");
                      return Promise.resolve(false);
                    }
                    return evidence
                      ? write("/acceptance/" + item.id + "/tests", {
                          environment: f.environment,
                          ...(!poc_id ? { observed: f.observed } : {}),
                          outcome: f.outcome,
                          evidence,
                          ...(poc_id
                            ? {
                                poc_metric: {
                                  poc_id,
                                  revision: Number(revision),
                                  metric_index: Number(metric_index),
                                  observed_value: Number(f.field_value),
                                  comparison:
                                    context.pocs.find((p) => p.id === poc_id)
                                      ?.data.measurements[Number(metric_index)]
                                      ?.comparison || f.comparison,
                                },
                              }
                            : {}),
                        })
                      : Promise.resolve(false);
                  }}
                />
              </details>}
              <details>
                <summary>登记客户确认凭据</summary>
                <ProjectForm
                  busy={busy}
                  fields={[
                    { key: "signer_name", label: "客户签认人", required: true },
                    {
                      key: "channel",
                      label: "凭据类型",
                      required: true,
                      options: [
                        ["signed_document", "签收单"],
                        ["customer_email", "客户邮件"],
                      ],
                    },
                    {
                      key: "attachment_id",
                      label: "签认附件版本",
                      required: true,
                      options: attachments.map((a) => [
                        a.id,
                        a.filename + " · 第 " + a.version + " 版",
                      ]),
                    },
                    { key: "quote", label: "签认原文", required: true },
                    {
                      key: "confirmed_at",
                      label: "客户确认时间",
                      kind: "datetime-local",
                      required: true,
                    },
                  ]}
                  submit="登记待复核凭据"
                  send={(f) =>
                    write("/acceptance/" + item.id + "/receipts", {
                      ...f,
                      confirmed_at: new Date(f.confirmed_at).toISOString(),
                    })
                  }
                />
              </details>
              {!!signers.length && (
                <details>
                  <summary>外部签名验真</summary>
                  <ProjectForm
                    busy={busy}
                    fields={[
                      {
                        key: "signer_id",
                        label: "签发别名",
                        options: signers.map((s) => [s.signer_id, s.signer_id]),
                        required: true,
                      },
                    ]}
                    submit="取得待签声明"
                    send={async (f) => {
                      const res = await perform(() =>
                        commercialRequest<{
                          statement: string;
                          signer_principal?: string;
                        }>(
                          base +
                            "/acceptance/" +
                            item.id +
                            "/challenge?signer_id=" +
                            encodeURIComponent(f.signer_id),
                          token,
                        ),
                      );
                      if (res) {
                        setChallenge(res.value);
                        setChallengeFor({ item: item.id, signer: f.signer_id });
                      }
                      return !!res;
                    }}
                  />
                  {challenge && challengeFor?.item === item.id && (
                    <>
                      <pre className="whitespace-pre-wrap break-all">
                        {challenge.statement}
                      </pre>
                      <ProjectForm
                        fields={[
                          {
                            key: "signature",
                            label: "客户返回的 SSH 签名",
                            required: true,
                            kind: "textarea",
                          },
                        ]}
                        busy={busy}
                        submit="验证签名"
                        send={(f) =>
                          write("/acceptance/" + item.id + "/confirm", {
                            signer_id: challengeFor.signer,
                            signature: f.signature,
                          })
                        }
                      />
                    </>
                  )}
                </details>
              )}
            </>
          )}
          <AcceptanceHistory
            user={props.userId}
            assignees={props.assignees}
            value={d.data.acceptance}
            id={item.id}
            editable={lead && canEdit(space.role)}
            busy={busy}
            review={(receipt, fields) =>
              write(
                "/acceptance/" + item.id + "/receipts/" + receipt + "/review",
                fields,
              )
            }
          />
        </details>
      ))}
      {d.data.changes.map((c) => (
        <details key={c.id} id={prefix+"-change-"+c.id}>
          <summary>
            {fieldNames[c.field] ?? c.field} · {c.status === "approved" ? "内部已批准，待客户确认" :
              c.status === "effective" ? "客户已确认生效" : labels[c.status] ?? c.status}
          </summary>
          <p>
            {c.old_value} → {c.new_value} · {c.impact}
          </p>
          <ChangeConfirmation change={c} item={d.data.items.find((v) => v.id === c.item_id)}
            lead={lead} attachments={attachments} busy={busy} write={write} />
          {c.reviewed_at && (
            <p>
              审核人 ·{" "}
              {props.assignees.find((a) => a.user_id === c.reviewer_id)?.name ??
                "已记录"}{" "}
              · {new Date(c.reviewed_at).toLocaleString("zh-CN")} ·{" "}
              {c.review_reason}
            </p>
          )}
          {lead &&
            props.userId !== c.requester_id &&
            ["pending", "proposed"].includes(c.status) && (
              <ProjectForm
                busy={busy}
                fields={[
                  {
                    key: "decision",
                    label: "变更决定",
                    required: true,
                    options: [
                      ["approve", "批准"],
                      ["return", "退回"],
                    ],
                  },
                  { key: "reason", label: "审核依据", required: true },
                ]}
                submit="记录变更审核"
                send={(f) => write("/changes/" + c.id + "/review", f)}
              />
            )}
        </details>
      ))}
      {lead && (
        <details>
          <summary>冻结交付版本</summary>
          <ProjectForm
            busy={busy}
            fields={[
              {
                key: "purpose",
                label: "冻结用途",
                required: true,
                options: [
                  ["internal", "内部交接"],
                  ["customer", "客户材料"],
                  ["service", "服务运维"],
                ],
              },
              { key: "reason", label: "冻结依据", required: true },
            ]}
            submit="冻结本用途版本"
            send={(f) => write("/freeze", f)}
          />
        </details>
      )}
    </article>
  );
}
function AcceptanceHistory({
  value,
  id,
  editable,
  busy,
  review,
  user,
  assignees,
}: {
  assignees: { user_id: string; name: string }[];
  user?: string;
  value: unknown;
  id: string;
  editable: boolean;
  busy: boolean;
  review: (id: string, data: Record<string, string>) => Promise<boolean>;
}) {
  const record = (
    value && typeof value === "object"
      ? (value as Record<string, unknown>)[id]
      : null
  ) as Record<string, unknown> | null;
  if (!record) return null;
  return (
    <div>
      {rows(record.tests).map((t, i) => {
        const metric = t.poc_metric as
          | {
              poc_title: string;
              revision: number;
              metric: string;
              target: number;
              unit: string;
              poc_environment: string;
              poc_observed?: number | null;
              observed_value: number;
              comparison: string;
            }
          | undefined;
        const ev = t.evidence as
          { quote: string; revision_id: string } | undefined;
        return (
          <div key={i}>
            <p>
              {String(t.environment ?? "")} · {String(t.observed ?? "")} ·{" "}
              {t.outcome === "pass" ? "通过" : "未通过"}
            </p>
            {metric && (
              <details>
                <summary>
                  {metric.metric} · 目标 {metric.target} {metric.unit} · 现场{" "}
                  {metric.observed_value} {metric.unit}
                </summary>
                <p>
                  {metric.poc_title} 第 {metric.revision} 版 · POC 环境{" "}
                  {metric.poc_environment} · POC 实测{" "}
                  {metric.poc_observed ?? "未测"} {metric.unit}
                </p>
                <p>
                  现场环境 {String(t.environment)} · 判定方向{" "}
                  {
                    { at_least: "不低于", at_most: "不高于", equal: "等于" }[
                      metric.comparison
                    ]
                  }
                </p>
                {ev && (
                  <blockquote>
                    现场记录 · {ev.quote}
                    <br />
                    来源修订 {ev.revision_id}
                  </blockquote>
                )}
              </details>
            )}
          </div>
        );
      })}
      {rows(record.receipts).map((v, i) => {
        const r = v as unknown as Receipt;
        return (
          <details key={r.id ?? i}>
            <summary>
              {r.signer_name} ·{" "}
              {r.channel === "customer_email" ? "确认邮件" : "签收单"} ·{" "}
              {(
                {
                  pending_verification: "待核验",
                  verified: "已核验",
                  returned: "退回",
                } as Record<string, string>
              )[r.state ?? ""] ??
                r.state ??
                r.status ??
                r.review_status}
            </summary>
            {v.verified_by != null && (
              <p>
                独立核验人{" "}
                {assignees.find((person) => person.user_id === v.verified_by)
                  ?.name ?? String(v.verified_by)}{" "}
                · {String(v.verified_at ?? "")}
              </p>
            )}
            {editable &&
              r.id &&
              r.state === "pending_verification" &&
              r.submitted_by !== user && (
                <ProjectForm
                  fields={[
                    {
                      key: "decision",
                      label: "凭据核验",
                      required: true,
                      options: [
                        ["approve", "核验通过"],
                        ["return", "退回核实"],
                      ],
                    },
                    { key: "reason", label: "核验记录", required: true },
                  ]}
                  busy={busy}
                  submit="提交独立复核"
                  send={(f) => review(r.id, f)}
                />
              )}
          </details>
        );
      })}
    </div>
  );
}
