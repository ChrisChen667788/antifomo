const stages = {
  empty: "等待变更验收",
  restricted: "复盘明细受限",
  draft: "核对成本差额",
  assigned: "记录整改结果",
  submitted: "等待独立复核",
  returned: "需要重新实测",
  closed: "复盘已核准",
  withdrawn: "复盘已撤回",
  stale: "复盘依据已更新",
};
function node(parent, tag, text, cls) {
  const el = document.createElement(tag);
  if (text !== undefined) el.textContent = text;
  if (cls) el.className = cls;
  parent.append(el);
  return el;
}
const localTime = (value) =>
  new Date(value).toLocaleString("zh-CN", {
    dateStyle: "medium",
    timeStyle: "short",
  });
function metrics(root, s, money) {
  const actual = s.current.source;
  const grid = node(root, "div", undefined, "vr-economics");
  for (const [name, amount, bp] of [
    ["确认变更价", actual.total],
    ["预计毛利", s.planned, s.planned_bp],
    ["实际毛利", s.gross, s.gross_bp],
    ["毛利变化", s.impact],
  ]) {
    const cell = node(grid, "div");
    node(cell, "small", name);
    node(
      cell,
      "strong",
      (amount > 0 && name === "毛利变化" ? "+" : "") + money(amount),
      amount < 0 ? "vr-warning" : "",
    );
    if (bp !== undefined)
      node(
        cell,
        "small",
        bp === null
          ? "无偿 · 不计毛利率"
          : "毛利率 " + (bp / 100).toFixed(2) + "%",
      );
  }
  const max = Math.max(actual.cost, actual.actual, 1);
  for (const [name, amount] of [
    ["预计成本", actual.cost],
    ["实际成本", actual.actual],
  ]) {
    const row = node(root, "div", undefined, "vr-bar");
    node(row, "span", name);
    const track = node(row, "span");
    track.setAttribute("aria-hidden", "true");
    node(track, "i").style.width = (100 * amount) / max + "%";
    node(row, "b", money(amount), amount > actual.cost ? "vr-warning" : "");
  }
  if (s.free || s.loss)
    node(
      root,
      "p",
      (s.free ? "无偿变更。" : "") +
        "预计需自行承担 " +
        money(s.loss) +
        "，请复核范围与成本归属。",
      "vr-warning",
    );
  node(
    root,
    "small",
    "仅扣登记的直接成本，未计税费和其他费用。实际毛利不代表已回款。",
  );
}
function action(root, { cmd, label }, s, ctx, ui) {
  const a = cmd.action;
  if (["open", "report"].includes(a)) {
    const button = node(root, "button", label, "primary");
    button.onclick = () => ui.send(label, cmd);
    return;
  }
  const panel = node(root, "details");
  panel.open =
    ["assign", "measure", "review"].includes(a) ||
    (a === "allocate" && (s.gap || !s.current.lines.length)) ||
    (a === "learn" && (!s.current?.source || s.searched));
  node(panel, "summary", label);
  const f = node(panel, "form");
  const reads = {};
  function field(key, title, choices, type = "text") {
    const box = node(f, "label", title);
    const input = node(box, choices ? "select" : "input");
    input.name = key;
    input.autocomplete = "off";
    input.required = true;
    if (choices) {
      for (const [value, name] of choices)
        node(input, "option", name).value = String(value);
    } else input.type = type;
    input.value = String(cmd[key] ?? "");
    reads[key] = () => input.value.trim();
    return input;
  }
  const map = (items) => items.map((v) => [v, v]);
  if (a === "allocate") {
    field(
      "item",
      "归属条目",
      s.current.source.items.map((x) => [x.id, x.title]),
    );
    field("cause", "主要原因", Object.entries(s.causes));
    const price = field(
      "amount",
      "差额（" + s.current.source.currency + "）· 超支填正，节余填负",
    );
    price.value = (cmd.amount / 100).toFixed(2);
    price.pattern = "-?[0-9]{1,11}(\\.[0-9]{1,2})?";
    reads.amount = () => Math.round(Number(price.value) * 100);
    field("proof", "成本凭据与位置").placeholder = "例如 工时表第 7 行";
  } else if (a === "remove") {
    field(
      "index",
      "撤销哪条归因",
      s.current.lines.flatMap((x, i) =>
        x.removal ? [] : [[i, s.causes[x.cause] + " · " + x.proof]],
      ),
    );
    reads.index = () => Number(f.elements.namedItem("index").value);
    field("reason", "撤销原因");
  } else if (a === "assign") {
    node(
      f,
      "small",
      "由 " + ctx.names[cmd.owner] + " 跟进，另一位验收参与人复核。",
    );
    const subjects = new Set(
      s.current.lines.filter((x) => !x.removal).map((x) => x.cause),
    );
    field(
      "subject",
      "本次验证的原因",
      Array.from(subjects, (k) => [k, s.causes[k]]),
    );
    field("remedy", "下一次要改变什么");
    field("metric", "观察指标 · 越低越好", map(s.metrics));
    const due = field("due", "最晚反馈（本地时间）", null, "datetime-local");
    const dt = new Date(cmd.due);
    due.value = new Date(dt.getTime() - dt.getTimezoneOffset() * 60000)
      .toISOString()
      .slice(0, 16);
    reads.due = () => new Date(due.value).toISOString();
  } else if (a === "measure") {
    for (const [key, title] of [
      ["before", "整改前"],
      ["after", "整改后"],
    ]) {
      const box = field(
        key,
        title + " · " + s.current.plan.metric,
        null,
        "number",
      );
      box.min = 0;
      box.max = 100000000;
      if (key === "before" && s.current.attempts.length) box.readOnly = true;
      else box.value = "";
      reads[key] = () => Number(box.value);
    }
    field("evidence", "新实测凭据");
  } else if (a === "review") {
    const decision = field("approve", "复核结论", [
      [false, "退回补证"],
      [true, "复核通过"],
    ]);
    decision.value = "";
    const reason = field("reason", "判断理由");
    reason.placeholder = "填写复核依据";
    const share = field("share", "是否允许其他授权项目检索", [
      [false, "仅本项目"],
      [true, "仅共享原因分类和是否改善"],
    ]);
    share.disabled = true;
    decision.onchange = () => {
      share.disabled = decision.value !== "true";
      if (share.disabled) share.value = "false";
    };
    reads.approve = () => decision.value === "true";
    reads.share = () => share.value === "true";
  } else if (a === "withdraw") field("reason", "撤回原因");
  else if (a === "learn") {
    node(
      f,
      "small",
      "岗位只影响建议措辞。仅检索你有权限的其他项目中已复核的分类。不会发送至模型，也不返回项目原文或金额。",
    );
    field("role", "建议面向的岗位", map(s.roles));
    const query = field("question", "想查什么");
    query.placeholder = "如 等接口、低估工时或返工";
    const tags = node(f, "div", undefined, "vr-tags");
    for (const text of [
      "范围蔓延",
      "重复返工",
      "外部依赖",
      "估算偏差",
      "资产复用",
      "符合预算",
    ]) {
      const tag = node(tags, "button", text);
      tag.type = "button";
      tag.onclick = () => {
        query.value = text;
        query.focus();
      };
    }
  }
  const submit = node(
    f,
    "button",
    label,
    a === "withdraw" || a === "remove" ? "" : "primary",
  );
  submit.type = "submit";
  f.onsubmit = (e) => {
    e.preventDefault();
    const next = { ...cmd };
    for (const [key, get] of Object.entries(reads)) next[key] = get();
    ui.send(label, next);
  };
}
export function render({ ctx, state: s, examples, result }, ui) {
  s = { ...s, searched: Boolean(result?.cards) };
  const current = s.current,
    source = current?.source,
    plan = current?.plan;
  const box = document.createElement("section");
  box.className = "vr-panel";
  box.dataset.phase = s.phase;
  ui.mount(box);
  const money = (n) =>
    new Intl.NumberFormat("zh-CN", {
      style: "currency",
      currency: source?.currency || s.available?.currency || "CNY",
    }).format(n / 100);
  const ready =
    s.available && ["empty", "withdrawn", "stale"].includes(s.phase);
  node(box, "h2", ready ? "待复盘 · " + s.available.title : stages[s.phase]);
  const show = (...keys) => {
    for (const entry of examples)
      if (keys.includes(entry.cmd.action)) action(box, entry, s, ctx, ui);
  };
  if (ready) {
    node(
      box,
      "p",
      "验收单已确认，共 " +
        s.available.items.length +
        " 个条目。复盘只用于核实成本偏差与改进效果。",
    );
    show("open");
  } else if (!source) {
    node(
      box,
      "p",
      s.phase === "restricted"
        ? "仅当轮验收参与人可查看成本和证据。你仍可查找已共享的经验。"
        : "全单验收完成后，可在这里比较预估与实耗。",
    );
    node(box, "button", "前往变更验收").onclick = () => ui.open("signoff");
  }
  if (!source && s.phase === "stale")
    node(box, "p", "上一轮验收已失效，原成本与证据已隐藏。", "vr-warning");
  if (source) {
    node(
      box,
      "p",
      source.title +
        "　·　" +
        source.currency +
        "　·　" +
        localTime(source.expires) +
        " 到期",
    );
    if (s.phase === "stale" || s.phase === "withdrawn")
      node(
        box,
        "p",
        current.withdrawal?.reason ||
          "核对验收凭据及相关人员权限后再开新一轮。",
        "vr-warning",
      );
    else metrics(box, s, money);
    if (s.phase === "draft") node(box, "h3", "待归因 " + money(s.gap));
    for (const line of current.lines) {
      const row = node(box, "div", undefined, "vr-line");
      const title = source.items.find((x) => x.id === line.item)?.title;
      node(
        row,
        "b",
        s.causes[line.cause] + " · " + title + "　" + money(line.amount),
      );
      node(
        row,
        "small",
        line.proof + (line.removal ? "　已移除 · " + line.removal.reason : ""),
      );
    }
    show("allocate", "remove", "assign");
    if (plan) {
      node(box, "h3", s.causes[plan.subject] + " · " + plan.remedy);
      node(
        box,
        "p",
        (ctx.names[plan.owner.by] || "原负责人") +
          "　·　" +
          localTime(plan.due) +
          (s.late ? "　已逾期" : ""),
        s.late ? "vr-warning" : "",
      );
      for (const t of current.attempts) {
        const row = node(box, "div", undefined, "vr-line");
        node(
          row,
          "b",
          plan.metric +
            "　" +
            t.before +
            " → " +
            t.after +
            "　" +
            (t.after < t.before ? "改善" : "未改善"),
        );
        node(row, "small", t.evidence + (t.late ? " · 逾期提交" : ""));
        if (t.reviewer)
          node(
            row,
            "small",
            (t.approved ? "核准" : "退回") +
              " · " +
              t.reason +
              (t.share ? " · 分类已共享" : ""),
          );
      }
    }
    show("measure", "review", "report");
    if (result?.report)
      ui.download("下载内部复盘单", "variance-review.json", result.report);
    show("withdraw");
  }
  if (s.history?.length) {
    const h = node(box, "details");
    node(h, "summary", "历史复盘 · " + s.history.length);
    for (const r of s.history)
      node(h, "p", r.title + " · " + localTime(r.updated) + " · " + r.reason);
  }
  show("learn");
  if (result?.cards) {
    const out = node(box, "div");
    out.setAttribute("role", "status");
    node(
      out,
      "h3",
      result.cards.length ? "其他项目如何处理" : "未找到可复用记录",
    );
    if (result.matched.length)
      node(out, "p", "本次匹配的原因 · " + result.matched.join("、"));
    if (!result.cards.length)
      node(
        out,
        "p",
        result.matched.length
          ? "没有已共享、处于有效期且你有权访问的对应复盘。"
          : "未能识别问题。请在上方选择原因，再点查找同类经验。",
      );
    for (const item of result.cards) {
      const row = node(out, "div", undefined, "vr-line");
      node(row, "b", item.label + " · " + item.projects + " 个项目");
      node(
        row,
        "small",
        "观察到改善 " +
          item.improved +
          "　未改善 " +
          item.unchanged +
          "。同一项目只计一次，不能说明因果。",
      );
      node(row, "p", item.action);
      node(row, "small", "核对依据 · " + item.check);
    }
    if (result.limited)
      node(out, "small", "仅展示前 30 个符合授权条件的项目。");
  }
}
