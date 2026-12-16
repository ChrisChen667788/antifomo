"use client";
import { useState } from "react";
import { commercialRequest } from "@/lib/api/commercial";
import type { WorkAssignment } from "@/lib/api/commercial-project";
import type { OpportunityStage } from "@/lib/api/commercial-business";
import { ProjectForm, type ProjectField } from "./project-form";
import { Field, fieldClass, Notice } from "./ui";
import {
  useCommercialAction,
  useIdempotency,
  type AuthBoundary,
} from "./use-commercial-action";

type Member = { user_id: string; name: string };
type Prior = { title: string; owner_id: string | null; due_at: string | null };
type Pending = { assignee_id: string; due_at: string; reason: string };
export type PlanItem = {
  stage?: OpportunityStage;
  restricted?: boolean;
  package_receipt?: {
    status: string;
    accepted_at: string | null;
    due_at: string;
  } | null;
  coordination?: {
    initial?: Prior;
    previous?: Prior;
    proof?: string;
    pending?: Pending;
    abandoned?: boolean;
    action?: string;
  };
  latest_review?: { review_id?: string; review_revision?: number };
  blocked_by?: string[];
  parallel?: string[];
  parents?: string[];
  choices?: { id: string; title: string; revision: number }[];
};
const labels: Record<string, string> = {
  propose: "提请改派",
  postpone: "延后跟进",
  depend: "增加前置",
  unlink: "解除前置",
  finish: "核实产物并完成",
  abandon: "放弃行动",
  reopen: "重开行动",
  cancel: "撤销待接收改派",
  accept: "接收行动",
  return: "退回并保留原责",
};
const when = (date?: string | null) =>
  date
    ? new Intl.DateTimeFormat("zh-CN", {
        timeZone: "Asia/Shanghai",
        dateStyle: "medium",
        timeStyle: "short",
      }).format(new Date(date))
    : "待定";
const name = (people: Member[], id: string | null) =>
  people.find((p) => p.user_id === id)?.name ?? (id ? "原成员" : "待指派");
export function PlanReview({
  row,
  people,
  send,
  busy,
}: {
  row: PlanItem & {
    owner_id: string | null;
    status: string;
    title: string;
    due_at: string | null;
  };
  people: Member[];
  busy: boolean;
  send: (payload: Record<string, unknown>) => Promise<boolean>;
}) {
  const [pick, setPick] = useState("");
  const plan = row.coordination;
  const initial = plan?.initial ?? row;
  const pending = plan?.pending;
  const possible =
    row.choices?.filter((r) => !row.parents?.includes(r.id)) ?? [];
  const actions = pending
    ? ["cancel"]
    : plan?.abandoned
      ? ["reopen"]
      : [
          "propose",
          "postpone",
          ...(possible.length ? ["depend"] : []),
          ...(row.parents?.length ? ["unlink"] : []),
          ...(!row.blocked_by?.length ? ["finish"] : []),
          "abandon",
        ];
  const current = actions.includes(pick) ? pick : actions[0];
  const form: ProjectField[] = [];
  if (current === "propose")
    form.push({
      key: "assignee_id",
      label: "拟接收人",
      required: true,
      options: people
        .filter((p) => p.user_id !== row.owner_id)
        .map((p) => [p.user_id, p.name]),
    });
  if (["propose", "postpone"].includes(current))
    form.push({
      key: "follow_up_on",
      label: "拟跟进日（北京时间 18 时）",
      kind: "date",
      required: true,
    });
  if (["depend", "unlink"].includes(current))
    form.push({
      key: "predecessor_id",
      label: "前置行动",
      required: true,
      options: (current === "depend"
        ? possible
        : (row.choices?.filter((c) => row.parents?.includes(c.id)) ?? [])
      ).map((c) => [c.id, c.title]),
    });
  if (current === "finish")
    form.push({ key: "proof", label: "实际产物与依据编号", required: true });
  form.push({
    key: "reason",
    label: "差异原因和下一步",
    kind: "textarea",
    required: true,
  });
  return (
    <article className="space-y-2">
      <p>
        原计划 · {initial.title} · {name(people, initial.owner_id)} ·{" "}
        {when(initial.due_at)}
      </p>
      <p>实际产物 · {plan?.proof || "尚未核实"}</p>
      {row.latest_review?.review_id && (
        <p>
          最近会审 · 第 {row.latest_review.review_revision} 版 ·{" "}
          {row.latest_review.review_id}
        </p>
      )}
      {!!row.blocked_by?.length && (
        <p>等待完成 · {row.blocked_by.join("、")}</p>
      )}
      {!!row.parallel?.length && <p>仍可并行 · {row.parallel.join("、")}</p>}
      {pending && (
        <p>
          等待 {name(people, pending.assignee_id)} 接收，拟跟进{" "}
          {when(pending.due_at)}。接收前仍由 {name(people, row.owner_id)} 负责。
        </p>
      )}
      {row.package_receipt && (
        <p>
          标包行动 ·{" "}
          {row.package_receipt.accepted_at
            ? "已于 " + when(row.package_receipt.accepted_at) + " 接收"
            : "当前尚未接收"}{" "}
          · 回复期限 {when(row.package_receipt.due_at)}
        </p>
      )}
      {row.restricted ? (
        <p>请到原派工单调整归属和期限。</p>
      ) : (
        row.status !== "completed" && (
          <>
            <Field label="周会决定">
              <select
                className={fieldClass}
                value={current}
                onChange={(e) => setPick(e.target.value)}
              >
                {actions.map((a) => (
                  <option value={a} key={a}>
                    {labels[a]}
                  </option>
                ))}
              </select>
            </Field>
            <ProjectForm
              key={current}
              fields={form}
              busy={busy}
              submit={labels[current]}
              send={async (fields) =>
                send({
                  ...fields,
                  ...row.latest_review,
                  action: current,
                  predecessor_revision: row.choices?.find(
                    (c) => c.id === fields.predecessor_id,
                  )?.revision,
                })
              }
            />
          </>
        )
      )}
    </article>
  );
}
export function AssignmentReceipt({
  auth,
  spaceId,
  token,
  task,
  reload,
}: {
  auth: AuthBoundary;
  spaceId: string;
  token: string;
  task: WorkAssignment;
  reload: () => void;
}) {
  const [action, choose] = useState("accept");
  const { perform, busy, error } = useCommercialAction(auth);
  const request = useIdempotency();
  const receipt = task.weekly_receipt;
  if (!receipt) return null;
  return (
    <div className="p-2">
      <p>周会 · {receipt.reason}</p>
      {receipt.pending && (
        <p>
          待接收，拟期限 {when(receipt.pending.due_at)}
          。接收前保留原责任与期限。
        </p>
      )}
      {receipt.abandoned && <p>已放弃，仍会阻塞后续行动。</p>}
      {receipt.can_respond && (
        <>
          <Field label="移交回执">
            <select
              value={action}
              className={fieldClass}
              onChange={(e) => choose(e.target.value)}
            >
              <option value="accept">接收</option>
              <option value="return">退回</option>
            </select>
          </Field>
          <ProjectForm
            key={action}
            busy={busy}
            fields={[
              {
                key: "reason",
                label:
                  action === "accept"
                    ? "计划交付物和跟进安排"
                    : "缺件和退回原因",
                required: true,
              },
            ]}
            submit={labels[action]}
            send={async (fields) => {
              const data = {
                ...fields,
                action,
                expected_revision: task.revision,
              };
              const done = await perform(() =>
                commercialRequest(
                  "/api/commercial/spaces/" +
                    spaceId +
                    "/portfolio/weekly/" +
                    task.id,
                  token,
                  {
                    method: "POST",
                    body: JSON.stringify({
                      ...data,
                      idempotency_key: request([task.id, data]),
                    }),
                  },
                ),
              );
              if (done) reload();
              return !!done;
            }}
          />
          <Notice error={error} />
        </>
      )}
    </div>
  );
}
