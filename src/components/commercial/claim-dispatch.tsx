"use client";
import { useState, type FormEvent } from "react";
import type { ClaimComparisonData } from "./claim-comparison";
import { post, useAuthorizedRead } from "./r8-radar-ui";
import { formatTime, type IntelligenceProps } from "./source-panels";
import { useCommercialAction, useIdempotency } from "./use-commercial-action";
import { buttonClass, fieldClass, Notice, secondaryClass } from "./ui";
type Role = "sales" | "presales";
type Task = {
  status: string;
  assignee_id: string;
  assignee_name?: string;
  due_at: string;
  accepted_at: string | null;
  missing?: string;
  assignment_id: string;
};
type Event = {
  actor_name?: string;
  assignee_name?: string;
  partner_name?: string;
  previous_assignee_name?: string;
  supplement_name?: string;
  action: string;
  role: Role;
  at: string;
  note: string;
  due_at: string;
};
type Pair = {
  lot_id: string | null;
  revision: number;
  owner_id: string;
  owner_name: string;
  meeting_id: string;
  customer_confirmation: string;
  customer_evidence?: string;
  purpose: string;
  customer_todo: string;
  next_contact: string;
  hypothesis: string;
  deliverable: string;
  tasks: Record<Role, Task>;
  events: Event[];
  requires_review: boolean;
};
export type DispatchData = { owner_revision: number; items: Pair[] };
export type DispatchNotice = {
  signal_id: string;
  due_at?: string;
  title: string;
  lot_id: string | null;
  role: Role;
  status: string;
};
type Props = IntelligenceProps & {
  userId?: string;
  persona?: string;
  scope: ClaimComparisonData;
  data: DispatchData;
  path: string;
  refresh: () => Promise<void>;
};
const labels: Record<string, string> = {
  sales: "销售",
  presales: "售前",
  dispatch: "认领并派工",
  pending: "待接收",
  accepted: "已接收",
  returned: "待补件",
  deferred: "已延期",
  withdrawn: "已撤回",
  abandoned: "已放弃",
  accept: "接收行动",
  return: "缺件退回",
  defer: "延期",
  withdraw: "撤回",
  abandon: "放弃",
  reassign: "改派",
  confirm_customer: "登记客户确认",
  reclaim: "重新认领",
  realign: "确认复核安排",
};
type Member = { user_id: string; name: string; persona?: string };
export function DispatchNotices({
  items,
  open,
}: {
  items: DispatchNotice[];
  open: (id: string) => void;
}) {
  return (
    <section className="af-monitor-card af-monitor-pad">
      <h3>与我相关的标包行动</h3>
      {items.map((n) => (
        <button
          type="button"
          className="af-monitor-link"
          key={[n.signal_id, n.lot_id, n.role].join(":")}
          onClick={() => open(n.signal_id)}
        >
          {n.title} · {n.lot_id ?? "未分"} 包 · {labels[n.role]} ·{" "}
          {labels[n.status]}
          {n.due_at && " · " + formatTime(n.due_at)}
        </button>
      ))}
    </section>
  );
}
const delegation = [
  ["purpose", "本次决策用途"],
  ["customer_todo", "客户待办"],
  ["next_contact", "下次接触安排"],
  ["hypothesis", "售前验证假设"],
  ["deliverable", "售前需交付的材料"],
];
const roles: Role[] = ["sales", "presales"];
function receivers(members: Member[], role: Role) {
  return members.filter((m) =>
    role === "sales"
      ? m.persona === "sales"
      : ["sa", "product"].includes(m.persona ?? ""),
  );
}
function Form({
  props,
  lot,
  pair,
  role,
  people,
}: {
  props: Props;
  lot: ClaimComparisonData["lots"][number];
  pair?: Pair;
  role: Role;
  people: Member[];
}) {
  const command = useCommercialAction(props);
  const idem = useIdempotency();
  const [choice, setChoice] = useState("");
  const task = pair?.tasks[role];
  const lead = pair?.owner_id === props.userId;
  const mine = task?.assignee_id === props.userId;
  const closed = task && ["withdrawn", "abandoned"].includes(task.status);
  const actions: string[] = [];
  if (!pair) actions.push("dispatch");
  else if (pair.requires_review) {
    if (
      lead &&
      role === "sales" &&
      lot.selection &&
      lot.selection.action !== "verify"
    )
      actions.push("realign");
  } else {
    if (mine && ["pending", "deferred"].includes(task!.status))
      actions.push("accept");
    if (mine && ["pending", "accepted", "deferred"].includes(task!.status))
      actions.push("return");
    if (mine && ["pending", "accepted"].includes(task!.status))
      actions.push("defer");
    if (
      lead &&
      role === "sales" &&
      task?.status === "accepted" &&
      pair.customer_confirmation !== "confirmed"
    )
      actions.push("confirm_customer");
    if (
      closed &&
      (role === "sales"
        ? props.persona === "sales"
        : ["sa", "product"].includes(props.persona ?? ""))
    )
      actions.push("reclaim");
    if (lead || props.space.role === "owner") {
      actions.push("reassign");
      if (!closed) actions.push("withdraw", "abandon");
    }
  }
  const effective = actions.includes(choice) ? choice : actions[0];
  const needsMember = ["dispatch", "reassign", "return"].includes(effective);
  const due = ["dispatch", "reassign", "defer", "reclaim"].includes(effective);
  const recipients =
    effective === "return"
      ? people
      : receivers(people, effective === "dispatch" ? "presales" : role);
  if (!actions.length) return null;
  async function send(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const fields = Object.fromEntries(new FormData(e.currentTarget));
    if (typeof fields.due_at === "string")
      fields.due_at = new Date(fields.due_at + ":00+08:00").toISOString();
    const body = {
      ...fields,
      action: effective,
      role,
      lot_id: lot.lot_id,
      owner_revision: props.data.owner_revision,
      expected_revision: pair?.revision ?? 0,
      match_revision: lot.revision,
    };
    const done = await command.perform(() =>
      post(props.path + "/assignments", props.token, {
        ...body,
        idempotency_key: idem(body),
      }),
    );
    if (done) await props.refresh();
  }
  return (
    <form onSubmit={send} className="grid gap-2" key={effective}>
      {pair && (
        <label>
          {labels[role]}办理动作
          <select
            className={fieldClass}
            value={effective}
            onChange={(e) => setChoice(e.target.value)}
          >
            {actions.map((a) => (
              <option key={a} value={a}>
                {labels[a]}
              </option>
            ))}
          </select>
        </label>
      )}
      {!pair &&
        delegation.map(([key, name]) => (
          <label key={key}>
            {name}
            <input className={fieldClass} required maxLength={400} name={key} />
          </label>
        ))}
      {needsMember && (
        <label>
          {effective === "return"
            ? "补件人"
            : effective === "dispatch"
              ? "售前接收人"
              : "改派给"}
          <select
            required
            name="assignee_id"
            defaultValue=""
            className={fieldClass}
          >
            <option value="">请选择成员</option>
            {recipients.map((m) => (
              <option key={m.user_id} value={m.user_id}>
                {m.name}
              </option>
            ))}
          </select>
        </label>
      )}
      {due && (
        <label>
          回复期限（北京时间）
          <input
            name="due_at"
            type="datetime-local"
            required
            className={fieldClass}
          />
        </label>
      )}
      {pair && effective !== "accept" && (
        <label>
          {effective === "return"
            ? "缺少的材料"
            : effective === "confirm_customer"
              ? "客户明确回复的依据"
              : "办理原因"}
          <textarea
            name="note"
            required
            maxLength={1000}
            className={fieldClass}
          />
        </label>
      )}
      <button className={buttonClass} disabled={command.busy}>
        {labels[effective]}
      </button>
      <Notice error={command.error} />
      {command.error && (
        <button
          className={secondaryClass}
          type="button"
          onClick={() => void props.refresh()}
        >
          重读最新负责人和派工状态
        </button>
      )}
    </form>
  );
}
export function ClaimDispatch(props: Props) {
  const [lot, setLot] = useState("");
  const people = useAuthorizedRead<Member[]>(
    "/api/commercial/spaces/" +
      encodeURIComponent(props.space.space_id) +
      "/assignees",
    props.token,
    props,
  );
  const entries = props.scope.lots.filter(
    (l) =>
      (l.selection && l.selection.action !== "verify") ||
      props.data.items.some((it) => it.lot_id === l.lot_id),
  );
  const scope = entries.find((l) => l.lot_id === lot) ?? entries[0];
  if (!scope) return null;
  const pair = props.data.items.find((it) => it.lot_id === scope.lot_id);
  return (
    <section className="my-3 rounded border p-3">
      <h4 className="font-semibold">标包派工单</h4>
      <label>
        办理标包
        <select
          className={fieldClass}
          value={scope.lot_id ?? ""}
          onChange={(e) => setLot(e.target.value)}
        >
          {entries.map((l) => (
            <option key={l.lot_id} value={l.lot_id ?? ""}>
              {l.lot_id ?? "未分"} 包
            </option>
          ))}
        </select>
      </label>
      <Notice error={people.error} />
      {pair ? (
        <>
          <p>
            当前主责 {pair.owner_name} ·{" "}
            {pair.customer_confirmation === "confirmed"
              ? "客户已确认 · " + pair.customer_evidence
              : "客户待确认"}
          </p>
          {pair.requires_review && (
            <p>公告依据已更新，请先重新核对主体与标包。</p>
          )}
          <div className="grid gap-3 md:grid-cols-2">
            {roles.map((role) => {
              const task = pair.tasks[role];
              return (
                <section key={role} className="rounded border p-2">
                  <h5 className="font-semibold">
                    {labels[role]} · {task.assignee_name ?? "团队成员"} ·{" "}
                    {labels[task.status]}
                  </h5>
                  {role === "sales" ? (
                    <p>
                      {pair.purpose} · 客户待办 {pair.customer_todo} ·{" "}
                      {pair.next_contact}
                    </p>
                  ) : (
                    <p>
                      验证 {pair.hypothesis} · 交付 {pair.deliverable}
                    </p>
                  )}
                  <p>
                    期限 {formatTime(task.due_at)}
                    {task.accepted_at &&
                      " · 接收于 " + formatTime(task.accepted_at)}
                  </p>
                  {task.missing && <p>待补 {task.missing}</p>}
                  <Form
                    key={task.assignment_id + ":" + pair.revision}
                    props={props}
                    role={role}
                    pair={pair}
                    lot={scope}
                    people={people.data ?? []}
                  />
                </section>
              );
            })}
          </div>
          <details>
            <summary className="cursor-pointer">责任变化与联访编号</summary>
            <p className="break-all">{pair.meeting_id}</p>
            {pair.events.map((e, i) => (
              <p key={i}>
                {formatTime(e.at)} · {e.actor_name} · {labels[e.role]} ·{" "}
                {labels[e.action]}
                {e.previous_assignee_name &&
                  e.previous_assignee_name !== e.assignee_name &&
                  " · 原接收人 " + e.previous_assignee_name}
                {e.assignee_name && " · 接收人 " + e.assignee_name}
                {e.partner_name && " · 售前 " + e.partner_name}
                {e.supplement_name && " · 补件人 " + e.supplement_name}
                {e.note && " · " + e.note} · 期限 {formatTime(e.due_at)}
              </p>
            ))}
          </details>
        </>
      ) : props.persona === "sales" ? (
        <Form
          key={scope.lot_id}
          props={props}
          role="sales"
          lot={scope}
          people={people.data ?? []}
        />
      ) : (
        <p>等待销售确认分派。</p>
      )}
    </section>
  );
}
