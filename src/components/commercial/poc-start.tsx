"use client";
import { comparisonFields, strategy, type Council } from "./deal-council";
import { useState } from "react";
import { commercialRequest } from "@/lib/api/commercial";
import { projectPath, sendJSON } from "@/lib/api/commercial-project";
import { intelligenceApi } from "@/lib/api/intelligence";
import type { EvidenceRef } from "@/lib/api/commercial-business";
import { ProjectForm, type ProjectField } from "./project-form";
import { useCommercialAction, useIdempotency } from "./use-commercial-action";
import { Notice, secondaryClass } from "./ui";
import type { ProjectProps } from "./project-tools";
import { VerificationSummary, type Verification } from "./product-verification";

type Proposal = {
  id: string;
  revision: number;
  data: {
    title: string;
    sample: string;
    environment: string;
    owner_id: string;
    scope: string;
    start_id?: string;
  };
};
export type Binding = {
  council?: Council;
  basis?: { poc_id: string; poc_revision: number };
  basis_digest?: string;
  review_preview?: string;
  prohibition?: string;
  opinion_count?: number;
};
export function BoundQuestion({
  props,
  open,
  source,
}: {
  source?: string;
  props: ProjectProps;
  open: (data: Record<string, unknown>) => Promise<boolean>;
}) {
  const { token, opportunity: o, assignees } = props;
  const { perform, busy, message, error } = useCommercialAction(props);
  const [data, set] = useState<{ items: Verification[]; pocs: Proposal[] }>();
  const [id, choose] = useState("");
  const v = data?.items.find((x) => x.id === id);
  const compare = !!v?.data?.rows?.length;
  const path = projectPath(o.id);
  async function read() {
    set(undefined);
    choose(source ?? "");
    const r = await perform(() =>
      Promise.all([
        commercialRequest<{ items: Verification[] }>(path + "/sales-development/verifications", token),
        commercialRequest<{ items: Proposal[] }>(path + "/pocs", token),
      ]),
    );
    if (r)
      set({
        items: r.value[0].items.filter((x) => x.state === "draft" && x.preview && (!source || x.id===source)),
        pocs: r.value[1].items.filter((x) => x.data.scope === "customer" && !x.data.start_id),
      });
  }
  return (
    <section className="my-3 space-y-2">
      <button type="button" className={secondaryClass} onClick={read} disabled={busy}>
        {source ? "重新核对这份核实单与客户提案" : "从核实单发起客户验证会审"}
      </button>
      <Notice error={error} message={message} />
      {data &&
        (!data.items.length || !data.pocs.length ? (
          <p>需要可转述的核实单、未开测的客户提案。请先在产品核实与验证方案中补齐。</p>
        ) : (
          <>
            <label>
              核实单{" "}
              <select value={id} onChange={(e) => choose(e.target.value)}>
                <option value="">请选择</option>
                {data.items.map((x) => (
                  <option key={x.id} value={x.id}>
                    {x.data?.question} · 第 {x.revision} 版
                  </option>
                ))}
              </select>
            </label>
            {v && (
              <>
                <VerificationSummary item={v} />
                <p>未经授权不得承诺交期。{compare?"销售、架构、产品、交付":"销售、售前、交付、服务"}将分别提交意见。</p>
                <ProjectForm
                  key={id}
                  busy={busy}
                  submit="送四岗独立会审"
                  fields={[
                    {
                      key: "pid",
                      label: "关联客户提案",
                      required: true,
                      options: data.pocs.map((x) => [
                        x.id,
                        x.data.title + " · " + x.data.sample + " · " + x.data.environment,
                      ]),
                    },
                    ...(compare ? comparisonFields : []),
                    {
                      key: "owner",
                      label: "决策人",
                      required: true,
                      options: assignees.map((x) => [x.user_id, x.name]),
                    },
                  ]}
                  send={async (fields) => {
                    const p = data.pocs.find((x) => x.id === fields.pid);
                    if (!p || !v.data) return false;
                    const ok = await open({
                      question: v.data.question,
                      independent_round: true,
                      requested_roles: compare ? ["sales","sa","product","delivery"] : ["sales", "sa", "delivery", "service"],
                      decision_owner_id: fields.owner,
                      basis: {
                        ...(compare ? {strategy:strategy(fields)} : {}),
                        poc_id: p.id,
                        poc_revision: p.revision,
                        verification_id: v.id,
                        verification_revision: v.revision,
                        fingerprint: v.fingerprint,
                        forbidden: "no_delivery_promise",
                      },
                    });
                    if (ok) set(undefined);
                    return ok;
                  }}
                />
              </>
            )}
          </>
        ))}
    </section>
  );
}
type Ticket = {
  revision: number;
  data: {
    status: string;
    spent_fen: number;
    exit_at: string;
    blocked?: boolean;
    purpose: string;
    cap_fen: number;
    success: string;
    failure: string;
  };
};
export function PocStart({
  props,
  review,
}: {
  props: ProjectProps;
  review: { id: string; revision: number; data: Binding };
}) {
  const { token, space, opportunity: o } = props;
  const { perform, busy, message, error } = useCommercialAction(props),
    idem = useIdempotency();
  const [ticket, setTicket] = useState<Ticket | null>();
  const [proposal, setProposal] = useState<Proposal>();
  const [proofs, setProofs] = useState<EvidenceRef[]>([]);
  const pid = review.data.basis?.poc_id,
    base = projectPath(o.id) + "/pocs",
    path = base + "/" + pid + "/start";
  async function load() {
    setTicket(undefined);
    const r = await perform(() =>
      Promise.all([
        commercialRequest<{ item: Ticket | null }>(path, token),
        commercialRequest<{ items: Proposal[] }>(base, token),
        intelligenceApi.signals(token, space.space_id),
      ]),
    );
    if (!r) return;
    setTicket(r.value[0].item);
    setProposal(r.value[1].items.find((x) => x.id === pid));
    setProofs(
      r.value[2].flatMap((s) =>
        s.spans.map((span) => ({
          signal_id: s.id,
          revision_id: s.revision_id,
          span_id: span.id,
          quote: span.text,
        })),
      ),
    );
  }
  const d = ticket?.data,
    p = proposal?.data;
  const fields: ProjectField[] = [
    ...Object.entries({
      purpose: "通过后决定什么",
      customer_owner: "客户负责人",
      customer_input: "客户投入",
      acceptor: "验收人",
      success: "成功标准",
      failure: "失败与退出条件",
    }).map(([key, label]) => ({ key, label, required: true })),
    ...["样本许可", "资源就绪"].map((label, i) => ({
      key: i ? "resources" : "permission",
      label,
      required: true,
      options: proofs
        .filter(
          (x) => x.quote.trim() === (i ? "环境已就绪：" + p?.environment : "授权使用样本：" + p?.sample),
        )
        .map((x) => [x.span_id, x.quote + " · " + x.span_id.slice(0, 8)] as const),
    })),
    { key: "cap_fen", label: "投入上限（分）", kind: "number", min: 1, required: true },
    { key: "requested_fen", label: "申请投入（分）", kind: "number", min: 1, required: true },
    { key: "exit_at", label: "退出及复核日", kind: "datetime-local", required: true },
    { key: "expires_at", label: "授权到期", kind: "datetime-local", required: true },
  ];
  async function save(status: string, input: Record<string, unknown>) {
    const data = { ...input, status, expected_revision: ticket?.revision ?? 0 };
    const r = await perform(() =>
      commercialRequest<Ticket>(path, token, sendJSON({ ...data, idempotency_key: idem({ path, ...data }) })),
    );
    if (r) setTicket(r.value);
    else setTicket(undefined);
    return !!r;
  }
  return (
    <section className="space-y-2 rounded border p-3">
      <strong>内部裁决已记录 · 客户验证另行启动</strong>
      <button type="button" className={secondaryClass} disabled={busy} onClick={load}>
        核对启动条件
      </button>
      <Notice error={error} message={message} />
      {d && (
        <>
          <p>
            {
              (
                {
                  ready: "可投入，尚未开测",
                  running: "执行中",
                  paused: "已暂停",
                  exited: "已退出",
                } as Record<string, string>
              )[d.status]
            }{" "}
            · 已耗 {d.spent_fen / 100} 元 · 退出或复核 {new Date(d.exit_at).toLocaleString()}
          </p>
          {d.blocked ? (
            <p>依据失效，请暂停投入、退出联调并重新核实授权。</p>
          ) : (
            <>
              <p>
                {d.purpose} · 上限 {d.cap_fen / 100} 元 · 通过 {d.success} · 退出 {d.failure}
              </p>
              {d.status !== "exited" && (
                <ProjectForm
                  key={ticket?.revision}
                  busy={busy}
                  submit="确认变更"
                  fields={[
                    {
                      key: "status",
                      label: "操作",
                      required: true,
                      options: [
                        ...(d.status === "ready"
                          ? [["running", "启动客户验证"] as const]
                          : d.status === "running"
                            ? [["paused", "暂停"] as const, ["running", "更新已耗"] as const]
                            : []),
                        ["exited", "退出"],
                      ],
                    },
                    {
                      key: "spent_fen",
                      label: "累计已耗（分）",
                      required: true,
                      kind: "number",
                      initial: String(d.spent_fen),
                      min: d.spent_fen,
                    },
                  ]}
                  send={(f) => {
                    const body: Record<string, unknown> = { ...d, spent_fen: Number(f.spent_fen) };
                    delete body.sample_digest;
                    delete body.poc_id;
                    return save(f.status, body);
                  }}
                />
              )}
            </>
          )}
        </>
      )}
      {p && (ticket === null || (d?.status === "paused" && !d.blocked)) && (
        <>
          <p>
            {p.title} · 需要独立原段“授权使用样本：{p.sample}”及“环境已就绪：{p.environment}
            ”。仅使用经核对的内部凭据。
          </p>
          {fields
            .filter((x) => x.options && !x.options.length)
            .map((x) => (
              <p key={x.key}>待补 {x.label}</p>
            ))}
          <ProjectForm
            fields={fields}
            busy={busy}
            submit="确认允许投入"
            send={(f) =>
              save("ready", {
                ...f,
                cap_fen: Number(f.cap_fen),
                requested_fen: Number(f.requested_fen),
                spent_fen: d?.spent_fen ?? 0,
                owner_id: p.owner_id,
                review_id: review.id,
                review_revision: review.revision,
                basis_digest: review.data.basis_digest,
                poc_revision: review.data.basis?.poc_revision,
                exit_at: new Date(f.exit_at).toISOString(),
                expires_at: new Date(f.expires_at).toISOString(),
                permission: proofs.find((x) => x.span_id === f.permission),
                resources: proofs.find((x) => x.span_id === f.resources),
              })
            }
          />
        </>
      )}
    </section>
  );
}
