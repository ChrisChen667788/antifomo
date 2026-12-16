"use client";
import { useState } from "react";
import { projectPath } from "@/lib/api/commercial-project";
import type { ProjectProps } from "./project-tools";
import { PeriodReadout, type Period } from "./success-period";
import { Disclosure, useAuthorizedRead, post } from "./r8-radar-ui";
import { useWorkspaceNavigation } from "./workspace-navigation";
import { ProjectForm, type ProjectField } from "./project-form";
import { useCommercialAction, useIdempotency } from "./use-commercial-action";
import { Field, fieldClass, Notice } from "./ui";

const choices = {
  pending: "待谈或未决",
  renew: "已签原范围续约",
  adjust: "已签范围调整",
  lost: "确认不续约",
};
const actions = {
  accept: "接收交接",
  return: "退回补件",
  result: "登记客户决定",
  ack: "确认读回",
};
type Row = {
  handoff_id: string;
  handoff_rev: number;
  period: Period;
  actions: (keyof typeof actions)[];
  revision: number;
  status: "waiting" | "accepted" | "returned" | "reported";
  result: {
    choice?: keyof typeof choices;
    accept_note?: string;
    user_view: string;
    payer_view: string;
    note: string;
    decided_on?: string;
    next_check?: string;
    scope_delta?: string;
    expansion_id?: string;
    signed_amount?: { currency: string; value: string };
    proof_ref?: { id: string; version: number; sha256: string };
  };
  receipt?: { data: { recipient_id: string; note: string } };
  expansions: Record<string, string>;
};
type Board = {
  items: Row[];
  totals: Record<keyof typeof choices | "known", number>;
  proofs: { id: string; filename: string; version: number }[];
};
function Card({
  props,
  path,
  row,
  proofs,
  reload,
}: {
  props: ProjectProps;
  path: string;
  row: Row;
  proofs: Board["proofs"];
  reload: () => Promise<void>;
}) {
  const [action, setAction] = useState(row.actions[0]);
  const [choice, setChoice] = useState("pending");
  const { go } = useWorkspaceNavigation();
  const submit = useCommercialAction(props),
    key = useIdempotency();
  const p = row.period,
    r = row.result;
  const person = (id?: string) =>
    props.assignees.find((m) => m.user_id === id)?.name ?? "原成员";
  const fields: ProjectField[] = [];
  if (action === "result") {
    fields.push(
      { key: "user_view", label: "使用方意见", required: true },
      { key: "payer_view", label: "出资方意见", required: true },
    );
    if (choice === "pending")
      fields.push({
        key: "next_check",
        kind: "date",
        label: "下次确认日期",
        required: true,
      });
    else
      fields.push(
        {
          key: "decided_on",
          kind: "date",
          label: "客户决定日期",
          required: true,
        },
        {
          key: "proof_ref",
          label: "客户确认原件",
          required: true,
          options: proofs.map((d) => [
            d.id,
            d.filename + " · 第 " + d.version + " 版",
          ]),
        },
      );
    if (choice === "pending" || choice === "adjust")
      fields.push({
        key: "scope_delta",
        label: choice === "adjust" ? "已签范围变化" : "待谈条件",
        required: choice === "adjust",
      });
    if (Object.keys(row.expansions).length)
      fields.push({
        key: "expansion_id",
        label: "已接收的独立扩展商机",
        options: Object.entries(row.expansions),
      });
  }
  fields.push({
    key: "note",
    label:
      action === "return"
        ? "请列出缺件"
        : action === "ack"
          ? "服务后续安排"
          : action === "accept"
            ? "接单后安排"
            : "回传服务的待办",
    required: true,
  });
  return (
    <article className="space-y-2 border-t pt-3">
      <h4>
        交接第 {row.handoff_rev} 版 · {p.contract_ref} · {p.period_start} 至{" "}
        {p.period_end}（止日不含）
      </h4>
      <p>
        内部意见 ·{" "}
        {p.internal_choice
          ? { renew: "建议续约", adjust: "建议调整", exit: "建议退出" }[
              p.internal_choice
            ]
          : "未给出"}{" "}
        · 销售
        {
          {
            waiting: "待接单",
            returned: "已退回",
            accepted: "已接单",
            reported: "已回传",
          }[row.status]
        }{" "}
        {r.accept_note}
      </p>
      <details>
        <summary>查看原交接与服务风险</summary>
        <PeriodReadout
          item={p}
          opportunityId={props.opportunity.id}
          person={person}
        />
      </details>
      {r.choice && (
        <>
          <p>
            客户选择 · {choices[r.choice]} ·{" "}
            {r.decided_on ?? "下次确认 " + r.next_check} {r.scope_delta}
          </p>
          <p>
            使用方 · {r.user_view}　出资方 · {r.payer_view}
          </p>
          {r.proof_ref && (
            <p>
              原件第 {r.proof_ref.version} 版 · 摘要{" "}
              {r.proof_ref.sha256.slice(0, 12)}
            </p>
          )}
          <p>
            签署额 ·{" "}
            {r.signed_amount
              ? r.signed_amount.currency + " " + r.signed_amount.value
              : "未登记"}{" "}
            · 不自动确认收入
          </p>
          {r.expansion_id && (
            <button
              className="cu-text-action"
              type="button"
              onClick={() =>
                go({
                  tab: "business",
                  opportunityId: r.expansion_id,
                  section: "overview",
                  tool: undefined,
                  caseId: undefined,
                })
              }
            >
              打开扩展商机 · {row.expansions[r.expansion_id]}
            </button>
          )}
          <p>
            服务待办 · {r.note} ·{" "}
            {row.receipt
              ? person(row.receipt.data.recipient_id) +
                " 已读回 · " +
                row.receipt.data.note
              : "等待读回"}
          </p>
        </>
      )}
      {row.actions.length > 1 && (
        <Field label="办理交接">
          <select
            className={fieldClass}
            value={action}
            onChange={(e) => setAction(e.target.value as keyof typeof actions)}
          >
            {row.actions.map((a) => (
              <option value={a} key={a}>
                {actions[a]}
              </option>
            ))}
          </select>
        </Field>
      )}
      {action === "result" && (
        <>
          <Field label="客户选择">
            <select
              className={fieldClass}
              value={choice}
              onChange={(e) => setChoice(e.target.value)}
            >
              {Object.entries(choices).map(([k, v]) => (
                <option value={k} key={k}>
                  {v}
                </option>
              ))}
            </select>
          </Field>
          {choice === "pending" ? (
            <p>口头意向和讨论中的调整仍为未决。</p>
          ) : (
            <p>
              请先上传当前项目的确认原件，逐行写明“合同 {p.contract_ref} 期间{" "}
              {p.period_start} 至 {p.period_end}”“客户决定{" "}
              {choices[choice as keyof typeof choices]} 年-月-日”
              {choice === "adjust" && "和“范围变化 调整内容”"}。
            </p>
          )}
        </>
      )}
      {action && (
        <ProjectForm
          key={action}
          fields={fields}
          submit={actions[action]}
          busy={submit.busy}
          send={async (values) => {
            const body = {
              ...values,
              action,
              expected_revision: row.revision,
              handoff_rev: row.handoff_rev,
              ...(action === "result"
                ? { choice, expansion_id: values.expansion_id || undefined }
                : {}),
            };
            const done = await submit.perform(() =>
              post(path, props.token, {
                ...body,
                idempotency_key: key([path, body]),
              }),
            );
            if (done) await reload();
            return !!done;
          }}
        />
      )}
      <Notice error={submit.error} />
    </article>
  );
}
function Read({ props }: { props: ProjectProps }) {
  const url = projectPath(props.opportunity.id) + "/fulfillment/renewals";
  const read = useAuthorizedRead<Board>(url, props.token, props),
    board = read.data;
  if (!board)
    return (
      <Notice
        error={read.error}
        message={read.busy ? "核对交接中…" : undefined}
      />
    );
  const t = board.totals;
  if (!board.items.length)
    return <p>暂无可见交接。请服务人员先在客户成功计划中发出本期交接。</p>;
  return (
    <>
      <p>
        已知选择 {t.known} 单 · 原范围续约 {t.renew} · 调整 {t.adjust} · 流失{" "}
        {t.lost} · 未决另列 {t.pending}
      </p>
      {board.items.map((row) => (
        <Card
          key={[row.handoff_id, row.handoff_rev, row.revision].join("/")}
          path={url + "/" + row.handoff_id}
          row={row}
          proofs={board.proofs}
          reload={read.reload}
          props={props}
        />
      ))}
    </>
  );
}
export function RenewalResults({ props }: { props: ProjectProps }) {
  return (
    <Disclosure title="按合同期间登记客户决定">
      <Read props={props} />
    </Disclosure>
  );
}
