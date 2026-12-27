import type { Assignee } from "@/lib/api/commercial-business";
import type { ProjectField } from "./project-form";

type Pin = {
  delivery_id: string;
  revision: number;
  purpose: string;
  item_id: string;
};
export type Scope = Pin & { title: string; criteria: string };
type Ticket = { id: string; revision: number; title: string; scope: Pin };
type Sample = {
  run_id?: string;
  trace_id?: string;
  parent_run?: string | null;
  basis_digest?: string;
  conditions_digest?: string;
  kind?: string;
  author?: string;
  workflow_minutes?: number;
  minutes_saved?: number;
  tested: number;
  passed: number;
  proof: string;
  percent: number;
  meets: boolean;
};
type Dependency = {
  id: string;
  requirement: string;
  owner_id: string;
  owner_name?: string;
  author: string;
  proof?: string;
  reassignments?: {
    from_owner_id: string;
    from_owner_name?: string | null;
    to_owner_id: string;
    to_owner_name?: string;
    actor_id: string;
    reason: string;
    at: string;
  }[];
};
export interface CustomerReport {
  packet_digest: string;
  revision: number;
  minimum_percent: number;
  runs: {
    kind: string;
    tested: number;
    passed: number;
    percent: number;
    meets: boolean;
  }[];
}
type Packet = {
  customer_report?: CustomerReport;
  digest: string;
  revision: number;
  withdrawn?: { reason: string };
  receipt?: {
    packet_digest?: string;
    locator: string;
    decision: string;
    file_hash: string;
    contact: string;
    note: string;
    author: string;
    received_on: string;
    checked?: { finding: string };
  };
  contents: {
    boundary: string;
    protocol: { population: string };
    samples: Sample[];
  };
};
type Watch = {
  ticket: { id: string; revision: number };
  title: string;
  target_minutes: number;
  opened_at: string;
  case_first_response_minutes: number | null;
  response?: { elapsed_minutes: number; within_target: boolean; proof: string };
};
type Outcome = {
  metric: string;
  unit: string;
  before: number;
  after: number;
  relative_percent: number | null;
  delta: number;
  baseline_on: string;
  observed_on: string;
  proof: string;
  author: string;
  decision?: string;
  finding?: string;
};
type Lesson = {
  question: string;
  rubric?: string;
  author: string;
  answers: {
    learner_id: string;
    answer: string;
    decision?: string;
    feedback?: string;
  }[];
};
export type Lot = {
  id: string;
  revision: number;
  scope_title: string;
  criteria: string;
  data: {
    scope: Pin;
    title: string;
    boundary: string;
    state: string;
    dependencies: Dependency[];
    history_only?: boolean;
    verifier_id?: string;
    corrections?: { author: string }[];
    protocol?: {
      population: string;
      sample_ids?: string[];
      sample_name?: string;
      environment?: string;
      script_version?: string;
      basis_digest?: string;
      conditions_digest?: string;
      route?: "process" | "data" | "ai";
      baseline_minutes?: number;
      poc?: { success: string; acceptance: string } | null;
      sample_size: number;
      minimum_percent: number;
    };
    correction?: { cause: string; fix: string; author: string };
    drill?: { rollback_steps: string; result: string; proof: string };
    takeover?: { runbook: string };
    samples: Sample[];
    packets: Packet[];
    watches: Watch[];
    outcome?: Outcome;
    lesson?: Lesson;
  };
};
export type Board = {
  items: Lot[];
  choices: Scope[];
  unmapped: Scope[];
  tickets: Ticket[];
  receipt_files?: {
    id: string;
    filename: string;
    version: number;
    sha256: string;
  }[];
  proposals?: {
    id: string;
    revision: number;
    title: string;
    sample: string;
    environment: string;
    success: string;
  }[];
  needs_proposal?: boolean;
};
export function scopeKey(pin: Pin) {
  return [pin.delivery_id, pin.revision, pin.purpose, pin.item_id].join("/");
}
export const stateLabels: Record<string, string> = {
  draft: "准备范围",
  planned: "待抽验",
  failed: "待整改",
  corrected: "待整改重跑",
  verification_pending: "技术达标，待独立复验",
  passed: "复验通过，待封卷",
  sealed: "待客户回执",
  receipt_pending: "待核对回执",
  receipt_checked: "待上线演练",
  launch_ready: "待服务接管",
  operating: "运行跟踪",
};
export const actionLabels: Record<string, string> = {
  create: "建立验收批次",
  dependency: "登记前置条件",
  reassign_dependency: "改派核实人",
  verify_dependency: "核实前置条件",
  protocol: "制定抽样方案",
  sample: "记录抽验结果",
  correct: "提交整改",
  retest: "登记整改重跑",
  verify_sample: "提交独立复验",
  assign_verifier: "指定或改派复验人",
  seal: "冻结验收证据包",
  withdraw: "撤回证据包",
  receipt: "登记客户反馈",
  verify_receipt: "核对回执原件",
  drill: "记录上线回退演练",
  takeover: "接收上线值守",
  watch: "跟踪首响",
  reply: "登记工单首响",
  outcome: "录入指标对照",
  review_outcome: "核定指标",
  lesson: "编制带教案例",
  answer: "提交项目复述",
  coach: "反馈学员作答",
};
export type Options = [string, string][];
const text = (key: string, label: string): ProjectField => ({
  key,
  label,
  required: true,
});
const num = (
  key: string,
  label: string,
  min = 0,
  max?: number,
  step = 1,
): ProjectField => ({ ...text(key, label), kind: "number", min, max, step });
const date = (key: string, label: string): ProjectField => ({
  ...text(key, label),
  kind: "date",
});
const select = (
  key: string,
  label: string,
  options: Options,
): ProjectField => ({ ...text(key, label), options });
export type Action = { key: string; fields: ProjectField[]; file?: boolean };
export function lotActions(
  row: Lot,
  board: Board,
  persona: string,
  user: string,
  people: Assignee[],
  isSpaceOwner = false,
): Action[] {
  const d = row.data,
    op: Action[] = [];
  const build = ["sa", "delivery"].includes(persona),
    review = build || persona === "service";
  const add = (key: string, fields: ProjectField[] = [], file = false) =>
    op.push({ key, fields, file });
  if (d.history_only) return [];
  const conditions: ProjectField[] = [
    { ...text("sample_ids", "样本编号（每行一项）"), kind: "textarea" },
    text("environment", "环境与设备版本"),
    text("script_version", "脚本版本"),
  ];
  const sampleFields = [
    ...conditions,
    num("tested", "本轮检查数", 1, 1_000_000),
    num("passed", "其中合格数", 0, 1_000_000),
    num(
      "workflow_minutes",
      "全流程每件人分钟（含人工复核）",
      0.01,
      1_000_000,
      0.01,
    ),
    text("proof", "抽样记录位置与结果"),
  ];
  if (d.state === "draft") {
    const reviewers = people.filter(
      (p) =>
        p.user_id !== user &&
        ["owner", "editor", "reviewer"].includes(p.role) &&
        ["sa", "delivery", "service"].includes(p.persona ?? ""),
    );
    if (build) {
      const owners: Options = reviewers.map((p) => [p.user_id, p.name]);
      if (owners.length)
        add("dependency", [
          text("requirement", "前置条件"),
          select("owner_id", "核实人", owners),
        ]);
      if (
        d.dependencies.every((x) => x.proof) &&
        (!board.needs_proposal || board.proposals?.length)
      )
        add("protocol", [
          ...(board.needs_proposal
            ? [
                select(
                  "proposal",
                  "本次客户验证",
                  (board.proposals ?? []).map((p) => [
                    p.id + "/" + p.revision,
                    p.title +
                      " · 第 " +
                      p.revision +
                      " 版 · " +
                      p.sample +
                      " · " +
                      p.environment +
                      " · " +
                      p.success,
                  ]),
                ),
              ]
            : []),
          select("route", "本批比较方法", [
            ["process", "流程调整"],
            ["data", "数据改进"],
            ["ai", "新增 AI"],
          ]),
          text("sample_name", "样本名称与版次"),
          ...conditions,
          num("baseline_minutes", "原方法每件人分钟", 0.01, 1_000_000, 0.01),
          text("population", "抽样范围及方法"),
          num("sample_size", "计划检查数", 1, 10_000),
          num("minimum_percent", "最低合格率（%）", 1, 100),
        ]);
    }
    if (build || isSpaceOwner) {
      const choices: Options = [];
      for (const dep of d.dependencies.filter((x) => !x.proof)) {
        const excluded = new Set([
          dep.owner_id,
          dep.author,
          ...(dep.reassignments ?? []).map((change) => change.actor_id),
        ]);
        for (const member of reviewers.filter(
          (p) => !excluded.has(p.user_id),
        )) {
          choices.push([
            dep.id + "/" + member.user_id,
            dep.requirement + " → " + member.name,
          ]);
        }
      }
      if (choices.length)
        add("reassign_dependency", [
          select("assignment", "待核条件与接替人", choices),
          text("reason", "改派原因"),
        ]);
    }
    const pending: Options = d.dependencies
      .filter((x) => !x.proof && x.author !== user && x.owner_id === user)
      .map((x) => [x.id, x.requirement]);
    if (review && pending.length)
      add("verify_dependency", [
        select("dependency_id", "待核条件", pending),
        text("proof", "核实依据"),
      ]);
  }
  if (d.state === "planned" && review) add("sample", sampleFields);
  if (d.state === "failed" && build)
    add("correct", [text("cause", "偏差原因"), text("fix", "整改内容")]);
  if (d.state === "corrected" && review) add("retest", sampleFields);
  if (d.state === "verification_pending") {
    const excluded = new Set([
      d.samples.at(-1)?.author,
      d.correction?.author,
      ...(d.corrections ?? []).map((c) => c.author),
    ]);
    if (
      review &&
      !excluded.has(user) &&
      (!d.verifier_id || d.verifier_id === user)
    )
      add("verify_sample", sampleFields);
    const choices: Options = people
      .filter(
        (p) =>
          p.user_id !== user &&
          p.user_id !== d.verifier_id &&
          !excluded.has(p.user_id) &&
          ["owner", "editor", "reviewer"].includes(p.role) &&
          ["sa", "delivery", "service"].includes(p.persona ?? ""),
      )
      .map((p) => [p.user_id, p.name]);
    if (build && choices.length)
      add("assign_verifier", [
        select("verifier_id", "下一位复验人", choices),
        text("reason", "安排或改派理由"),
      ]);
  }
  if (d.state === "passed" && build) add("seal");
  if (["sealed", "receipt_pending"].includes(d.state) && build)
    add("withdraw", [text("reason", "撤回原因")]);
  if (d.state === "sealed" && (build || persona === "sales"))
    add(
      "receipt",
      [
        select(
          "attachment_id",
          "已归档的项目回执",
          (board.receipt_files ?? []).map((f) => [
            f.id,
            f.filename +
              " · 第 " +
              f.version +
              " 版 · " +
              f.sha256.slice(0, 10),
          ]),
        ),
        text("packet_digest", "回执中注明的证据包 SHA-256"),
        text("contact", "反馈方及职务"),
        date("received_on", "收到日期"),
        select("decision", "回执意见", [
          ["accepted", "同意本批验收"],
          ["returned", "退回整改"],
        ]),
        text("locator", "团队档案位置或编号"),
        text("note", "回执原意"),
      ],
      true,
    );
  if (
    d.state === "receipt_pending" &&
    review &&
    d.packets.at(-1)?.receipt?.author !== user
  )
    add(
      "verify_receipt",
      [
        text("packet_digest", "原件中的证据包 SHA-256"),
        text("finding", "核对意见"),
      ],
      true,
    );
  if (
    ["receipt_checked", "launch_ready"].includes(d.state) &&
    persona === "delivery"
  )
    add("drill", [
      text("rollback_steps", "回退步骤"),
      select("result", "演练结果", [
        ["ready", "可切换"],
        ["failed", "待重演"],
      ]),
      text("proof", "演练记录"),
    ]);
  if (d.state === "launch_ready" && persona === "service")
    add("takeover", [text("runbook", "值守手册及联系路径")]);
  if (d.state !== "operating") return op;
  const tickets: Options = board.tickets
    .filter(
      (t) =>
        scopeKey(t.scope) === scopeKey(d.scope) &&
        !d.watches.some((w) => w.ticket.id === t.id),
    )
    .map((t) => [t.id, t.title]);
  if (persona === "service" && tickets.length)
    add("watch", [
      select("ticket", "服务工单", tickets),
      num("target_minutes", "首响应目标（自然分钟）", 1, 525600),
    ]);
  const unanswered: Options = d.watches
    .filter((w) => !w.response)
    .map((w) => [w.ticket.id, w.title]);
  if (persona === "service" && unanswered.length)
    add("reply", [
      select("ticket_id", "待首响工单", unanswered),
      { ...text("responded_at", "首响当地时间"), kind: "datetime-local" },
      text("proof", "首响记录位置"),
    ]);
  if (review && (!d.outcome || d.outcome.decision === "return"))
    add("outcome", [
      text("metric", "观测指标"),
      text("unit", "计量单位"),
      select("direction", "改善方向", [
        ["lower", "越低越好"],
        ["higher", "越高越好"],
      ]),
      date("baseline_on", "基线日期"),
      num("before", "基线值", 0, 1e15, 0.000001),
      date("observed_on", "观察日期"),
      num("after", "实测值", 0, 1e15, 0.000001),
      text("proof", "相同口径的两期观测依据"),
    ]);
  if (review && d.outcome && !d.outcome.decision && d.outcome.author !== user)
    add("review_outcome", [
      select("decision", "核定意见", [
        ["confirm", "口径一致"],
        ["return", "退回重采"],
      ]),
      text("finding", "核定说明"),
    ]);
  if (review && d.outcome?.decision === "confirm" && !d.lesson)
    add("lesson", [
      text("question", "给新人的情境题"),
      text("rubric", "导师核对要点"),
    ]);
  if (d.lesson) {
    const mine = d.lesson.answers.filter((a) => a.learner_id === user).at(-1);
    if (
      (review || persona === "sales") &&
      user !== d.lesson.author &&
      (!mine || mine.decision === "retry")
    )
      add("answer", [text("answer", "我的复述与下一步")]);
    const pending: Options = d.lesson.answers
      .filter((a) => !a.decision)
      .map((a) => [
        a.learner_id,
        people.find((p) => p.user_id === a.learner_id)?.name ?? a.learner_id,
      ]);
    if (user === d.lesson.author && pending.length)
      add("coach", [
        select("learner_id", "待反馈成员", pending),
        select("decision", "掌握情况", [
          ["mastered", "已掌握"],
          ["retry", "补充作答"],
        ]),
        text("feedback", "导师反馈"),
      ]);
  }
  return op;
}

export function operationBody(
  action: Action,
  values: Record<string, string>,
  board: Board,
  fileHash: string,
): Record<string, unknown> {
  const body: Record<string, unknown> = { ...values, action: action.key };
  for (const f of action.fields) {
    if (f.kind === "number") body[f.key] = Number(values[f.key]);
    if (f.kind === "datetime-local")
      body[f.key] = new Date(values[f.key]).toISOString();
  }
  if (values.sample_ids)
    body.sample_ids = values.sample_ids
      .split(/\r?\n/)
      .map((s) => s.trim())
      .filter(Boolean);
  if (values.proposal) {
    const [id, revision] = values.proposal.split("/");
    body.poc_id = id;
    body.poc_revision = Number(revision);
    delete body.proposal;
  }
  if (action.key === "watch") {
    const ticket = board.tickets.find((t) => t.id === values.ticket);
    if (ticket) body.ticket = { id: ticket.id, revision: ticket.revision };
  }
  if (action.key === "reassign_dependency") {
    [body.dependency_id, body.owner_id] = values.assignment.split("/");
    delete body.assignment;
  }
  if (action.file) body.file_hash = fileHash;
  return body;
}
