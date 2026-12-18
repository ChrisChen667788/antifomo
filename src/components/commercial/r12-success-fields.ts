import type { ProjectField } from "./project-form";
import type { ProjectProps } from "./project-tools";

export interface Ticket {
  id: string;
  revision: number;
  title: string;
}
type MemberItem = {
  id: string;
  title: string;
  evidence?: string;
  finding?: "met" | "gap";
};
interface Health {
  observed_on: string;
  active: number;
  eligible: number;
  successful: number;
  requests: number;
  adoption: number;
  reliability: number;
  health: "green" | "amber" | "red";
  evidence: string;
}
interface Work {
  id: string;
  issue: string;
  measure: string;
  owner_id: string;
  due_on: string;
  status: string;
  by?: string;
  persona?: string;
  attempts: { result: string; evidence: string; review?: { reason: string } }[];
}
export interface Plan {
  impact?: import("./r19-impact-data").Impact;
  delivery_outcomes: {
    title: string;
    revision: number;
    metric: string;
    before: number;
    after: number;
    unit: string;
  }[];
  renewal_checklist: { item: string; ready: boolean; basis: string }[];
  id: string;
  revision: number;
  today: string;
  actions: string[];
  blocking: string[];
  can_renew: boolean;
  source: { title: string; current_revision: number };
  window: null | {
    status: string;
    opens_on: string;
    deadline: string;
    days_left: number;
  };
  data: {
    title: string;
    stage: string;
    ticket: { id: string; revision: number };
    commitments: MemberItem[];
    targets?: { adoption: number; reliability: number };
    observations: Health[];
    interventions: Work[];
    calendar?: {
      expires_on: string;
      notice_days: number;
      lead_days: number;
      reference: string;
    };
    notice?: {
      evidence: string;
      on: string;
      acknowledged?: { evidence: string };
    };
    value?: {
      from: string;
      to: string;
      adoption_change: number;
      reliability_change: number;
      conclusion: string;
      status: string;
      review?: string;
    };
    decision?: {
      choice: string;
      reason: string;
      review?: string;
      verdict?: string;
    };
    handoff?: {
      id: string;
      by: string;
      owner_id: string;
      coach_id?: string;
      coach_changes?: {
        from: string;
        to: string;
        by: string;
        reason: string;
        revision: number;
      }[];
      checklist: MemberItem[];
      scenario: string;
      exercise?: { status: string; response: string; reason?: string };
    };
    history: {
      action: string;
      revision: number;
      at: string;
      by: string;
      note: string;
    }[];
  };
}
export interface Board {
  items: Plan[];
  choices: Ticket[];
}
export const labels: Record<string, string> = {
  impact_submit:"抽样送审",
  impact_confirm:"抽样确认",
  impact_return:"抽样退回",
  impact_withdraw:"抽样撤回",
  impact_improve:"安排改进",
  create: "建立客户成功计划",
  check: "核对服务承诺",
  targets: "设定健康阈值",
  observe: "记录健康观察",
  calendar: "登记合同通知条款",
  intervention: "安排干预",
  complete: "提交干预结果",
  verify: "跨岗位验真",
  notice: "发起内部续约提醒",
  acknowledge: "确认销售跟进",
  value: "编写价值复盘",
  review_value: "复核价值复盘",
  propose: "提请续约决策",
  review_decision: "审核内部建议",
  handoff: "编制交接清单",
  receive: "接收交接事项",
  answer: "提交接班演练",
  coach: "评阅接班演练",
  delegate_coach: "改派带教导师",
  reassign: "改派经办人",
};
export const terms: Record<string, string> = {
  active: "持续跟踪",
  decision_pending: "决策待审",
  decided: "待交接",
  handover: "接班中",
  completed: "已完成交接",
  green: "达标",
  amber: "需关注",
  red: "高风险",
  upcoming: "尚未开始",
  open: "待办理",
  missed: "超过通知期",
  expired: "已到期",
  met: "已履行",
  gap: "有缺口",
  submitted: "待验真",
  returned: "需补充",
  confirmed: "已核实",
  pending: "待复核",
  superseded: "已有新观察",
  renew: "按原条件续约",
  adjust: "调整条件",
  exit: "退出",
  confirm: "确认",
  return: "退回",
};
type Options = [string, string][];
const field = (
  key: string,
  label: string,
  kind?: ProjectField["kind"],
): ProjectField => ({ key, label, kind, required: true });
const options = (key: string, label: string, items: Options): ProjectField => ({
  ...field(key, label),
  options: items,
});
const numeric = (
  key: string,
  label: string,
  min: number,
  max: number,
): ProjectField => ({ ...field(key, label, "number"), min, max, step: 1 });
const date = (key: string, label: string) => field(key, label, "date");
const note = (key: string, label: string) => field(key, label, "textarea");
const verdict: Options = [
  ["confirm", "确认"],
  ["return", "退回补充"],
];
export function actionFields(
  action: string,
  row: Plan,
  props: ProjectProps,
): ProjectField[] {
  const d = row.data,
    tasks = d.interventions,
    h = d.handoff;
  const members = props.assignees.filter(
    (p) =>
      ["owner", "reviewer", "editor"].includes(p.role) &&
      ["sales", "sa", "delivery", "service"].includes(p.persona ?? ""),
  );
  const owners = (exclude?: string): Options =>
    members
      .filter((p) => p.user_id !== exclude)
      .map((p) => [p.user_id, p.name]);
  const interventionIds = (filtered: Work[]): Options =>
    filtered.map((i) => [i.id, i.issue]);
  const evidence = (label: string) => note("evidence", label);
  switch (action) {
    case "check":
      return [
        options(
          "item",
          "服务承诺",
          d.commitments.map((c) => [c.id, c.title]),
        ),
        options("finding", "履行情况", [
          ["met", "已履行"],
          ["gap", "存在缺口"],
        ]),
        evidence("核对依据与位置"),
      ];
    case "targets":
      return [
        numeric("adoption", "目标采用率（%）", 1, 100),
        numeric("reliability", "目标请求成功率（%）", 1, 100),
      ];
    case "observe":
      return [
        date("observed_on", "观察日期"),
        numeric("active", "活跃席位数", 0, 1e9),
        numeric("eligible", "可用席位数", 1, 1e9),
        numeric("successful", "成功请求数", 0, 1e9),
        numeric("requests", "请求总数", 1, 1e9),
        evidence("统计口径及依据"),
      ];
    case "calendar":
      return [
        date("expires_on", "合同到期日"),
        numeric("notice_days", "提前通知天数", 0, 730),
        numeric("lead_days", "内部准备天数", 1, 365),
        note("reference", "合同定位与条款"),
      ];
    case "intervention":
      return [
        field("issue", "风险或服务缺口"),
        note("measure", "干预措施与预期结果"),
        options("owner_id", "执行人", owners()),
        date("due_on", "办理期限"),
      ];
    case "complete":
      return [
        options(
          "item",
          "待办理措施",
          interventionIds(
            tasks.filter(
              (t) =>
                t.owner_id === props.userId &&
                ["open", "returned"].includes(t.status),
            ),
          ),
        ),
        note("result", "实际处理结果"),
        evidence("结果依据"),
      ];
    case "verify":
      return [
        options(
          "item",
          "待验真措施",
          interventionIds(
            tasks.filter(
              (t) =>
                t.status === "submitted" &&
                t.by !== props.userId &&
                t.persona !== props.persona,
            ),
          ),
        ),
        options("verdict", "验真结论", verdict),
        note("reason", "验真依据与意见"),
      ];
    case "notice":
      return [evidence("内部提醒内容与记录位置")];
    case "acknowledge":
      return [evidence("销售跟进安排与责任")];
    case "value":
      return [note("conclusion", "观察区间、客户价值和解释")];
    case "review_value":
    case "review_decision":
    case "coach":
      return [
        options("verdict", "评阅结果", verdict),
        note("reason", "评阅依据与反馈"),
      ];
    case "propose":
      return [
        options(
          "choice",
          "建议方向",
          Object.entries(terms).filter(([k]) =>
            ["adjust", "exit", ...(row.can_renew ? ["renew"] : [])].includes(k),
          ),
        ),
        note("reason", "依据、风险和下一步"),
      ];
    case "handoff":
      return [
        options("owner_id", "接收人", owners(props.userId)),
        note("checklist", "交接事项（每行一项）"),
        note("scenario", "请接收人演练的客户风险情境"),
      ];
    case "receive":
      return [
        options(
          "item",
          "待接收事项",
          (h?.checklist ?? [])
            .filter((i) => !i.evidence)
            .map((i) => [i.id, i.title]),
        ),
        evidence("接收依据与后续责任"),
      ];
    case "answer":
      return [note("response", "接班后的风险判断和行动")];
    case "delegate_coach":
      return [
        options(
          "owner_id",
          "接替导师",
          members
            .filter(
              (m) =>
                ["service", "delivery"].includes(m.persona ?? "") &&
                ![h?.coach_id ?? h?.by, h?.owner_id, props.userId].includes(
                  m.user_id,
                ),
            )
            .map((m) => [m.user_id, m.name]),
        ),
        note("reason", "导师改派原因"),
      ];
    case "reassign": {
      const open = h
        ? [{ id: h.id, label: "接班人", owner: h.owner_id, exclude: h.by }]
        : tasks
            .filter((t) => ["open", "returned"].includes(t.status))
            .map((t) => ({
              id: t.id,
              label: t.issue,
              owner: t.owner_id,
              exclude: "",
            }));
      const pairs: Options = [];
      for (const item of open)
        for (const member of members)
          if (
            member.user_id !== item.owner &&
            member.user_id !== item.exclude &&
            member.user_id !== h?.coach_id
          )
            pairs.push([
              item.id + "/" + member.user_id,
              item.label + " → " + member.name,
            ]);
      return [
        options("assignment", "待改派事项与接替人", pairs),
        note("reason", "改派原因"),
      ];
    }
    default:
      return [];
  }
}
export function bodyFor(
  fields: ProjectField[],
  values: Record<string, string>,
): Record<string, unknown> {
  const body: Record<string, unknown> = { ...values };
  for (const field of fields)
    if (field.kind === "number") body[field.key] = Number(values[field.key]);
  for (const key of ["checklist", "commitments"])
    if (key in values)
      body[key] = values[key]
        .split(/\r?\n/)
        .map((s) => s.trim())
        .filter(Boolean);
  if (values.assignment) {
    [body.item, body.owner_id] = values.assignment.split("/");
    delete body.assignment;
  }
  return body;
}
