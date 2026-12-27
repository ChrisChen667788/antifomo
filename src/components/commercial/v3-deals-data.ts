import { labels } from "./r22-deals-data";

type Source = {
  id: string;
  span_id?: string;
  at?: string;
  note?: string;
  valid?: boolean;
  owner?: string;
  mine?: boolean;
};
type Person = Source & {
  seats: string[];
  active: boolean;
  alias: string;
  org?: string;
  legacy?: boolean;
  direct: boolean;
};
type Link = Source & {
  relation: string;
  active: boolean;
  origin: string;
  target: string;
  until?: string;
};
type Scope = Source & {
  org: string;
  lot: string;
  topic: string;
  active: boolean;
  panel?: Source & {
    minimum: number;
    clause: string;
    required: string[];
    members: string[];
  };
  yes: string[];
  missing: string[];
  veto: boolean;
  present: string[];
  deciders: string[];
};
type Mandate = Source & {
  matter: string;
  right: string;
  person: string;
  starts: string;
  until: string;
  active: boolean;
  transferable: boolean;
  chain?: string[];
};
type Assessment = {
  matter: string;
  person: string;
  conflict: boolean;
  opinion: string;
  ruling?: Source;
  observations: (Source & { opinion: string })[];
};
type Task = Source & {
  customer_task: string;
  matter: string;
  person: string;
  assignee?: string;
  role?: string;
  authority?: string;
  can_reconnect?: boolean;
  changes?: (Source & {
    previous_person: string;
    person: string;
    previous_assignee: string;
    assignee: string;
    previous_role: string;
    role: string;
    previous_source?: string;
    previous_note?: string;
  })[];
  gate: string;
  depends: string[];
  due: string;
  state: string;
  can_edit?: boolean;
  supported?: boolean;
  legacy?: boolean;
};
type Path = { independent: number; paths: string[][]; shared: string[] };
type Access = { routes: Record<string, Path>; limited: boolean };
type Issue = { reason: string; item: string };
export type Trial = Source & {
  target: string;
  matter: string;
  metrics: Record<string, string | number>[];
  gaps: string[];
  tested: Record<string, string | number>;
  required: Record<string, string | number>;
};
export type DecisionView = Access & {
  simulation?: Access & { excluded: string };
  people: Person[];
  links: Link[];
  matters: Scope[];
  grants: Mandate[];
  opinions: Assessment[];
  tasks: Task[];
  receipts: (Source & {
    item: string;
    opinion: string;
    quote: string;
    withdrawn: boolean;
    historical?: boolean;
    offset?: number;
    person?: string;
    matter?: string;
  })[];
  trials: Trial[];
  users: { id: string; name: string; roles: string[]; self: boolean }[];
  changes: string[];
  priorities: Issue[];
  blockers: Issue[];
  next_due?: string;
  handoffs: (Source & {
    recipient: string;
    role: string;
    changes: string[];
    can_ack: boolean;
    confirmed: boolean;
  })[];
  fingerprint: string;
};
export const terms: Record<string, [string, string]> = {
  ...labels,
  people: ["参与人与关系", "People & links"],
  scope: ["登记决策事项", "Define a decision"],
  authority: ["核实决策授权", "Check authority"],
  quorum: ["核对书面规则及出席", "Verify panel & quorum"],
  path: ["核实引荐路径", "Check introduction"],
  conflict: ["复核冲突意见", "Review disagreement"],
  action: ["核对关键行动", "Check actions"],
  retest: ["核对生产指标", "Verify production metrics"],
  limit: ["路径超限，待核", "Path limit reached"],
  veto: ["否决意见", "Veto"],
  panel: ["登记书面表决规则", "Record voting rule"],
  person: ["添加参与人", "Add participant"],
  relation: ["登记关系", "Add relationship"],
  matter: ["添加事项", "Add decision"],
  grant: ["登记授权", "Record authority"],
  delegate: ["限时代办", "Delegate"],
  observe: ["记录意见", "Add observation"],
  resolve: ["裁决分歧", "Resolve disagreement"],
  task: ["安排并行行动", "Plan action"],
  reconnect: ["重核对接授权", "Renew task authority"],
  minutes: ["拆分会议回执", "Capture minutes"],
  retract: ["撤回单项解释", "Withdraw interpretation"],
  move: ["批量改期", "Reschedule tasks"],
  trial: ["核对试验与目标", "Compare pilot and target"],
  transfer: ["发起内部交接", "Assign handoff"],
  ack: ["确认已接手", "Acknowledge handoff"],
  yes: ["同意", "Yes"],
  no: ["拒绝", "No"],
  pending: ["待定", "Pending"],
  decide: ["最终决定", "Decide"],
  speak: ["发言", "Speak"],
  recommend: ["建议", "Recommend"],
  parent: ["上级单位", "Parent"],
  introduces: ["引荐", "Introduces"],
  procures_for: ["代采", "Procures for"],
  sales: ["销售", "Sales"],
  sa: ["售前", "Presales"],
  manager: ["负责人", "Manager"],
  all: ["全部完成", "All complete"],
  any: ["任一满足", "Any complete"],
  hardware: ["硬件版本", "Hardware"],
  concurrency: ["并发数", "Concurrency"],
  batch: ["数据批次", "Data batch"],
  duration_seconds: ["时长（秒）", "Duration (s)"],
  error_method: ["误差口径", "Error method"],
  label: ["指标", "Metric"],
  unit: ["单位", "Unit"],
  threshold: ["目标阈值", "Threshold"],
  tolerance: ["误差上限", "Tolerance"],
  error: ["实测误差", "Measured error"],
  value: ["测量值", "Reading"],
  min: ["至少", "At least"],
  max: ["至多", "At most"],
  review: ["复核原试验", "Recheck pilot"],
};

export const environment = [
  "hardware",
  "concurrency",
  "batch",
  "duration_seconds",
  "error_method",
];
export const metrics = [
  "label",
  "unit",
  "value",
  "threshold",
  "error",
  "tolerance",
];
export const numerical = new Set([
  "concurrency",
  "duration_seconds",
  "value",
  "threshold",
  "error",
  "tolerance",
]);
export function buildChange(kind: string, form: FormData, data: DecisionView) {
  const text = (k: string) => String(form.get(k) ?? "").trim();
  const all = (k: string) => form.getAll(k).map(String);
  const date = (k: string) => {
    const options = localTimeChoices(text(k));
    const instant = options.length === 1 ? options[0] : text("instant-" + k);
    if (!options.includes(instant))
      throw new RangeError("Ambiguous or invalid local time");
    return instant;
  };
  const item = (fields: string[], prefix: string) =>
    Object.fromEntries(
      fields.map((k) => [
        k,
        numerical.has(k) ? Number(text(prefix + k)) : text(prefix + k),
      ]),
    );
  const matter = text("matter"),
    person = text("person"),
    transferable = form.has("transferable");
  switch (kind) {
    case "person":
      return {
        kind,
        alias: text("alias"),
        org: text("org"),
        direct: form.has("direct"),
        seats: all("seats"),
      };
    case "relation":
      return {
        kind,
        relation: text("relation"),
        origin: text("origin"),
        target: text("target"),
        until: date("until"),
      };
    case "matter":
      return { kind, org: text("org"), lot: text("lot"), topic: text("topic") };
    case "grant":
      return {
        kind,
        matter,
        person,
        right: text("right"),
        transferable,
        until: date("until"),
      };
    case "delegate":
      return {
        kind,
        authority: text("authority"),
        person,
        starts: date("starts"),
        until: date("until"),
        transferable,
      };
    case "panel":
      return {
        kind,
        matter,
        members: all("members"),
        required: all("required"),
        minimum: Number(text("minimum")),
        clause: text("clause"),
      };
    case "observe":
      return { kind, matter, person, opinion: text("opinion") };
    case "resolve": {
      const selected = text("selected");
      const group = data.opinions.find((o) =>
        o.observations.some((r) => r.id === selected),
      );
      return { kind, matter: group?.matter, person: group?.person, selected };
    }
    case "reconnect": {
      const [assignee, role] = text("owner").split("/");
      return {
        kind,
        item: text("item"),
        authority: text("authority"),
        assignee,
        role,
      };
    }
    case "task": {
      const [assignee, role] = text("owner").split("/");
      return {
        kind,
        authority: text("authority"),
        customer_task: text("customer_task"),
        due: date("due"),
        depends: all("depends"),
        gate: text("gate"),
        assignee,
        role,
      };
    }
    case "move":
      return {
        kind,
        items: all("items").map((id) => ({ item: id, due: date("due" + id) })),
      };
    case "minutes":
      return {
        kind,
        items: data.tasks
          .filter((t) => all("items").includes(t.id))
          .map((t) => ({
            item: t.id,
            person: t.person,
            matter: t.matter,
            opinion: text("opinion" + t.id),
            quote: text("quote" + t.id),
            ...(text("offset" + t.id)
              ? { offset: Number(text("offset" + t.id)) }
              : {}),
          })),
      };
    case "retract":
      return { kind, receipt: text("receipt") };
    case "trial":
      return {
        kind,
        matter,
        target: text("target"),
        tested: item(environment, "tested"),
        required: item(environment, "required"),
        metrics: all("metric").map((i) => ({
          ...item(metrics, i),
          direction: text(i + "direction"),
        })),
        follows: text("follows") || null,
      };
    case "transfer": {
      const [recipient, role] = text("owner").split("/");
      return { kind, recipient, role };
    }
    case "ack":
      return { kind, transfer: text("transfer"), snapshot: data.fingerprint };
    default:
      throw new Error("Unknown decision action");
  }
}

export function preview(tasks: Task[], selected: Record<string, string>) {
  const result = new Map<
    string,
    { conflict: boolean; latest?: string; affected: boolean }
  >();
  const due = (t: Task) => selected[t.id] || t.due;
  for (const t of tasks) {
    const children = tasks.filter((c) => c.depends.includes(t.id));
    const latest = children
      .map(due)
      .sort((a, b) => Date.parse(a) - Date.parse(b))[0];
    result.set(t.id, {
      latest,
      conflict: Boolean(latest && Date.parse(due(t)) >= Date.parse(latest)),
      affected:
        t.id in selected || t.depends.some((p) => result.get(p)?.affected),
    });
  }
  return result;
}

/** Mirror only the eligibility filters. The server rechecks access and the project revision. */
export function eligibleMandates(view: DecisionView, task: Task) {
  const previous = view.grants.find((g) => g.id === task.authority);
  if (!task.can_reconnect || task.legacy || !previous) return [];
  return view.grants.filter(
    (g) =>
      g.active &&
      g.matter === task.matter &&
      g.right === previous.right &&
      Date.parse(g.until) > Date.parse(task.due),
  );
}

// Resolve the local wall clock against both sides of the date. A DST gap has
// no matching instant and a fall-back hour can have two, even on 30-min shifts.
export function localTimeChoices(
  value: string,
  timeZone = Intl.DateTimeFormat().resolvedOptions().timeZone,
) {
  const expected = Date.parse(value + "Z");
  if (
    !Number.isFinite(expected) ||
    !/^\d{4}-\d\d-\d\dT\d\d:\d\d$/.test(value) ||
    new Date(expected).toISOString().slice(0, 16) !== value
  )
    return [];
  const format = new Intl.DateTimeFormat("en-GB", {
    timeZone,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  });
  function wallClock(utc: number) {
    const d = Object.fromEntries(
      format.formatToParts(utc).map((part) => [part.type, part.value]),
    );
    return Date.UTC(+d.year, +d.month - 1, +d.day, +d.hour, +d.minute);
  }
  const candidates = new Set(
    [-86_400_000, 0, 86_400_000].map((delta) => {
      const test = expected + delta;
      return expected + (test - wallClock(test));
    }),
  );
  return Array.from(candidates)
    .filter((t) => wallClock(t) === expected)
    .map((t) => new Date(t).toISOString())
    .sort();
}

export function excerpts(source: string, text: string) {
  const quote = text.trim();
  if (quote.length < 2) return [];
  const positions: { offset: number; context: string }[] = [];
  const points = Array.from(source),
    size = Array.from(quote).length;
  let offset = 0,
    previous = 0;
  for (
    let at = source.indexOf(quote);
    at >= 0;
    at = source.indexOf(quote, at + 1)
  ) {
    offset += Array.from(source.slice(previous, at)).length;
    previous = at;
    positions.push({
      offset,
      context: points
        .slice(Math.max(0, offset - 12), offset + size + 12)
        .join(""),
    });
  }
  return positions;
}
