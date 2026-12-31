// Controls are derived from the current server projection. No copied sources,
// answers, tokens or identities are cached on the device.
const phases = {
  work: "逐条核实",
  review: "待复核复盘",
  ready: "待本人接收",
  accepted: "交接已接收",
};
const states = {
  new: "待核对原文",
  read: "待填写判断",
  prepared: "待送审",
  submitted: "待复核",
  gap: "待补依据",
  answered: "待核实答复",
  verified: "已核实",
  conflict: "口径冲突",
};
const labels = {
  role: "接收岗位",
  recipient: "接收人",
  expires: "本轮有效期至（含时区）",
  locator: "可复核的原件位置",
  passage: "用于对照的脱敏段落",
  quote: "逐字摘录",
  impact: "对本岗位有什么影响",
  limit: "目前不能承诺什么",
  next_step: "具体要做什么",
  kind: "缺口类型",
  question: "需要同事确认的问题",
  due: "跟进截止时间（含时区）",
  answer: "依据和处理方式",
  note: "说明",
  verdict: "复核结论",
  first: "第一项依据",
  second: "第二项依据",
  excerpt: "引用已核实的首项摘录",
  reply: "你将怎样回复和安排下一步",
  boundary: "答复不能超出哪些条件",
  commit: "接手后的首个动作",
  outcome: "执行状态",
  reason: "撤销原因",
  item: "需重查的条目",
};
const help = {
  start:
    "将有效证据交给另一位项目编辑，由你独立复核。若原证据提前失效，交接将同时停止引用。",
  cite: "只粘贴必要的脱敏文字。对照段会提交给服务端核对，记录中只保留定位、摘录与原段指纹。请自行核查原件真实性。",
  interpret: "请分别写出判断、边界和行动。仅复制原文不能替代岗位判断。",
  gap: "提交后暂停本条，先前的摘录和判断需要重新核对。不会发送外部通知。",
  reply: "说明如何取得依据及适用限制。请勿填写真实密码或私密链接。",
  check: "确认手里已有可核对的原件，下一步仍需逐字核实。",
  ask_again: "指出答复未解决的具体问题，设置一个新的跟进时限。",
  verify:
    "重查原文将清除旧定位与判断。只重写判断会保留原文引用。请说明需要改哪里。",
  conflict: "仅可比较两条已核实的依据。先厘清口径，再重新提交这两条判断。",
  reconcile: "请写清适用版本与例外。接收人将按此结论重写两条判断。",
  rehearse:
    "先说明能确认的事实，再说明该如何回应当前请求。需要引用下方首项的完整摘录。",
  coach: "只重写复盘会保留已核实条目。若依据本身有误，请改用指定条目重查。",
  retry: "只退回所选条目。重新查证后，还需再次提交情境复盘。",
  receive: "请本人确认接手后的第一件事。跟进截止时刻必须早于本轮到期时刻。",
  followup: "仅登记已执行的结果。若发现原依据不适用，请改用发现问题并重查。",
  correction:
    "原交接摘要立即停止引用。其余已通过条目不变，重新核实后需再做复盘并接收。",
  withdraw:
    "本轮引用和接收记录将失效。重新发起需要重新逐条核实。已下载文件无法远程撤回。",
};
const roleTip = {
  销售: "先核对价格、范围与对外承诺。",
  售前: "先核对需求边界与可复验条件。",
  交付: "先明确已验条目、剩余范围和成本。",
  服务: "先查清问题版本与关单条件。",
};
const rowActions = new Set([
  "cite",
  "interpret",
  "gap",
  "reply",
  "check",
  "ask_again",
  "submit",
  "verify",
]);
const person = (ctx, id) => ctx.names?.[id] || "项目成员";
const when = (raw) =>
  raw
    .replace("T", " ")
    .replace(/\.\d+(?=[Z+-])/, "")
    .replace("Z", " UTC");
function add(root, tag, value, cls) {
  const el = document.createElement(tag);
  if (value !== undefined) el.textContent = value;
  if (cls) el.className = cls;
  if (root) root.append(el);
  return el;
}
function section(ui, title) {
  const root = add(null, "section", undefined, "briefing");
  ui.mount(root);
  add(root, "h2", title);
  return root;
}
function fold(root, title, open = false) {
  const el = add(root, "details");
  el.open = open;
  add(el, "summary", title);
  return el;
}
function click(root, caption, fn, cls) {
  const button = add(root, "button", caption, cls);
  button.type = "button";
  button.onclick = fn;
  return button;
}
function menu(root, choices, current) {
  const el = add(root, "select");
  for (const opt of choices) {
    const [value, label] = Array.isArray(opt) ? opt : [opt, opt];
    el.add(new Option(label, value));
  }
  el.value = current;
  return el;
}
function picklist(key, c, ctx, s) {
  if (key === "recipient") return s.eligible.map((u) => [u, person(ctx, u)]);
  if (key === "role") return Object.keys(roleTip);
  if (key === "kind") return ["缺材料", "口径不清", "权限不足"];
  if (key === "verdict")
    return c.action === "verify"
      ? ["通过", "重查原文", "重写判断"]
      : ["通过", "重写复盘"];
  if (key === "outcome") return ["已完成", "已转交"];
  if (["item", "first", "second"].includes(key)) {
    return s.rows
      .filter((r) => r.status === "verified")
      .map((r) => [r.id, r.title + " · " + r.id]);
  }
}
function field(form, key, c, ctx, s) {
  const title =
    key === "due" && c.action === "receive"
      ? "回访截止时间（含时区）"
      : labels[key];
  const label = add(form, "label", title);
  const choices = picklist(key, c, ctx, s);
  let el;
  if (choices) {
    const explicit = ["verdict", "outcome", "item"].includes(key);
    el = menu(
      label,
      explicit ? [["", "请选择"], ...choices] : choices,
      explicit ? "" : c[key],
    );
    if (key === "role") {
      const tip = add(label, "small", roleTip[el.value]);
      el.onchange = () => {
        tip.textContent = roleTip[el.value];
      };
    }
  } else {
    const long = !["locator", "due", "expires"].includes(key);
    el = add(label, long ? "textarea" : "input");
    if (long) {
      label.className = "bf-wide";
      el.rows = key === "passage" ? 4 : 2;
    }
    el.value = c[key];
    el.maxLength =
      {
        quote: 240,
        passage: 4000,
        reply: 600,
        locator: 220,
        excerpt: 240,
        due: 40,
        expires: 40,
      }[key] || 300;
    if (key === "due" || key === "expires") {
      el.spellcheck = false;
      const limit = s.expires || s.trace?.expires;
      if (limit)
        add(
          label,
          "small",
          (key === "due" ? "须早于 " : "最晚 ") + when(limit),
        );
    }
  }
  el.required = true;
  el.name = key;
  el.autocomplete = "off";
  return () => el.value.trim();
}
function check(cmd, s, ctx) {
  if (
    cmd.action === "cite" &&
    (cmd.quote.length < 2 || !cmd.passage.includes(cmd.quote))
  )
    return "请输入对照段中至少两个字符的连续原文。";
  if (cmd.action === "conflict" && cmd.first === cmd.second)
    return "请比较两条不同的依据。";
  if (cmd.action === "rehearse" && cmd.excerpt !== s.rows[0].citation.quote)
    return "摘录与当前首项不一致，请重新核对。";
  if (
    cmd.action === "interpret" &&
    new Set([cmd.impact, cmd.limit, cmd.next_step]).size < 3
  )
    return "请分别说明判断、边界和下一步。";
  const time = cmd.due || cmd.expires;
  if (time) {
    if (
      !/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?(?:Z|[+-]\d\d:\d\d)$/.test(
        time,
      ) ||
      !Number.isFinite(Date.parse(time))
    )
      return "请填写完整时区，例如 2031-01-01T09:00:00+08:00。";
    if (Date.parse(time) <= Date.parse(ctx.now))
      return "截止时间须晚于当前时刻。";
    if (cmd.due && Date.parse(time) >= Date.parse(s.expires))
      return "跟进应在本轮到期前完成。";
    if (
      cmd.expires &&
      s.trace?.expires &&
      Date.parse(time) > Date.parse(s.trace.expires)
    )
      return "本轮不能晚于原证据的最早到期时刻。";
  }
  return "";
}
function form(root, entry, ctx, s, ui) {
  const { label, cmd } = entry;
  const keys = Object.keys(cmd).filter(
    (k) =>
      Object.hasOwn(labels, k) && !(k === "item" && rowActions.has(cmd.action)),
  );
  const post = (c) => {
    const description =
      (c.item ? c.item + " · " : "") +
      label +
      (c.verdict ? " · " + c.verdict : "");
    ui.send(description, c);
  };
  if (!keys.length) {
    click(
      root,
      label,
      () => post(cmd),
      ["submit", "receipt"].includes(cmd.action) ? "primary" : "",
    );
    return;
  }
  const box = fold(root, label);
  const caution = [
    "withdraw",
    "gap",
    "retry",
    "correction",
    "conflict",
  ].includes(cmd.action);
  if (caution) box.className = "bf-danger";
  const f = add(box, "form", undefined, "bf-form");
  if (help[cmd.action]) add(f, "small", help[cmd.action], "bf-wide");
  const controls = keys.map((k) => [k, field(f, k, cmd, ctx, s)]);
  const error = add(f, "small", "", "bf-wide bf-error");
  error.setAttribute("role", "alert");
  add(f, "button", label, caution ? "bf-error" : "primary").type = "submit";
  f.onsubmit = (event) => {
    event.preventDefault();
    const c = { ...cmd };
    for (const [k, read] of controls) c[k] = read();
    error.textContent = keys.some((k) => !c[k])
      ? "请补齐空白项。"
      : check(c, s, ctx);
    if (!error.textContent) post(c);
  };
}
function summary(root, s, ctx) {
  add(root, "b", s.role + " · " + phases[s.phase]);
  add(
    root,
    "p",
    "接收 " +
      person(ctx, s.recipient) +
      "　复核 " +
      person(ctx, s.mentor) +
      "　有效至 " +
      when(s.expires),
  );
  const x = s.progress;
  const d = add(root, "dl", undefined, "bf-stats");
  for (const [label, val] of [
    ["已核实", x.verified + " / " + x.total],
    ["待复核", x.submitted],
    ["缺口或冲突", x.gaps + x.conflict],
    ["我的待办", x.mine],
  ]) {
    const cell = add(d, "div");
    add(cell, "dt", label);
    add(cell, "dd", val);
  }
  const p = add(root, "progress");
  p.max = x.total;
  p.value = x.verified;
  p.setAttribute("aria-label", "核实进度");
  if (x.late)
    add(root, "p", x.late + " 项跟进已到期，仍需责任人确认。", "bf-error");
  const next = x.tasks.find((t) => t.mine) || x.tasks[0];
  if (next) {
    const title = s.rows.find((r) => r.id === next.item)?.title;
    add(
      root,
      "p",
      (next.mine ? "下一步" : "等待" + next.responsibility) +
        " · " +
        next.kind +
        (title ? " · " + title : "") +
        " · " +
        when(next.due),
      "bf-info",
    );
  }
}
function taskList(root, s) {
  const panel = fold(root, "本轮待办 · " + s.progress.tasks.length);
  if (!s.progress.tasks.length) add(panel, "p", "本轮已登记执行结果。");
  for (const t of s.progress.tasks) {
    const row = add(panel, "div", undefined, "bf-log");
    const title = s.rows.find((r) => r.id === t.item)?.title;
    add(
      row,
      "b",
      (t.mine ? "我" : t.responsibility) +
        " · " +
        t.kind +
        (title ? " · " + title : ""),
    );
    add(
      row,
      "small",
      t.urgency +
        " · " +
        when(t.due) +
        (t.minutes > 0 && t.minutes <= 1440
          ? " · 还剩 " + t.minutes + " 分钟"
          : ""),
      t.minutes <= 0 ? "bf-error" : "",
    );
  }
}
function evidence(root, r, ui) {
  add(root, "b", r.question);
  add(root, "small", r.module_label + " · " + r.id);
  click(root, "查看" + r.module_label, () => ui.open(r.module));
  if (r.citation) {
    const cite = add(root, "blockquote", undefined, "bf-info");
    add(cite, "p", r.citation.quote);
    add(cite, "small", r.citation.locator);
  }
  if (r.analysis) {
    const d = add(root, "dl", undefined, "bf-list");
    for (const [label, val] of [
      ["判断", r.analysis.impact],
      ["边界", r.analysis.limit],
      ["行动", r.analysis.next_step],
    ]) {
      add(d, "dt", label);
      add(d, "dd", val);
    }
  }
  for (const g of r.gaps) {
    const area = g.decision
      ? fold(root, "历史缺口 · " + g.kind)
      : add(root, "div", undefined, "bf-log");
    add(area, "b", g.kind + " · " + g.question);
    add(area, "small", "截止 " + when(g.due));
    if (g.reply)
      add(
        area,
        "p",
        "复核答复 · " + g.reply.answer + "\n依据 " + g.reply.locator,
      );
    if (g.decision)
      add(
        area,
        "small",
        g.decision.enough ? "已核实答复 · " + g.decision.note : "已追问",
      );
  }
  if (r.resolution)
    add(
      root,
      "p",
      "口径结论 · " + r.resolution.answer + "\n依据 " + r.resolution.locator,
      "bf-info",
    );
  if (r.reviews.length) {
    const latest = r.reviews.at(-1);
    add(root, "p", "上次复核 · " + latest.verdict + " · " + latest.note);
  }
}
function board(ui, ctx, s, examples) {
  const root = section(ui, "按岗位核对依据");
  add(
    root,
    "p",
    roleTip[s.role] +
      " 请在粘贴原文前先查阅依据。切换页面不会保留尚未提交的内容。",
  );
  const mine = new Set(
    s.progress.tasks.filter((t) => t.mine && t.item).map((t) => t.item),
  );
  const active =
    s.rows.find((x) => mine.has(x.id)) ||
    s.rows.find((x) => x.status !== "verified");
  const target = menu(
    add(root, "label", "定位依据"),
    [
      ["", "选择条目"],
      ...s.rows.map((x) => [x.id, x.title + " · " + states[x.status]]),
    ],
    "",
  );
  const panels = new Map();
  const filter = click(root, "只看我的待办", () => {
    const enabled = filter.getAttribute("aria-pressed") !== "true";
    filter.setAttribute("aria-pressed", String(enabled));
    filter.textContent = enabled ? "显示全部依据" : "只看我的待办";
    for (const [id, panel] of panels) panel.hidden = enabled && !mine.has(id);
  });
  filter.setAttribute("aria-pressed", "false");
  filter.hidden = !mine.size || mine.size === s.rows.length;
  for (const [i, r] of s.rows.entries()) {
    const panel = fold(
      root,
      i + 1 + " · " + r.title + "　" + states[r.status],
      active === r,
    );
    panel.className =
      "bf-row" + (["conflict", "gap"].includes(r.status) ? " bf-danger" : "");
    panels.set(r.id, panel);
    evidence(panel, r, ui);
    const actions = examples.filter(
      (x) => x.cmd.item === r.id && rowActions.has(x.cmd.action),
    );
    for (const e of actions) form(panel, e, ctx, s, ui);
    if (!actions.length && r.status !== "verified")
      add(
        panel,
        "small",
        "当前账号没有本条可执行操作，请检查处理状态及责任人。",
      );
  }
  target.onchange = () => {
    const panel = panels.get(target.value);
    if (!panel) return;
    if (panel.hidden) filter.click();
    panel.open = true;
    const head = panel.querySelector("summary");
    head.focus();
    head.scrollIntoView({ block: "start" });
  };
}
function practice(ui, s, forms) {
  const root = section(ui, "情境复盘与接收");
  if (s.progress.pending) {
    add(
      root,
      "p",
      "还有 " +
        s.progress.pending +
        " 条依据待核实。全部通过后，请用本岗位的口吻回应下列问题。",
    );
  }
  add(root, "b", s.drill);
  add(root, "small", s.boundary);
  if (s.phase === "work" && !s.progress.pending) {
    const anchor = s.rows[0];
    add(
      root,
      "p",
      "首项 · " + anchor.title + "\n" + anchor.citation.quote,
      "bf-info",
    );
  }
  if (s.practice) {
    add(root, "p", "引用 · " + s.practice.excerpt);
    add(
      root,
      "p",
      "回应 · " + s.practice.reply + "\n边界 · " + s.practice.boundary,
    );
  }
  const last = s.events.findLast((x) =>
    ["coach", "retry", "correction"].includes(x.action),
  );
  if (last)
    add(root, "p", (last.verdict || "重查 " + last.item) + " · " + last.note);
  if (s.acceptance) {
    add(
      root,
      "p",
      "首项行动 · " +
        s.acceptance.commit +
        "\n回访截止 " +
        when(s.acceptance.due),
      "bf-info",
    );
  }
  if (s.followup)
    add(
      root,
      "p",
      s.followup.outcome +
        " · " +
        s.followup.note +
        "\n留据 " +
        s.followup.locator,
    );
  forms(root, [
    "rehearse",
    "coach",
    "retry",
    "receive",
    "followup",
    "correction",
  ]);
}
export function render({ ctx, state: s, examples, result }, ui) {
  const forms = (root, actions) => {
    for (const e of examples)
      if (actions.includes(e.cmd.action)) form(root, e, ctx, s, ui);
  };
  if (!s.phase) {
    const setup = section(ui, "岗位交接");
    if (s.archived)
      add(setup, "small", "已撤销 " + s.archived + " 轮。新一轮必须重新核实。");
    if (s.trace) {
      add(
        setup,
        "p",
        "已固定 " +
          s.trace.items.length +
          " 条依据。请选择同事和岗位，由你复核接收人的判断。",
      );
      if (s.trace.expires)
        add(setup, "small", "证据最早到期 " + when(s.trace.expires));
      const panel = fold(setup, "查看交接范围");
      for (const x of s.trace.items) add(panel, "p", x.title + " · " + x.id);
      if (!examples.length)
        add(
          setup,
          "p",
          "请确认当前允许写入，且有符合条件的接收人。含成本复盘时，双方须已有复盘访问权。",
        );
      forms(setup, ["start"]);
    } else {
      add(
        setup,
        "p",
        ctx.admins.includes(ctx.actor)
          ? "请先固定一组已核实且仍在有效期内的检索证据。"
          : "请管理员指定接收人，再按岗位逐条核实依据。",
      );
    }
    click(setup, "查看检索依据", () => ui.open("trace"));
    return;
  }
  if (["stale", "future", "restricted"].includes(s.phase)) {
    const root = section(
      ui,
      s.phase === "restricted" ? "岗位交接" : "交接依据已失效",
    );
    add(
      root,
      "p",
      {
        future: "当前时间早于交接记录，请先校正服务器时钟。",
        restricted: "仅交接双方可查阅岗位判断与复核内容。",
        stale:
          "请检查证据有效期、当前项目及交接双方权限。如需更换依据，请撤销后重新建单。",
      }[s.phase],
    );
    forms(root, ["withdraw"]);
    return;
  }
  const lead = section(ui, s.phase === "accepted" ? "交接已接收" : "岗位交接");
  summary(lead, s, ctx);
  taskList(lead, s);
  forms(lead, ["progress", "receipt"]);
  if (result?.progress)
    ui.download("下载核实清单", "briefing-progress.json", result.progress);
  if (result?.receipt)
    ui.download("下载交接摘要", "briefing-receipt.json", result.receipt);
  if (!s.progress.pending) practice(ui, s, forms);
  board(ui, ctx, s, examples);
  if (s.conflict || examples.some((x) => x.cmd.action === "conflict")) {
    const area = section(ui, "口径核对");
    if (s.conflict) {
      add(
        area,
        "p",
        s.conflict.pair
          .map((id) => s.rows.find((r) => r.id === id).title)
          .join(" 与 "),
      );
      add(area, "b", s.conflict.question);
    }
    forms(area, ["conflict", "reconcile"]);
  }
  if (s.progress.pending) practice(ui, s, forms);
  if (s.can_withdraw) {
    const end = add(null, "div", undefined, "briefing");
    ui.mount(end);
    forms(end, ["withdraw"]);
  }
}
