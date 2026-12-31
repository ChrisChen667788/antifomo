// Internal change verification. Only server-provided commands are actionable.
const heading = {
  draft: "拟定条件",
  plan_review: "等待方案复核",
  work: "逐项核验",
  closing: "等待收口复核",
  accepted: "全单已验收",
};
const status = {
  planned: "待交付",
  testing: "待实测",
  qualified: "已达标",
  defect: "待整改",
  submitted: "待复核",
  accepted: "已验收",
};
const names = {
  owner: "交付负责人",
  metric: "验收指标",
  unit: "计量单位",
  direction: "达标方向",
  target: "达标值",
  value: "验前基准值",
  proof: "凭据编号",
  population: "总体数量",
  quantity: "抽样数量",
  allowed: "允许不合格数",
  version: "交付版本",
  location: "原件定位",
  cause: "原因",
  remedy: "整改措施",
  role: "客户确认岗位",
  excerpt: "客户确认摘录",
  approve: "复核结论",
  repair: "争议裁定",
  reason: "原因说明",
  note: "处理说明",
  lines: "编号与实测值",
  labor: "累计人工成本",
  external: "累计外部成本",
  allocation: "费用承担方式",
  extra: "预计新增支出",
};
const hints = {
  import_estimate:
    "交付负责人负责提交材料。你将独立复核验收条件和每一条交付结果。",
  criterion: "采用非负整数。小数可换算成更小的计量单位。修改后需重新登记基准。",
  baseline: "与验收条件使用同一单位，在提交前核实原件位置。",
  sample:
    "按原清单从 1 编号。方案通过后确定样本，最多抽 100 件。抽样数等于总体即为全检。",
  deliver: "填写本次交付版本和可复核的位置，凭据编号不得重复。",
  measure:
    "保留原编号。每行一个编号和一个非负整数值，使用逗号或制表符分隔。任一条错误均不导入。",
  report: "记录现场发现的阻断问题。之前的实耗与客户确认需在修复后重新核实。",
  dispute: "仅暂停这一项。管理员核对原件后可维持原结果或要求整改。",
  resolve: "维持原结果不会解除原有缺陷。要求整改将重新核实实耗及客户确认。",
  fix: "须交付新版本。恢复后必须复测所有原样本，包含上次合格的样本。",
  costs: "填写含返修在内的累计总额。两项合计必须大于 0。本次将替换旧金额。",
  customer:
    "仅登记已取得的回执，请先脱敏。此操作不会向客户发送文件或代为签署。",
  amend: "撤换后可调整成本，并需要新的客户确认凭据。",
  reopen: "其他条目不受影响。本项保留成本，但必须补充新的确认依据并重新送审。",
  scenario: "只读计算。新增支出将加在当前已登记成本之上，不写入台账。",
  close: "复核前请逐一核对当前条目和实耗。提交后只有管理员退回才能调整。",
  withdraw:
    "全单及依赖的交接将失效。重新承接时需重新留证。此操作不撤销已发生的外部行为。",
};
const eventLabel = {
  criterion: "验收指标",
  baseline: "基准",
  sample: "抽样方案",
  deliver: "交付",
  measure: "实测",
  report: "现场缺陷",
  dispute: "争议",
  resolve: "裁定",
  fix: "整改",
  costs: "累计成本",
  customer: "客户确认",
  amend: "撤换确认",
  submit: "送验",
  review: "逐项复核",
  reopen: "重开",
  submit_plan: "提交方案",
  review_plan: "复核方案",
  close: "提交收口",
  explain: "说明差异",
  decide: "收口复核",
};
const money = (value, currency) =>
  new Intl.NumberFormat("zh-CN", {
    style: "currency",
    currency,
    currencyDisplay: "code",
    minimumFractionDigits: 2,
  }).format(value / 100);
const when = (value) =>
  value
    .replace("T", " ")
    .replace(/\.\d+(?=[Z+-])/, "")
    .replace("Z", " UTC");
const person = (ctx, uid) => ctx.names?.[uid] || "项目成员";

function add(root, tag, value, cls) {
  const x = document.createElement(tag);
  if (value !== undefined) x.textContent = value;
  if (cls) x.className = cls;
  if (root) root.append(x);
  return x;
}
function section(ui, title) {
  const x = add(null, "section", undefined, "signoff");
  ui.mount(x);
  add(x, "h2", title);
  return x;
}
function fold(root, label, open = false) {
  const x = add(root, "details");
  x.open = open;
  add(x, "summary", label);
  return x;
}
function action(root, label, fn, cls) {
  const b = add(root, "button", label, cls);
  b.type = "button";
  b.onclick = fn;
  return b;
}
function stats(root, rows) {
  const d = add(root, "dl", undefined, "so-stats");
  for (const [title, value, warn] of rows) {
    const cell = add(d, "div");
    add(cell, "dt", title);
    add(cell, "dd", value, warn ? "so-warn" : "");
  }
}
function select(root, choices, current) {
  const x = add(root, "select");
  for (const [value, label] of choices) x.add(new Option(label, value));
  x.value = current;
  return x;
}
const lengths = {
  metric: 96,
  unit: 24,
  version: 100,
  role: 80,
  proof: 160,
  location: 160,
  lines: 5000,
};
function edit(form, key, cmd, ctx, s) {
  const val = cmd[key],
    cash = ["labor", "external", "extra"].includes(key);
  const caption = names[key] + (cash ? "（" + s.quote.currency + "）" : "");
  const label = add(form, "label", caption);
  let x;
  if (key === "owner") {
    x = select(
      label,
      ctx.editors
        .filter((u) => !ctx.admins.includes(u))
        .map((u) => [u, person(ctx, u)]),
      val,
    );
  } else if (key === "direction") {
    x = select(
      label,
      [
        ["至多", "至多 ≤"],
        ["至少", "至少 ≥"],
      ],
      val,
    );
  } else if (typeof val === "boolean") {
    x = select(
      label,
      [
        ["", "请选择"],
        ["true", key === "approve" ? "通过" : "转整改"],
        ["false", key === "approve" ? "退回" : "维持原结果"],
      ],
      "",
    );
  } else if (cash) {
    x = add(label, "input");
    x.inputMode = "decimal";
    x.pattern = "[0-9]{1,11}([.][0-9]{1,2})?";
    x.placeholder = "如 125.50";
    x.value = (val / 100).toFixed(2);
  } else if (typeof val === "number") {
    x = add(label, "input");
    x.type = "number";
    x.inputMode = "numeric";
    x.min = ["population", "quantity"].includes(key) ? "1" : "0";
    x.max = String(
      { population: 100000000, quantity: 100, allowed: 99 }[key] ?? 1e12,
    );
    x.step = "1";
    x.value = String(val);
  } else {
    const long = (lengths[key] || 300) > 160;
    x = add(label, long ? "textarea" : "input");
    if (long) {
      label.className = "so-wide";
      x.rows =
        key === "lines" ? Math.min(10, Math.max(3, val.split("\n").length)) : 2;
    }
    x.value = val;
    x.maxLength = lengths[key] || 300;
    if (key === "proof") x.placeholder = "未使用过的脱敏编号";
  }
  x.name = key;
  x.required = true;
  x.autocomplete = "off";
  return () => {
    if (cash) {
      const [integer, cents = ""] = x.value.split(".");
      return Number(integer) * 100 + Number(cents.padEnd(2, "0"));
    }
    if (typeof val === "boolean") return x.value === "true";
    if (typeof val === "number") return x.valueAsNumber;
    return x.value.trim();
  };
}

function validate(c, r) {
  if (
    c.action === "sample" &&
    (c.quantity > c.population || c.allowed >= c.quantity)
  )
    return "抽样量不能超过总体，允许不合格数需小于抽样量。";
  if (
    c.action === "costs" &&
    (c.labor + c.external <= 0 || c.labor + c.external > 1e12)
  )
    return "本项实耗须大于 0，且不能超过所选币种的 100 亿。";
  if (c.action === "scenario" && c.extra > 1e12)
    return "新增支出超过可计算上限。";
  if (c.action === "measure") {
    const expected = new Set(r.sample.indices);
    for (const [i, line] of c.lines.split("\n").entries()) {
      const match = /^([1-9][0-9]{0,8}) *[,，\t] *([0-9]{1,13})$/.exec(
        line.trim(),
      );
      if (!match || Number(match[2]) > 1e12)
        return "第 " + (i + 1) + " 行需要编号和整数实测值。";
      if (!expected.delete(Number(match[1])))
        return "第 " + (i + 1) + " 行编号重复或不在本次清单。";
    }
    if (expected.size) return "缺少编号 " + [...expected].join("、") + "。";
  }
  return "";
}
function control(root, entry, ctx, s, ui, r) {
  const { label, cmd } = entry;
  const keys = Object.keys(cmd).filter((key) => Object.hasOwn(names, key));
  const send = (value) => {
    const choice =
      value.approve === undefined ? "" : value.approve ? " · 通过" : " · 退回";
    ui.send((r ? r.id + " · " : "") + label + choice, value);
  };
  if (!keys.length) {
    action(
      root,
      label,
      () => send(cmd),
      ["submit", "submit_plan", "receipt"].includes(cmd.action)
        ? "primary"
        : "",
    );
    return;
  }
  const panel = fold(root, label);
  const warn = ["withdraw", "report", "amend", "reopen", "dispute"].includes(
    cmd.action,
  );
  if (warn) panel.className = "so-risk";
  const form = add(panel, "form", undefined, "so-form");
  if (hints[cmd.action]) add(form, "small", hints[cmd.action], "so-wide");
  const fields = keys.map((k) => [k, edit(form, k, cmd, ctx, s)]);
  const msg = add(form, "small", "", "so-wide so-warn");
  msg.setAttribute("role", "alert");
  add(form, "button", label, warn ? "so-warn" : "primary").type = "submit";
  form.onsubmit = (event) => {
    event.preventDefault();
    const c = { ...cmd };
    for (const [key, read] of fields) c[key] = read();
    msg.textContent = keys.some((k) => c[k] === "")
      ? "请补全空白字段。"
      : validate(c, r);
    if (!msg.textContent) send(c);
  };
}
function history(root, rows, ctx, currency) {
  if (!rows.length) return;
  const panel = fold(root, "留据与处理记录 · " + rows.length);
  for (const e of [...rows].reverse()) {
    const d = add(panel, "div", undefined, "so-log");
    const outcome =
      e.approve === undefined ? "" : e.approve ? " · 通过" : " · 退回";
    add(d, "b", eventLabel[e.action] + outcome + " · " + person(ctx, e.by));
    add(d, "small", when(e.at) + (e.proof ? " · " + e.proof : ""));
    const fields = [
      e.note,
      e.reason,
      e.cause,
      e.allocation,
      e.remedy,
      e.location,
      e.role,
      e.excerpt,
    ];
    if (e.repair !== undefined) fields.push(e.repair ? "转整改" : "维持原结果");
    if (e.action === "costs")
      fields.push(
        "人工 " + money(e.labor, currency),
        "外部 " + money(e.external, currency),
      );
    if (e.action === "criterion")
      fields.push(e.metric + e.direction + e.target + e.unit);
    if (e.action === "baseline") fields.push("原值 " + e.value);
    if (e.action === "sample")
      fields.push(
        "从 " +
          e.population +
          " 抽 " +
          e.quantity +
          "，容许 " +
          e.allowed +
          " 件不合格",
      );
    if (fields.some(Boolean)) add(d, "p", fields.filter(Boolean).join(" · "));
  }
}
function work(root, r) {
  const roll = add(root, "div", undefined, "so-strip");
  if (r.criterion) {
    const c = r.criterion;
    add(
      roll,
      "b",
      c.metric +
        " " +
        (c.direction === "至多" ? "≤ " : "≥ ") +
        c.target +
        " " +
        c.unit,
    );
    if (r.baseline)
      add(
        roll,
        "small",
        "验前 " + r.baseline.value + " " + c.unit + " · " + r.baseline.proof,
      );
  } else add(roll, "small", "请先确定指标与计量单位，再登记基准。");
  if (r.sample) {
    const p = r.sample;
    add(
      roll,
      "small",
      p.quantity === p.population
        ? "全检 " + p.quantity + " 件，容许 " + p.allowed + " 件不合格"
        : "总体 " +
            p.population +
            " 件，抽 " +
            p.quantity +
            " 件，容许 " +
            p.allowed +
            " 件不合格",
    );
  }
  if (!r.runs.length) return;
  for (const [i, x] of [...r.runs].reverse().entries()) {
    const row = i === 0 ? root : fold(root, "上一轮 · " + x.version);
    add(row, "p", "交付 " + x.version + " · " + x.location + " · " + x.proof);
    if (x.cause) add(row, "p", "修复 " + x.cause + " · " + x.remedy);
    const t = x.test;
    if (!t) {
      add(row, "p", "待测编号 " + r.sample.indices.join("、"));
      continue;
    }
    const count = t.misses.length;
    add(
      row,
      "b",
      (t.passed ? "实测达标" : "实测未达标") +
        " · " +
        count +
        " / " +
        t.values.length +
        " 件未达标",
      !t.passed ? "so-warn" : "",
    );
    add(
      row,
      "small",
      "平均 " +
        t.mean +
        " · 最差 " +
        t.worst +
        " · " +
        (t.improvement >= 0 ? "改善 " : "退步 ") +
        Math.abs(t.improvement) +
        " " +
        r.criterion.unit,
    );
    if (count) add(row, "small", "异常编号 " + t.misses.join("、"), "so-warn");
    if (t.resolved.length) add(row, "small", "已修复 " + t.resolved.join("、"));
    if (t.regressed.length)
      add(row, "small", "新增退步 " + t.regressed.join("、"), "so-warn");
    const list = fold(row, "样本明细 · " + t.proof);
    const log = add(list, "dl", undefined, "so-samples");
    for (const [j, n] of r.sample.indices.entries()) {
      const pair = add(log, "div");
      add(pair, "dt", "#" + n);
      const miss = t.misses.includes(n);
      add(
        pair,
        "dd",
        t.values[j] + (miss ? " · 未达标" : ""),
        miss ? "so-warn" : "",
      );
    }
  }
}
function moneyPanel(root, s) {
  const m = s.margin,
    cash = (v) => money(v, s.quote.currency);
  stats(root, [
    ["签认报价", cash(s.quote.total)],
    ["预计成本", cash(s.quote.cost)],
    ["已报实耗", cash(m.actual), m.overrun > 0],
    [
      "测算毛利",
      m.missing ? "待补 " + m.missing + " 项" : cash(m.profit),
      m.loss > 0,
    ],
  ]);
  const note = m.missing
    ? "尚缺 " + m.missing + " 项实耗，不能确定最终差异。"
    : (m.rate === null ? "零报价不计算毛利率。" : "毛利率 " + m.rate + "%。") +
      (m.delta > 0
        ? ""
        : m.delta === 0
          ? "实耗与预算一致。"
          : "低于预算 " + cash(-m.delta) + "。");
  add(root, "small", note);
  if (m.requires_reason) {
    add(
      root,
      "p",
      [
        m.overrun ? "超支 " + cash(m.overrun) : "",
        m.loss ? "亏损 " + cash(m.loss) : "",
        "全单收口前须说明原因和承担方式",
      ]
        .filter(Boolean)
        .join(" · "),
      "so-warn",
    );
  }
  if (s.explanation)
    add(
      root,
      "p",
      [
        s.explanation.cause,
        s.explanation.allocation,
        s.explanation.remedy,
      ].join(" · "),
    );
}
function output(root, ui, result, currency) {
  const cash = (v) => money(v, currency);
  if (result?.receipt) {
    add(
      root,
      "p",
      "内部摘要含商业成本，仅面向获准人员。导出后不会自动失效，引用前请再次核对工作台。",
    );
    ui.download("下载内部签收摘要", "signoff-internal.json", result.receipt);
  }
  if (result?.progress) {
    const x = result.progress;
    add(
      root,
      "p",
      "已验 " +
        (x.accepted.join("、") || "暂无") +
        " · 待验 " +
        (x.pending.join("、") || "无") +
        " · 已验实耗 " +
        cash(x.accepted_cost),
    );
    ui.download("下载分项清单", "signoff-progress.json", x);
  }
  if (result?.scenario) {
    const m = result.scenario;
    add(
      root,
      "p",
      "新增 " +
        cash(result.extra) +
        " 后，累计支出 " +
        cash(m.actual) +
        "，超支 " +
        cash(m.overrun) +
        "，亏损 " +
        cash(m.loss) +
        "。" +
        (m.missing ? "仍有未报成本，以上仅作试算。" : "本次测算未入账。"),
      "so-strip",
    );
  }
}

export function render({ ctx, state: s, examples, result }, ui) {
  const forms = (root, keys) => {
    for (const e of examples)
      if (keys.includes(e.cmd.action)) control(root, e, ctx, s, ui);
  };
  if (!s.phase) {
    const intro = section(ui, "承接变更验收");
    if (s.archived)
      add(intro, "small", "已撤销 " + s.archived + " 轮。旧凭据不能重复使用。");
    if (s.quote) {
      add(intro, "b", s.quote.title);
      add(
        intro,
        "p",
        s.quote.items.length +
          " 项 · " +
          money(s.quote.total, s.quote.currency) +
          " · 有效至 " +
          when(s.quote.expires),
      );
      for (const item of s.quote.items)
        add(intro, "small", item.id + " · " + item.title);
      if (!examples.length)
        add(intro, "p", "请检查是否处于只读维护，或添加另一位项目编辑。");
      forms(intro, ["import_estimate"]);
    } else {
      add(
        intro,
        "p",
        ctx.admins.includes(ctx.actor)
          ? "请先登记报价已签认的依据，并确保报价仍在有效期内。"
          : "请管理员从已签报价创建验收单，并指定交付负责人。",
      );
      action(intro, "查看变更报价", () => ui.open("estimate"));
    }
    return;
  }
  if (["future", "stale"].includes(s.phase)) {
    const intro = section(ui, "验收依据已失效");
    add(
      intro,
      "p",
      s.phase === "future"
        ? "记录时间晚于服务器时间。请先核查时间设置。"
        : "请检查报价有效期、项目内容和成员权限。需要更换依据时请撤销后重新承接。",
    );
    forms(intro, ["withdraw"]);
    return;
  }
  const lead = section(ui, s.phase === "accepted" ? "全单已验收" : "逐项验收");
  if (s.restricted) {
    add(
      lead,
      "p",
      s.title +
        " · " +
        heading[s.phase] +
        "。验收明细仅对指定负责人和复核人开放。",
    );
    return;
  }
  add(lead, "b", s.quote.title + " · " + heading[s.phase]);
  add(
    lead,
    "p",
    "交付 " +
      person(ctx, s.owner) +
      " · 复核 " +
      person(ctx, s.reviewer) +
      " · 有效至 " +
      when(s.quote.expires),
  );
  const p = add(lead, "progress");
  p.max = s.rows.length;
  p.value = s.progress.accepted.length;
  p.setAttribute("aria-label", "逐项验收进度");
  add(
    lead,
    "small",
    "已验 " +
      p.value +
      " / " +
      p.max +
      " 项。这里只记录内部决定，不代客户签署或发起结算。",
  );
  if (["work", "closing", "accepted"].includes(s.phase)) moneyPanel(lead, s);
  const recent = s.reviews.at(-1);
  if (recent?.note)
    add(lead, "p", eventLabel[recent.action] + " · " + recent.note);
  forms(lead, ["progress", "scenario", "receipt"]);
  output(lead, ui, result, s.quote.currency);
  const board = section(ui, "核验清单");
  const firstOpen = s.rows.find(
    (r) =>
      r.hold ||
      (s.phase === "draft" ? !r.baseline || !r.sample : r.state !== "accepted"),
  );
  const jump = add(board, "label", "定位条目");
  const pick = select(
    jump,
    [["", "选择条目"], ...s.rows.map((r) => [r.id, r.id + " · " + r.title])],
    "",
  );
  const register = new Map();
  for (const r of s.rows) {
    const label = r.hold
      ? "争议待裁定"
      : r.state === "planned" && ["draft", "plan_review"].includes(s.phase)
        ? r.baseline && r.sample
          ? "方案已填"
          : "待补条件"
        : status[r.state];
    const panel = fold(
      board,
      r.id + " · " + r.title + "　" + label,
      r === firstOpen,
    );
    register.set(r.id, panel);
    panel.className =
      "so-row" + (r.hold || r.state === "defect" ? " so-risk" : "");
    work(panel, r);
    if (r.cost)
      add(
        panel,
        "p",
        "人工 " +
          money(r.cost.labor, s.quote.currency) +
          " · 外部 " +
          money(r.cost.external, s.quote.currency) +
          " · " +
          r.cost.proof,
      );
    if (r.customer)
      add(
        panel,
        "p",
        r.customer.role +
          " · " +
          r.customer.location +
          " · " +
          r.customer.proof +
          "\n" +
          r.customer.excerpt,
      );
    const last = r.events.at(-1);
    if (last?.reason || last?.note)
      add(
        panel,
        "p",
        eventLabel[last.action] + " · " + (last.reason || last.note),
      );
    const todo = examples.filter((e) => e.cmd.item === r.id);
    if (!todo.length && r.state !== "accepted")
      add(panel, "p", "当前账号没有本项待办。请核对状态与负责人。");
    for (const x of todo) control(panel, x, ctx, s, ui, r);
    history(panel, r.events, ctx, s.quote.currency);
  }
  pick.onchange = () => {
    const selected = register.get(pick.value);
    if (selected) {
      selected.open = true;
      const trigger = selected.querySelector("summary");
      trigger.focus();
      trigger.scrollIntoView({ block: "start" });
    }
  };
  const end = section(ui, "复核与收口");
  if (s.phase === "draft")
    add(
      end,
      "p",
      "每项都要有验收条件、验前基准和抽样方案。核准后锁定验收标准。",
    );
  if (s.phase === "work" && s.progress.pending.length)
    add(
      end,
      "p",
      "尚有 " +
        s.progress.pending.length +
        " 项待确认。仅全部通过后才能提交收口。",
    );
  if (["plan_review", "closing"].includes(s.phase))
    add(end, "p", "等待 " + person(ctx, s.reviewer) + " 核对本轮材料。");
  forms(end, ["submit_plan", "review_plan", "explain", "close", "decide"]);
  history(end, s.reviews, ctx, s.quote.currency);
  forms(end, ["withdraw"]);
}
